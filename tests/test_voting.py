# Testy komponentowe US-2: zakładka wyjazdu / endpoint -> logika głosowania -> baza danych
# (osobna baza SQLite na każdy test).
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta

import pytest
from flask import template_rendered

from app import create_app
from app.extensions import db
from app.models import Event, EventCategory, EventVote, User
from app.services import calendar_service
from app.services.voting_service import ACCOMMODATION, ATTRACTION, ONE_PER_CATEGORY

PASSWORD = "tajnehaslo1"
TRIP_A, TRIP_B = 1, 2
A_AREK, A_TOMASZ, A_PAWEL, B_OLA = 1, 2, 3, 4
HOTEL, HOSTEL, MUSEUM, CLOSED, B_HOTEL = 1, 2, 3, 4, 5


def make_user(name):
    user = User(name=name, email=f"{name.lower()}@test.local")
    user.set_password(PASSWORD)
    db.session.add(user)
    db.session.commit()
    return user


def make_app(db_uri, **config):
    app = create_app({"TESTING": True, "WTF_CSRF_ENABLED": False, "ALLOW_ACT_AS": False,
                      "SQLALCHEMY_DATABASE_URI": db_uri, **config})
    with app.app_context():
        db.create_all()
        arek, tomasz, pawel, ola = (make_user(n) for n in ("Arek", "Tomasz", "Pawel", "Ola"))
        calendar_service.create_trip("Majówka", date(2026, 9, 1), date(2026, 10, 31), arek, [tomasz, pawel])
        calendar_service.create_trip("Wrzesień nad morzem", date(2026, 9, 10), date(2026, 9, 30), ola)
        yesterday = datetime.now() - timedelta(days=1)
        db.session.add_all([
            Event(trip_id=TRIP_A, name="Hotel Tatry", category=ACCOMMODATION),
            Event(trip_id=TRIP_A, name="Hostel Zakopane", category=ACCOMMODATION),
            Event(trip_id=TRIP_A, name="Muzeum Tatrzańskie", category=ATTRACTION),
            Event(trip_id=TRIP_A, name="Kulig", category=ATTRACTION, voteDeadline=yesterday),
            Event(trip_id=TRIP_B, name="Hotel Tatry", category=ACCOMMODATION),
        ])
        db.session.commit()
    return app


@pytest.fixture
def db_uri(tmp_path):
    return f"sqlite:///{tmp_path / 'test.db'}"


@pytest.fixture
def app(db_uri):
    return make_app(db_uri)


def client_of(app, name):
    client = app.test_client()
    client.post("/login", data={"email": f"{name.lower()}@test.local", "password": PASSWORD})
    return client


def vote(client, proposal_id, trip_id=TRIP_A):
    return client.post(f"/glosowanie/{proposal_id}", data={"trip_id": trip_id}, follow_redirects=True)


def trip_tab(app, client, trip_id=TRIP_A):
    rendered = []

    def record(sender, template, context, **extra):
        rendered.append((template.name, context))

    with template_rendered.connected_to(record, app):
        response = client.get(f"/calendar?wyjazd={trip_id}")
    assert response.status_code == 200
    name, context = rendered[-1]
    assert name == "calendar.html"
    return context["voting"]


def votes_in_db(app, proposal_id):
    with app.app_context():
        return EventVote.query.filter_by(event_id=proposal_id).count()


def counts(voting, category):
    return {p.id: p.votes for p in voting.categories[category]}


def test_member_votes_and_sees_updated_count_in_trip_tab(app):
    response = vote(client_of(app, "Tomasz"), HOTEL)

    assert response.request.path == "/calendar"
    assert response.request.args["wyjazd"] == str(TRIP_A)
    assert "Głos został zapisany. Liczba głosów: 1." in response.get_data(as_text=True)


def test_vote_is_saved_in_database(app):
    vote(client_of(app, "Tomasz"), HOTEL)

    with app.app_context():
        saved = EventVote.query.one()
        assert saved.event_id == HOTEL
        assert saved.member.id == A_TOMASZ
        assert saved.member.user.name == "Tomasz"
        assert saved.event.trip_id == TRIP_A == saved.member.trip_id
        assert saved.vote is True


