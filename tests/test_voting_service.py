# Testy jednostkowe US-2: logika głosowania bez aplikacji Flask i bez bazy danych.
from datetime import datetime
from types import SimpleNamespace

import pytest
from sqlalchemy.exc import IntegrityError

from app.services import voting_service
from app.services.voting_service import (ACCOMMODATION, ATTRACTION, ONE_PER_CATEGORY, ONE_PER_PROPOSAL,
                                         VotingError)

NOW = datetime(2026, 12, 10, 12, 0)
TRIP_A, TRIP_B = 1, 2
ANNA, BARTEK, OUTSIDER = 1, 2, 3
HOTEL, HOSTEL, MUSEUM, LAKE, OTHER_TRIP_HOTEL, CLOSED, DINNER = 10, 11, 20, 21, 30, 40, 50


class FakeMemberRepo:
    def __init__(self, members):
        self.members = {m.id: m for m in members}

    def get_member(self, member_id):
        return self.members.get(member_id)

    def get_membership(self, trip_id, user_id):
        return next((m for m in self.members.values() if m.trip_id == trip_id and m.user_id == user_id), None)


class FakeVotingRepo:
    def __init__(self, events):
        self.events = {e.id: e for e in events}
        self.votes = set()
        self.locked = []
        self.categories = []

    def categories_of_trip(self, trip_id):
        return [c for c in self.categories if c.trip_id == trip_id]

    def add_event(self, trip_id, name, category, description=None):
        if any(e.trip_id == trip_id and e.name == name for e in self.events.values()):
            raise IntegrityError("INSERT", {}, Exception("uq_trip_event_name"))
        new = SimpleNamespace(id=max(self.events) + 1, trip_id=trip_id, name=name, description=description,
                              location=None, category=category, voteDeadline=None)
        self.events[new.id] = new
        return new

    def delete_event(self, event):
        del self.events[event.id]
        self.votes = {(m, e) for m, e in self.votes if e != event.id}

    def add_category(self, trip_id, name):
        category = SimpleNamespace(trip_id=trip_id, name=name)
        self.categories.append(category)
        return category

    def get_event(self, event_id):
        return self.events.get(event_id)

    def events_of_trip(self, trip_id, categories):
        return [e for e in self.events.values() if e.trip_id == trip_id and e.category in categories]

    def lock_member(self, member_id):
        self.locked.append(member_id)

    def has_vote(self, member_id, event_id):
        return (member_id, event_id) in self.votes

    def has_vote_in_category(self, member_id, trip_id, category):
        return any(m == member_id and self.events[e].trip_id == trip_id and self.events[e].category == category
                   for m, e in self.votes)

    def add_vote(self, member_id, event_id):
        if (member_id, event_id) in self.votes:
            raise IntegrityError("INSERT", {}, Exception("uq_member_event"))
        self.votes.add((member_id, event_id))

    def delete_vote(self, member_id, event_id):
        if (member_id, event_id) not in self.votes:
            return 0
        self.votes.remove((member_id, event_id))
        return 1

    def rollback(self):
        pass

    def count_votes(self, event_id):
        return sum(1 for _, e in self.votes if e == event_id)

    def count_votes_by_event(self, trip_id):
        counts = {}
        for _, e in self.votes:
            if self.events[e].trip_id == trip_id:
                counts[e] = counts.get(e, 0) + 1
        return counts

    def voted_event_ids(self, member_id):
        return {e for m, e in self.votes if m == member_id}


def event(id, trip_id, category, deadline=None):
    return SimpleNamespace(id=id, trip_id=trip_id, name=f"Propozycja {id}", description=None, location=None,
                           category=category, voteDeadline=deadline)


