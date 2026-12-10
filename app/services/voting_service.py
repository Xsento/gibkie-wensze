# Logika US-2: głosowanie na propozycje noclegów, atrakcji i kategorii dodanych przez grupę.
from dataclasses import dataclass
from datetime import datetime
from typing import Callable
from urllib.parse import urlparse

from sqlalchemy.exc import IntegrityError

from app.repositories import calendar_repository as member_repo
from app.repositories import voting_repository as repo

ACCOMMODATION = "nocleg"
ATTRACTION = "atrakcja"
CATEGORIES = {ACCOMMODATION: "Noclegi", ATTRACTION: "Atrakcje"}
MAX_CATEGORY_LENGTH = 32
MAX_PROPOSAL_NAME_LENGTH = 80
MAX_LINK_LENGTH = 500

ONE_PER_PROPOSAL = "jeden_na_propozycje"
ONE_PER_CATEGORY = "jeden_na_kategorie"
DEFAULT_POLICY = ONE_PER_PROPOSAL


class VotingError(Exception):
    pass


@dataclass(frozen=True)
class VotingPolicy:
    already_voted: Callable
    message: str


POLICIES = {
    ONE_PER_PROPOSAL: VotingPolicy(
        lambda member_id, event: repo.has_vote(member_id, event.id),
        "Twój głos na tę propozycję jest już zapisany."),
    ONE_PER_CATEGORY: VotingPolicy(
        lambda member_id, event: repo.has_vote_in_category(member_id, event.trip_id, event.category),
        "Twój głos w tej kategorii jest już zapisany."),
}


@dataclass
class VoteResult:
    trip_id: int
    proposal_id: int
    category: str
    votes: int


@dataclass
class ProposalView:
    id: int
    name: str
    description: str
    location: str
    link: str
    category: str
    votes: int
    voted: bool
    open: bool
    deadline: str


@dataclass
class VotingView:
    trip_id: int
    trip_title: str
    policy: str
    open: bool
    labels: dict
    categories: dict


def cast_vote(member_id, proposal_id, policy=DEFAULT_POLICY, now=None):
    rule = get_policy(policy)
    event = _get_proposal(proposal_id)
    member = _get_member(member_id, event.trip_id)
    if not is_open(event, now):
        raise VotingError("Głosowanie na tę propozycję jest zamknięte.")

    # blokada wiersza uczestnika: równoległe głosy tej samej osoby sprawdzane są po kolei
    repo.lock_member(member.id)
    if rule.already_voted(member.id, event):
        repo.rollback()
        raise VotingError(rule.message)
    try:
        repo.add_vote(member.id, event.id)
    except IntegrityError:
        repo.rollback()
        raise VotingError(rule.message)
    return VoteResult(trip_id=event.trip_id, proposal_id=event.id, category=event.category,
                      votes=repo.count_votes(event.id))


def withdraw_vote(member_id, proposal_id, now=None):
    event = _get_proposal(proposal_id)
    member = _get_member(member_id, event.trip_id)
    if not is_open(event, now):
        raise VotingError("Głosowanie na tę propozycję jest zamknięte.")
    if not repo.delete_vote(member.id, event.id):
        raise VotingError("Nie masz głosu na tę propozycję.")
    return VoteResult(trip_id=event.trip_id, proposal_id=event.id, category=event.category,
                      votes=repo.count_votes(event.id))


def get_voting(member_id, trip_id=None, policy=DEFAULT_POLICY, now=None):
    get_policy(policy)
    member = _get_member(member_id, trip_id)
    trip = member.trip
    counts = repo.count_votes_by_event(trip.id)
    mine = repo.voted_event_ids(member.id)

    labels = categories_of_trip(trip.id)
    categories = {category: [] for category in labels}
    for event in repo.events_of_trip(trip.id, list(labels)):
        categories[event.category].append(ProposalView(
            id=event.id,
            name=event.name,
            description=event.description,
            location=event.location,
            link=event.description if is_link(event.description) else None,
            category=event.category,
            votes=counts.get(event.id, 0),
            voted=event.id in mine,
            open=is_open(event, now),
            deadline=event.voteDeadline.isoformat() if event.voteDeadline else None,
        ))
    return VotingView(trip_id=trip.id, trip_title=trip.title, policy=policy,
                      open=any(p.open for proposals in categories.values() for p in proposals),
                      labels=labels, categories=categories)