def test_trip_tab_shows_updated_counts(app):
    vote(client_of(app, "Tomasz"), HOTEL)
    response = vote(client_of(app, "Pawel"), HOTEL)

    assert "Liczba głosów: 2." in response.get_data(as_text=True)
    assert counts(trip_tab(app, client_of(app, "Arek")), ACCOMMODATION) == {HOTEL: 2, HOSTEL: 0}


def test_second_vote_on_same_proposal_is_blocked(app):
    client = client_of(app, "Tomasz")
    vote(client, HOTEL)

    response = vote(client, HOTEL)

    assert "Twój głos na tę propozycję jest już zapisany." in response.get_data(as_text=True)
    assert votes_in_db(app, HOTEL) == 1


def test_one_per_category_policy_from_config(db_uri):
    app = make_app(db_uri, VOTING_POLICY=ONE_PER_CATEGORY)
    client = client_of(app, "Tomasz")
    vote(client, HOTEL)

    blocked = vote(client, HOSTEL)
    other_category = vote(client, MUSEUM)

    assert "Twój głos w tej kategorii jest już zapisany." in blocked.get_data(as_text=True)
    assert votes_in_db(app, HOSTEL) == 0
    assert "Głos został zapisany." in other_category.get_data(as_text=True)
    assert trip_tab(app, client).policy == ONE_PER_CATEGORY


def test_user_outside_group_cannot_vote(app):
    response = vote(client_of(app, "Ola"), HOTEL)

    assert "Nie jesteś uczestnikiem tego wyjazdu." in response.get_data(as_text=True)
    assert votes_in_db(app, HOTEL) == 0


def test_member_cannot_vote_on_proposal_of_another_group(app):
    response = vote(client_of(app, "Tomasz"), B_HOTEL, trip_id=TRIP_B)

    assert "Nie jesteś uczestnikiem tego wyjazdu." in response.get_data(as_text=True)
    assert votes_in_db(app, B_HOTEL) == 0


def test_not_logged_in_user_is_sent_to_login(app):
    response = app.test_client().post(f"/glosowanie/{HOTEL}")

    assert response.status_code == 302
    assert "/login" in response.headers["Location"]
    assert votes_in_db(app, HOTEL) == 0


def test_closed_voting_rejects_new_votes(app):
    client = client_of(app, "Tomasz")

    response = vote(client, CLOSED)

    assert "Głosowanie na tę propozycję jest zamknięte." in response.get_data(as_text=True)
    assert votes_in_db(app, CLOSED) == 0
    closed = next(p for p in trip_tab(app, client).categories[ATTRACTION] if p.id == CLOSED)
    assert closed.open is False


def test_missing_proposal_is_reported(app):
    response = vote(client_of(app, "Tomasz"), 999)

    assert "Nie ma takiej propozycji." in response.get_data(as_text=True)


def test_get_on_vote_endpoint_is_not_allowed(app):
    assert client_of(app, "Tomasz").get(f"/glosowanie/{HOTEL}").status_code == 405


def test_vote_requires_csrf_token_when_protection_enabled(db_uri):
    app = make_app(db_uri, WTF_CSRF_ENABLED=True)
    client = app.test_client()
    with app.app_context():
        user_id = User.query.filter_by(name="Tomasz").one().id
    with client.session_transaction() as session:
        session["user_id"] = user_id

    response = vote(client, HOTEL)

    assert "CSRF" in response.get_data(as_text=True)
    assert votes_in_db(app, HOTEL) == 0


def test_votes_are_split_between_accommodation_and_attractions(app):
    tomasz, pawel = client_of(app, "Tomasz"), client_of(app, "Pawel")
    vote(tomasz, HOTEL)
    vote(pawel, HOTEL)
    vote(tomasz, MUSEUM)

    voting = trip_tab(app, tomasz)

    assert counts(voting, ACCOMMODATION) == {HOTEL: 2, HOSTEL: 0}
    assert counts(voting, ATTRACTION) == {MUSEUM: 1, CLOSED: 0}