@pytest.fixture
def repo(monkeypatch):
    trip_a = SimpleNamespace(id=TRIP_A, title="Majówka")
    members = [
        SimpleNamespace(id=ANNA, trip_id=TRIP_A, user_id=100, trip=trip_a, is_organizer=True),
        SimpleNamespace(id=BARTEK, trip_id=TRIP_A, user_id=101, trip=trip_a, is_organizer=False),
        SimpleNamespace(id=OUTSIDER, trip_id=TRIP_B, user_id=102, trip=SimpleNamespace(id=TRIP_B, title="Morze"),
                        is_organizer=True),
    ]
    events = [
        event(HOTEL, TRIP_A, ACCOMMODATION),
        event(HOSTEL, TRIP_A, ACCOMMODATION),
        event(MUSEUM, TRIP_A, ATTRACTION),
        event(LAKE, TRIP_A, ATTRACTION),
        event(OTHER_TRIP_HOTEL, TRIP_B, ACCOMMODATION),
        event(CLOSED, TRIP_A, ATTRACTION, deadline=datetime(2026, 12, 1)),
        event(DINNER, TRIP_A, "kolacja"),
    ]
    fake = FakeVotingRepo(events)
    monkeypatch.setattr(voting_service, "repo", fake)
    monkeypatch.setattr(voting_service, "member_repo", FakeMemberRepo(members))
    return fake


def vote(member_id, proposal_id, policy=ONE_PER_PROPOSAL):
    return voting_service.cast_vote(member_id, proposal_id, policy, now=NOW)


def test_member_casts_vote_and_it_is_saved(repo):
    result = vote(ANNA, HOTEL)

    assert (ANNA, HOTEL) in repo.votes
    assert result.proposal_id == HOTEL
    assert result.trip_id == TRIP_A
    assert result.category == ACCOMMODATION


def test_vote_increases_counter_by_one(repo):
    before = repo.count_votes(HOTEL)

    result = vote(ANNA, HOTEL)

    assert result.votes == before + 1


def test_counter_sums_votes_of_different_members(repo):
    vote(ANNA, HOTEL)
    result = vote(BARTEK, HOTEL)

    assert result.votes == 2
    assert repo.count_votes(HOSTEL) == 0


def test_user_outside_group_cannot_vote(repo):
    with pytest.raises(VotingError) as e:
        vote(OUTSIDER, HOTEL)

    assert str(e.value) == "Nie jesteś uczestnikiem tego wyjazdu."
    assert repo.votes == set()


def test_cannot_vote_on_proposal_of_another_group(repo):
    with pytest.raises(VotingError) as e:
        vote(ANNA, OTHER_TRIP_HOTEL)

    assert str(e.value) == "Nie jesteś uczestnikiem tego wyjazdu."
    assert repo.votes == set()


def test_anonymous_user_cannot_vote(repo):
    with pytest.raises(VotingError) as e:
        vote(None, HOTEL)

    assert str(e.value) == "Nie jesteś uczestnikiem tego wyjazdu."


def test_cannot_vote_after_voting_closed(repo):
    with pytest.raises(VotingError) as e:
        vote(ANNA, CLOSED)

    assert str(e.value) == "Głosowanie na tę propozycję jest zamknięte."
    assert repo.votes == set()


def test_voting_open_until_deadline():
    proposal = event(1, TRIP_A, ATTRACTION, deadline=NOW)

    assert voting_service.is_open(proposal, datetime(2026, 12, 10, 11, 59))
    assert not voting_service.is_open(proposal, NOW)
    assert voting_service.is_open(event(2, TRIP_A, ATTRACTION), NOW)


def test_second_vote_on_same_proposal_is_blocked(repo):
    vote(ANNA, HOTEL)

    with pytest.raises(VotingError) as e:
        vote(ANNA, HOTEL)

    assert str(e.value) == "Twój głos na tę propozycję jest już zapisany."
    assert repo.count_votes(HOTEL) == 1


def test_duplicate_detected_by_database_constraint_is_reported(repo, monkeypatch):
    vote(ANNA, HOTEL)
    monkeypatch.setattr(repo, "has_vote", lambda member_id, event_id: False)

    with pytest.raises(VotingError) as e:
        vote(ANNA, HOTEL)

    assert str(e.value) == "Twój głos na tę propozycję jest już zapisany."
    assert repo.count_votes(HOTEL) == 1