def create_category(member_id, trip_id, name):
    member = _get_member(member_id, trip_id)
    name = (name or "").strip()
    if not name:
        raise VotingError("Podaj nazwę kategorii.")
    if len(name) > MAX_CATEGORY_LENGTH:
        raise VotingError(f"Nazwa kategorii może mieć najwyżej {MAX_CATEGORY_LENGTH} znaków.")
    taken = {text.casefold() for item in categories_of_trip(member.trip_id).items() for text in item}
    if name.casefold() in taken:
        raise VotingError("Taka kategoria już istnieje.")
    try:
        return repo.add_category(member.trip_id, name)
    except IntegrityError:
        repo.rollback()
        raise VotingError("Taka kategoria już istnieje.")


def add_proposal(member_id, trip_id, text, category=None):
    member = _get_member(member_id, trip_id)
    text = (text or "").strip()
    if not text:
        raise VotingError("Podaj nazwę propozycji albo wklej link.")
    name, link = _proposal_name_and_link(text)
    category = _category_key(member, category)
    try:
        return repo.add_event(member.trip_id, name, category, link)
    except IntegrityError:
        repo.rollback()
        raise VotingError("Taka propozycja już istnieje.")


def delete_proposal(member_id, proposal_id, now=None):
    event = _get_proposal(proposal_id)
    member = _get_member(member_id, event.trip_id)
    if not member.is_organizer:
        raise VotingError("Tylko organizator może usuwać propozycje.")
    if not is_open(event, now):
        raise VotingError("Głosowanie na tę propozycję jest zamknięte.")
    name, trip_id = event.name, event.trip_id
    repo.delete_event(event)
    return name, trip_id


def is_link(text):
    return (text or "").startswith(("http://", "https://"))


def _proposal_name_and_link(text):
    if not is_link(text):
        if len(text) > MAX_PROPOSAL_NAME_LENGTH:
            raise VotingError(f"Nazwa propozycji może mieć najwyżej {MAX_PROPOSAL_NAME_LENGTH} znaków.")
        return text, None
    if len(text) > MAX_LINK_LENGTH:
        raise VotingError(f"Link może mieć najwyżej {MAX_LINK_LENGTH} znaków.")
    url = urlparse(text)
    name = (url.netloc + url.path).rstrip("/")
    if len(name) > MAX_PROPOSAL_NAME_LENGTH:
        name = name[:MAX_PROPOSAL_NAME_LENGTH - 1] + "…"
    return name, text


def _category_key(member, category):
    category = (category or "").strip()
    if not category:
        return ACCOMMODATION
    for key, label in categories_of_trip(member.trip_id).items():
        if category.casefold() in (key.casefold(), label.casefold()):
            return key
    return create_category(member.id, member.trip_id, category).name


def categories_of_trip(trip_id):
    labels = dict(CATEGORIES)
    labels.update((category.name, category.name) for category in repo.categories_of_trip(trip_id))
    return labels


def is_open(event, now=None):
    return event.voteDeadline is None or (now or datetime.now()) < event.voteDeadline


def get_policy(name):
    try:
        return POLICIES[name]
    except KeyError:
        raise ValueError(f"Nieznana metoda głosowania: {name}")


def _get_proposal(proposal_id):
    event = repo.get_event(proposal_id)
    if event is None or event.category not in categories_of_trip(event.trip_id):
        raise VotingError("Nie ma takiej propozycji.")
    return event


def _get_member(member_id, trip_id=None):
    member = member_repo.get_member(member_id) if member_id else None
    if member is not None and trip_id is not None and member.trip_id != trip_id:
        member = member_repo.get_membership(trip_id, member.user_id)
    if member is None:
        raise VotingError("Nie jesteś uczestnikiem tego wyjazdu.")
    return member