def test_votes_of_other_group_do_not_affect_trip_tab(app):
    vote(client_of(app, "Ola"), B_HOTEL, trip_id=TRIP_B)

    assert counts(trip_tab(app, client_of(app, "Tomasz")), ACCOMMODATION) == {HOTEL: 0, HOSTEL: 0}
    assert counts(trip_tab(app, client_of(app, "Ola"), TRIP_B), ACCOMMODATION) == {B_HOTEL: 1}


def test_trip_tab_marks_own_votes(app):
    tomasz = client_of(app, "Tomasz")
    vote(tomasz, MUSEUM)

    voting = trip_tab(app, tomasz)

    assert voting.trip_title == "Majówka"
    voted = {p.id for proposals in voting.categories.values() for p in proposals if p.voted}
    assert voted == {MUSEUM}


def test_old_voting_address_leads_to_trip_tab(app):
    response = client_of(app, "Tomasz").get(f"/glosowanie/?wyjazd={TRIP_A}")

    assert response.status_code == 302
    assert f"/calendar?wyjazd={TRIP_A}" in response.headers["Location"]


def test_concurrent_votes_of_different_members_are_all_counted(app):
    clients = [client_of(app, name) for name in ("Arek", "Tomasz", "Pawel")]

    with ThreadPoolExecutor(max_workers=3) as pool:
        pages = list(pool.map(lambda c: vote(c, HOTEL).get_data(as_text=True), clients))

    assert all("Głos został zapisany." in page for page in pages)
    assert votes_in_db(app, HOTEL) == 3


def test_concurrent_duplicate_votes_of_one_member_count_once(app):
    with ThreadPoolExecutor(max_workers=4) as pool:
        pages = list(pool.map(lambda _: vote(client_of(app, "Tomasz"), HOTEL).get_data(as_text=True), range(4)))

    assert sum("Głos został zapisany." in page for page in pages) == 1
    assert votes_in_db(app, HOTEL) == 1


def test_trip_tab_html_lists_proposals_with_counts_and_vote_buttons(app):
    tomasz = client_of(app, "Tomasz")
    vote(tomasz, HOTEL)

    page = tomasz.get(f"/calendar?wyjazd={TRIP_A}").get_data(as_text=True)

    assert "Głosowanie" in page and "Noclegi" in page and "Atrakcje" in page
    assert "Hotel Tatry" in page and "Głosy: <strong>1</strong>" in page and "Twój głos" in page
    assert f'action="/glosowanie/{HOSTEL}"' in page
    assert f'action="/glosowanie/{HOTEL}"' not in page
    assert f'action="/glosowanie/{CLOSED}"' not in page


def test_vote_form_from_trip_tab_works_with_csrf(db_uri):
    app = make_app(db_uri, WTF_CSRF_ENABLED=True)
    client = app.test_client()
    with app.app_context():
        user_id = User.query.filter_by(name="Tomasz").one().id
    with client.session_transaction() as session:
        session["user_id"] = user_id
    page = client.get(f"/calendar?wyjazd={TRIP_A}").get_data(as_text=True)
    token = page.split('name="csrf_token" type="hidden" value="')[1].split('"')[0]

    response = client.post(f"/glosowanie/{HOTEL}", data={"csrf_token": token, "trip_id": TRIP_A},
                           follow_redirects=True)

    assert "Głos został zapisany. Liczba głosów: 1." in response.get_data(as_text=True)
    assert votes_in_db(app, HOTEL) == 1


def withdraw(client, proposal_id, trip_id=TRIP_A):
    return client.post(f"/glosowanie/{proposal_id}/wycofaj", data={"trip_id": trip_id}, follow_redirects=True)


def test_member_withdraws_vote_and_count_decreases(app):
    tomasz = client_of(app, "Tomasz")
    vote(tomasz, HOTEL)
    vote(client_of(app, "Pawel"), HOTEL)

    response = withdraw(tomasz, HOTEL)

    assert "Głos został wycofany. Liczba głosów: 1." in response.get_data(as_text=True)
    assert votes_in_db(app, HOTEL) == 1
    voting = trip_tab(app, tomasz)
    hotel = next(p for p in voting.categories[ACCOMMODATION] if p.id == HOTEL)
    assert hotel.votes == 1 and hotel.voted is False