def test_default_policy_allows_votes_on_different_proposals(repo):
    vote(ANNA, HOTEL)
    vote(ANNA, HOSTEL)

    assert repo.count_votes(HOTEL) == 1
    assert repo.count_votes(HOSTEL) == 1


def test_one_per_category_policy_blocks_second_proposal_in_same_category(repo):
    vote(ANNA, HOTEL, ONE_PER_CATEGORY)

    with pytest.raises(VotingError) as e:
        vote(ANNA, HOSTEL, ONE_PER_CATEGORY)

    assert str(e.value) == "Twój głos w tej kategorii jest już zapisany."
    assert repo.count_votes(HOSTEL) == 0


def test_one_per_category_policy_allows_vote_in_other_category(repo):
    vote(ANNA, HOTEL, ONE_PER_CATEGORY)
    result = vote(ANNA, MUSEUM, ONE_PER_CATEGORY)

    assert result.category == ATTRACTION
    assert result.votes == 1


def test_votes_are_split_by_category(repo):
    vote(ANNA, HOTEL)
    vote(BARTEK, HOTEL)
    vote(ANNA, MUSEUM)

    view = voting_service.get_voting(ANNA, TRIP_A, now=NOW)

    accommodation = {p.id: p.votes for p in view.categories[ACCOMMODATION]}
    attractions = {p.id: p.votes for p in view.categories[ATTRACTION]}
    assert accommodation == {HOTEL: 2, HOSTEL: 0}
    assert attractions == {MUSEUM: 1, LAKE: 0, CLOSED: 0}


def test_votes_in_one_category_do_not_affect_other_category(repo):
    vote(ANNA, HOTEL)
    vote(BARTEK, HOSTEL)

    view = voting_service.get_voting(ANNA, TRIP_A, now=NOW)

    assert all(p.votes == 0 for p in view.categories[ATTRACTION])


def test_view_marks_own_votes_and_closed_proposals(repo):
    vote(ANNA, LAKE)

    view = voting_service.get_voting(ANNA, TRIP_A, now=NOW)

    by_id = {p.id: p for proposals in view.categories.values() for p in proposals}
    assert by_id[LAKE].voted and not by_id[MUSEUM].voted
    assert not by_id[CLOSED].open and by_id[LAKE].open
    assert by_id[CLOSED].deadline == "2026-12-01T00:00:00"


def test_events_outside_voting_categories_are_not_proposals(repo):
    with pytest.raises(VotingError) as e:
        vote(ANNA, DINNER)

    assert str(e.value) == "Nie ma takiej propozycji."
    view = voting_service.get_voting(ANNA, TRIP_A, now=NOW)
    assert set(view.categories) == {ACCOMMODATION, ATTRACTION}


def test_missing_proposal_returns_not_found(repo):
    with pytest.raises(VotingError) as e:
        vote(ANNA, 999)

    assert str(e.value) == "Nie ma takiej propozycji."


def test_member_row_is_locked_before_vote_is_checked(repo):
    vote(BARTEK, HOTEL)

    assert repo.locked == [BARTEK]


def test_unknown_policy_is_rejected(repo):
    with pytest.raises(ValueError):
        vote(ANNA, HOTEL, "dowolnie")


def test_voting_is_open_while_any_proposal_accepts_votes(repo):
    assert voting_service.get_voting(ANNA, TRIP_A, now=NOW).open
    for e in repo.events.values():
        e.voteDeadline = datetime(2026, 12, 1)
    assert not voting_service.get_voting(ANNA, TRIP_A, now=NOW).open


def withdraw(member_id, proposal_id):
    return voting_service.withdraw_vote(member_id, proposal_id, now=NOW)


def test_withdrawing_vote_decreases_counter_by_one(repo):
    vote(ANNA, HOTEL)
    vote(BARTEK, HOTEL)

    result = withdraw(ANNA, HOTEL)

    assert result.votes == 1
    assert (ANNA, HOTEL) not in repo.votes and (BARTEK, HOTEL) in repo.votes


def test_member_can_vote_again_after_withdrawing(repo):
    vote(ANNA, HOTEL)
    withdraw(ANNA, HOTEL)

    assert vote(ANNA, HOTEL).votes == 1