def test_member_can_vote_again_after_withdrawing(app):
    tomasz = client_of(app, "Tomasz")
    vote(tomasz, HOTEL)
    withdraw(tomasz, HOTEL)

    response = vote(tomasz, HOTEL)

    assert "Głos został zapisany. Liczba głosów: 1." in response.get_data(as_text=True)


def test_withdrawing_without_vote_is_reported(app):
    response = withdraw(client_of(app, "Tomasz"), HOTEL)

    assert "Nie masz głosu na tę propozycję." in response.get_data(as_text=True)


def test_user_cannot_withdraw_vote_of_another_member(app):
    vote(client_of(app, "Tomasz"), HOTEL)

    response = withdraw(client_of(app, "Ola"), HOTEL)

    assert "Nie jesteś uczestnikiem tego wyjazdu." in response.get_data(as_text=True)
    assert votes_in_db(app, HOTEL) == 1


def test_cannot_withdraw_vote_after_voting_closed(app):
    with app.app_context():
        db.session.add(EventVote(trip_member_id=A_TOMASZ, event_id=CLOSED))
        db.session.commit()

    response = withdraw(client_of(app, "Tomasz"), CLOSED)

    assert "Głosowanie na tę propozycję jest zamknięte." in response.get_data(as_text=True)
    assert votes_in_db(app, CLOSED) == 1


def test_trip_tab_html_shows_withdraw_button_for_own_vote(app):
    tomasz = client_of(app, "Tomasz")
    vote(tomasz, HOTEL)

    page = tomasz.get(f"/calendar?wyjazd={TRIP_A}").get_data(as_text=True)

    assert f'action="/glosowanie/{HOTEL}/wycofaj"' in page
    assert f'action="/glosowanie/{HOSTEL}/wycofaj"' not in page


def test_concurrent_withdrawals_remove_vote_once(app):
    vote(client_of(app, "Tomasz"), HOTEL)

    with ThreadPoolExecutor(max_workers=3) as pool:
        pages = list(pool.map(lambda _: withdraw(client_of(app, "Tomasz"), HOTEL).get_data(as_text=True), range(3)))

    assert sum("Głos został wycofany." in page for page in pages) == 1
    assert votes_in_db(app, HOTEL) == 0


def add_category(client, name, trip_id=TRIP_A):
    return client.post("/glosowanie/kategorie", data={"name": name, "trip_id": trip_id}, follow_redirects=True)


def test_member_creates_category_shown_in_trip_tab(app):
    tomasz = client_of(app, "Tomasz")

    response = add_category(tomasz, "Restauracje")

    page = response.get_data(as_text=True)
    assert "Dodano kategorię „Restauracje”." in page
    assert '<h3 class="tf-voting-category-title">Restauracje</h3>' in page
    voting = trip_tab(app, tomasz)
    assert list(voting.labels) == [ACCOMMODATION, ATTRACTION, "Restauracje"]
    assert voting.categories["Restauracje"] == []
    with app.app_context():
        assert EventCategory.query.filter_by(trip_id=TRIP_A, name="Restauracje").count() == 1


def test_category_of_one_trip_is_not_visible_in_another(app):
    add_category(client_of(app, "Tomasz"), "Restauracje")

    assert "Restauracje" not in trip_tab(app, client_of(app, "Ola"), TRIP_B).labels


def test_votes_in_new_category_are_counted_separately(app):
    add_category(client_of(app, "Tomasz"), "Restauracje")
    with app.app_context():
        db.session.add(Event(trip_id=TRIP_A, name="Karczma", category="Restauracje"))
        db.session.commit()
        restaurant = Event.query.filter_by(name="Karczma").one().id
    tomasz = client_of(app, "Tomasz")

    vote(tomasz, restaurant)
    vote(tomasz, HOTEL)

    voting = trip_tab(app, tomasz)
    assert counts(voting, "Restauracje") == {restaurant: 1}
    assert counts(voting, ACCOMMODATION) == {HOTEL: 1, HOSTEL: 0}
    assert counts(voting, ATTRACTION) == {MUSEUM: 0, CLOSED: 0}