def test_withdrawing_frees_category_under_one_per_category_policy(repo):
    vote(ANNA, HOTEL, ONE_PER_CATEGORY)
    withdraw(ANNA, HOTEL)

    assert vote(ANNA, HOSTEL, ONE_PER_CATEGORY).votes == 1


def test_cannot_withdraw_vote_that_was_not_cast(repo):
    with pytest.raises(VotingError) as e:
        withdraw(ANNA, HOTEL)

    assert str(e.value) == "Nie masz głosu na tę propozycję."


def test_cannot_withdraw_vote_after_voting_closed(repo):
    repo.votes.add((ANNA, CLOSED))

    with pytest.raises(VotingError) as e:
        withdraw(ANNA, CLOSED)

    assert str(e.value) == "Głosowanie na tę propozycję jest zamknięte."
    assert (ANNA, CLOSED) in repo.votes


def test_user_outside_group_cannot_withdraw_votes(repo):
    vote(ANNA, HOTEL)

    with pytest.raises(VotingError):
        withdraw(OUTSIDER, HOTEL)

    assert repo.count_votes(HOTEL) == 1


def test_member_creates_category_for_own_trip(repo):
    category = voting_service.create_category(ANNA, TRIP_A, "  Restauracje ")

    assert category.name == "Restauracje" and category.trip_id == TRIP_A
    assert voting_service.categories_of_trip(TRIP_A) == {ACCOMMODATION: "Noclegi", ATTRACTION: "Atrakcje",
                                                         "Restauracje": "Restauracje"}
    assert "Restauracje" not in voting_service.categories_of_trip(TRIP_B)


def test_new_category_appears_in_voting_view(repo):
    voting_service.create_category(ANNA, TRIP_A, "Restauracje")
    repo.events[60] = event(60, TRIP_A, "Restauracje")

    view = voting_service.get_voting(ANNA, TRIP_A, now=NOW)

    assert view.labels["Restauracje"] == "Restauracje"
    assert [p.id for p in view.categories["Restauracje"]] == [60]
    assert vote(ANNA, 60).category == "Restauracje"


@pytest.mark.parametrize("name", ["", "   ", None])
def test_category_name_is_required(repo, name):
    with pytest.raises(VotingError) as e:
        voting_service.create_category(ANNA, TRIP_A, name)

    assert str(e.value) == "Podaj nazwę kategorii."
    assert repo.categories == []


def test_category_name_length_is_limited(repo):
    with pytest.raises(VotingError):
        voting_service.create_category(ANNA, TRIP_A, "x" * 33)


@pytest.mark.parametrize("name", ["nocleg", "Atrakcje", "NOCLEGI", "restauracje"])
def test_duplicate_category_is_rejected(repo, name):
    voting_service.create_category(ANNA, TRIP_A, "Restauracje")

    with pytest.raises(VotingError) as e:
        voting_service.create_category(BARTEK, TRIP_A, name)

    assert str(e.value) == "Taka kategoria już istnieje."
    assert len(repo.categories) == 1


def test_user_outside_group_cannot_create_category(repo):
    with pytest.raises(VotingError) as e:
        voting_service.create_category(OUTSIDER, TRIP_A, "Restauracje")

    assert str(e.value) == "Nie jesteś uczestnikiem tego wyjazdu."
    assert repo.categories == []


def test_member_adds_proposal_by_name_to_chosen_category(repo):
    proposal = voting_service.add_proposal(BARTEK, TRIP_A, "  Hotel Kasprowy ", ACCOMMODATION)

    assert proposal.name == "Hotel Kasprowy" and proposal.category == ACCOMMODATION
    assert proposal.description is None
    view = voting_service.get_voting(BARTEK, TRIP_A, now=NOW)
    assert proposal.id in [p.id for p in view.categories[ACCOMMODATION]]