def test_duplicate_category_is_rejected(app):
    tomasz = client_of(app, "Tomasz")
    add_category(tomasz, "Restauracje")

    response = add_category(client_of(app, "Pawel"), "restauracje")

    assert "Taka kategoria już istnieje." in response.get_data(as_text=True)
    with app.app_context():
        assert EventCategory.query.count() == 1


def test_empty_category_name_is_rejected(app):
    response = add_category(client_of(app, "Tomasz"), "")

    assert "Podaj nazwę kategorii." in response.get_data(as_text=True)
    with app.app_context():
        assert EventCategory.query.count() == 0


def test_user_outside_group_cannot_create_category(app):
    response = add_category(client_of(app, "Ola"), "Restauracje", TRIP_A)

    assert "Nie jesteś uczestnikiem tego wyjazdu." in response.get_data(as_text=True)
    with app.app_context():
        assert EventCategory.query.count() == 0


def test_not_logged_in_user_cannot_create_category(app):
    response = app.test_client().post("/glosowanie/kategorie", data={"name": "Restauracje", "trip_id": TRIP_A})

    assert "/login" in response.headers["Location"]


def test_category_form_requires_csrf_token(db_uri):
    app = make_app(db_uri, WTF_CSRF_ENABLED=True)
    client = app.test_client()
    with app.app_context():
        user_id = User.query.filter_by(name="Tomasz").one().id
    with client.session_transaction() as session:
        session["user_id"] = user_id

    add_category(client, "Restauracje")

    with app.app_context():
        assert EventCategory.query.count() == 0


def test_every_trip_tab_page_has_csrf_token(db_uri):
    app = make_app(db_uri, WTF_CSRF_ENABLED=True)
    client = app.test_client()
    with app.app_context():
        user_id = User.query.filter_by(name="Tomasz").one().id
    with client.session_transaction() as session:
        session["user_id"] = user_id

    not_member_page = client.get(f"/calendar?wyjazd={TRIP_B}").get_data(as_text=True)
    token = not_member_page.split('<meta name="csrf-token" content="')[1].split('"')[0]
    response = client.post(f"/glosowanie/{HOTEL}", data={"csrf_token": token, "trip_id": TRIP_A},
                           follow_redirects=True)

    assert "Głos został zapisany." in response.get_data(as_text=True)


def add_proposal(client, name, category=ACCOMMODATION, trip_id=TRIP_A):
    return client.post("/glosowanie/propozycje", data={"name": name, "category": category, "trip_id": trip_id},
                       follow_redirects=True)


def delete_proposal(client, proposal_id, trip_id=TRIP_A):
    return client.post(f"/glosowanie/{proposal_id}/usun", data={"trip_id": trip_id}, follow_redirects=True)


def test_member_adds_proposal_and_can_vote_for_it(app):
    tomasz = client_of(app, "Tomasz")

    response = add_proposal(tomasz, "Hotel Kasprowy", ACCOMMODATION)

    assert "Dodano propozycję „Hotel Kasprowy”." in response.get_data(as_text=True)
    with app.app_context():
        added = Event.query.filter_by(trip_id=TRIP_A, name="Hotel Kasprowy").one()
        assert added.category == ACCOMMODATION
        added_id = added.id
    assert "Liczba głosów: 1." in vote(tomasz, added_id).get_data(as_text=True)
    assert counts(trip_tab(app, tomasz), ACCOMMODATION)[added_id] == 1


def test_proposal_from_link_is_shown_as_link(app):
    tomasz = client_of(app, "Tomasz")
    link = "https://www.booking.com/hotel/pl/tatry.html"

    add_proposal(tomasz, link, ATTRACTION)

    page = tomasz.get(f"/calendar?wyjazd={TRIP_A}").get_data(as_text=True)
    assert f'<a href="{link}" target="_blank" rel="noopener noreferrer">www.booking.com/hotel/pl/tatry.html</a>' in page
    proposal = next(p for p in trip_tab(app, tomasz).categories[ATTRACTION] if p.link == link)
    assert proposal.name == "www.booking.com/hotel/pl/tatry.html"


def test_proposal_is_added_to_category_of_its_form(app):
    tomasz = client_of(app, "Tomasz")
    add_category(tomasz, "Restauracje")

    add_proposal(tomasz, "Karczma", "Restauracje")

    voting = trip_tab(app, tomasz)
    assert [p.name for p in voting.categories["Restauracje"]] == ["Karczma"]
    assert "Karczma" not in [p.name for p in voting.categories[ACCOMMODATION]]


def test_proposal_for_unknown_category_is_rejected(app):
    response = add_proposal(client_of(app, "Tomasz"), "Karczma", "Restauracje")

    assert "Nie ma takiej kategorii." in response.get_data(as_text=True)
    with app.app_context():
        assert Event.query.filter_by(name="Karczma").count() == 0 and EventCategory.query.count() == 0


def test_every_category_has_own_add_proposal_form(app):
    tomasz = client_of(app, "Tomasz")
    add_category(tomasz, "Restauracje")

    page = tomasz.get(f"/calendar?wyjazd={TRIP_A}").get_data(as_text=True)

    assert page.count("+ Dodaj propozycję (wklej link)") == 3
    for category in (ACCOMMODATION, ATTRACTION, "Restauracje"):
        assert f'<input type="hidden" name="category" value="{category}" />' in page
    assert "Kategoria (opcjonalnie)" not in page


def test_adding_proposal_without_name_is_rejected(app):
    response = add_proposal(client_of(app, "Tomasz"), "")

    assert "Podaj nazwę propozycji albo wklej link." in response.get_data(as_text=True)


def test_duplicate_proposal_is_rejected(app):
    response = add_proposal(client_of(app, "Tomasz"), "Hotel Tatry")

    assert "Taka propozycja już istnieje." in response.get_data(as_text=True)
    with app.app_context():
        assert Event.query.filter_by(trip_id=TRIP_A, name="Hotel Tatry").count() == 1


def test_user_outside_group_cannot_add_proposal(app):
    response = add_proposal(client_of(app, "Ola"), "Hotel Kasprowy", trip_id=TRIP_A)

    assert "Nie jesteś uczestnikiem tego wyjazdu." in response.get_data(as_text=True)
    with app.app_context():
        assert Event.query.filter_by(name="Hotel Kasprowy").count() == 0


def test_organizer_deletes_proposal_with_votes(app):
    vote(client_of(app, "Tomasz"), HOTEL)

    response = delete_proposal(client_of(app, "Arek"), HOTEL)

    assert "Usunięto propozycję „Hotel Tatry”." in response.get_data(as_text=True)
    with app.app_context():
        assert db.session.get(Event, HOTEL) is None
    assert votes_in_db(app, HOTEL) == 0


def test_participant_cannot_delete_proposal(app):
    response = delete_proposal(client_of(app, "Tomasz"), HOTEL)

    assert "Tylko organizator może usuwać propozycje." in response.get_data(as_text=True)
    with app.app_context():
        assert db.session.get(Event, HOTEL) is not None


def test_closed_proposal_cannot_be_deleted(app):
    response = delete_proposal(client_of(app, "Arek"), CLOSED)

    assert "Głosowanie na tę propozycję jest zamknięte." in response.get_data(as_text=True)
    with app.app_context():
        assert db.session.get(Event, CLOSED) is not None


def test_delete_button_is_shown_only_to_organizer(app):
    organizer_page = client_of(app, "Arek").get(f"/calendar?wyjazd={TRIP_A}").get_data(as_text=True)
    member_page = client_of(app, "Tomasz").get(f"/calendar?wyjazd={TRIP_A}").get_data(as_text=True)

    assert f'action="/glosowanie/{HOTEL}/usun"' in organizer_page
    assert f'action="/glosowanie/{CLOSED}/usun"' not in organizer_page
    assert "/usun" not in member_page
    assert "+ Dodaj propozycję (wklej link)" in member_page


def test_add_proposal_form_requires_csrf_token(db_uri):
    app = make_app(db_uri, WTF_CSRF_ENABLED=True)
    client = app.test_client()
    with app.app_context():
        user_id = User.query.filter_by(name="Tomasz").one().id
    with client.session_transaction() as session:
        session["user_id"] = user_id

    add_proposal(client, "Hotel Kasprowy")

    with app.app_context():
        assert Event.query.filter_by(name="Hotel Kasprowy").count() == 0