def test_member_adds_proposal_from_link(repo):
    link = "https://www.booking.com/hotel/pl/tatry.html?checkin=2027-01-10"

    proposal = voting_service.add_proposal(BARTEK, TRIP_A, link, ATTRACTION)

    assert proposal.name == "www.booking.com/hotel/pl/tatry.html"
    assert proposal.description == link and proposal.category == ATTRACTION
    view = voting_service.get_voting(BARTEK, TRIP_A, now=NOW)
    added = next(p for p in view.categories[ATTRACTION] if p.id == proposal.id)
    assert added.link == link


def test_long_link_name_is_shortened(repo):
    proposal = voting_service.add_proposal(BARTEK, TRIP_A, "https://example.com/" + "a" * 200, ACCOMMODATION)

    assert len(proposal.name) == voting_service.MAX_PROPOSAL_NAME_LENGTH and proposal.name.endswith("…")


def test_proposal_is_added_to_custom_category(repo):
    voting_service.create_category(BARTEK, TRIP_A, "Restauracje")

    proposal = voting_service.add_proposal(BARTEK, TRIP_A, "Karczma", "Restauracje")

    view = voting_service.get_voting(BARTEK, TRIP_A, now=NOW)
    assert [p.id for p in view.categories["Restauracje"]] == [proposal.id]
    assert all(p.id != proposal.id for p in view.categories[ACCOMMODATION] + view.categories[ATTRACTION])


@pytest.mark.parametrize("category", ["Restauracje", "Noclegi", "", None])
def test_proposal_needs_existing_category(repo, category):
    count = len(repo.events)

    with pytest.raises(VotingError) as e:
        voting_service.add_proposal(BARTEK, TRIP_A, "Karczma", category)

    assert str(e.value) == "Nie ma takiej kategorii."
    assert len(repo.events) == count and repo.categories == []


@pytest.mark.parametrize("text", ["", "   ", None])
def test_proposal_needs_name_or_link(repo, text):
    with pytest.raises(VotingError) as e:
        voting_service.add_proposal(BARTEK, TRIP_A, text, ACCOMMODATION)

    assert str(e.value) == "Podaj nazwę propozycji albo wklej link."


def test_too_long_proposal_name_is_rejected(repo):
    with pytest.raises(VotingError):
        voting_service.add_proposal(BARTEK, TRIP_A, "x" * 81, ACCOMMODATION)


def test_duplicate_proposal_is_rejected(repo):
    voting_service.add_proposal(BARTEK, TRIP_A, "Hotel Kasprowy", ACCOMMODATION)

    with pytest.raises(VotingError) as e:
        voting_service.add_proposal(ANNA, TRIP_A, "Hotel Kasprowy", ATTRACTION)

    assert str(e.value) == "Taka propozycja już istnieje."


def test_user_outside_group_cannot_add_proposal(repo):
    count = len(repo.events)

    with pytest.raises(VotingError):
        voting_service.add_proposal(OUTSIDER, TRIP_A, "Hotel Kasprowy", ACCOMMODATION)

    assert len(repo.events) == count


def test_organizer_deletes_proposal_with_its_votes(repo):
    vote(BARTEK, HOTEL)

    name, trip_id = voting_service.delete_proposal(ANNA, HOTEL, now=NOW)

    assert (name, trip_id) == ("Propozycja 10", TRIP_A)
    assert HOTEL not in repo.events and repo.count_votes(HOTEL) == 0


def test_participant_cannot_delete_proposal(repo):
    with pytest.raises(VotingError) as e:
        voting_service.delete_proposal(BARTEK, HOTEL, now=NOW)

    assert str(e.value) == "Tylko organizator może usuwać propozycje."
    assert HOTEL in repo.events


def test_organizer_of_other_trip_cannot_delete_proposal(repo):
    with pytest.raises(VotingError):
        voting_service.delete_proposal(OUTSIDER, HOTEL, now=NOW)

    assert HOTEL in repo.events


def test_closed_proposal_cannot_be_deleted(repo):
    with pytest.raises(VotingError) as e:
        voting_service.delete_proposal(ANNA, CLOSED, now=NOW)

    assert str(e.value) == "Głosowanie na tę propozycję jest zamknięte."
    assert CLOSED in repo.events
