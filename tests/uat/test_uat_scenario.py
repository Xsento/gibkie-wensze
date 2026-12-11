"""Testy akceptacyjne (UAT) przez UI: pełny scenariusz biznesowy TripForge.

Jedna historia z życia grupy "Majówka w Tatrach" (Tomasz organizuje, Arkadiusz i Paweł uczestniczą):

    US-5  logowanie  ->  US-1  wspólny termin  ->  US-2  głosowanie na noclegi i atrakcje
    (US-3 harmonogram i US-4 koszty czekają na implementację: kroki są zaznaczone jako pominięte)

Każdy użytkownik ma własny kontekst przeglądarki, więc sesje się nie mieszają. Kroki są zależne
(stan jednego jest warunkiem następnego) i wykonują się w kolejności numeracji. Po błędzie
kolejne kroki są pomijane, a zrzuty ekranu lądują w tests/uat/artifacts/.

Uruchomienie:  python -m pytest tests/uat -v   (zob. README, sekcja "Testy akceptacyjne")
"""
import re

import pytest

pytest.importorskip("playwright.sync_api", reason="UAT wymaga pakietu playwright (requirements-uat.txt)")
from playwright.sync_api import expect  # noqa: E402

TRIP_TITLE = "Majówka w Tatrach"
MEMBERS = 3

# terminy użyte w scenariuszu (okno wyjazdu z init-db: 1.10.2026 – 28.02.2027)
D10, D11, D12, D13, D14 = (f"2026-10-{d}" for d in (10, 11, 12, 13, 14))


# ----------------------------------------------------------------------------- pomocnicze

def alert(page, text):
    return page.locator(".alert", has_text=text)


def log_in(actor, password=None):
    page = actor.page
    page.goto("/login")
    page.locator("#email").fill(actor.email)
    page.locator("#password").fill(password or actor.password)
    page.get_by_role("button", name="Zaloguj się").click()


def open_trip(actor):
    """Z listy "Twoje podróże" wchodzi do planu wyjazdu (kalendarz + głosowanie)."""
    page = actor.page
    page.goto("/")
    page.get_by_role("link", name="Otwórz plan podróży").first.click()
    expect(page.locator("h1.tf-page-title")).to_have_text(TRIP_TITLE)


def cell(page, day_number):
    """Komórka kalendarza dla dnia bieżącego miesiąca (bez dni sąsiednich miesięcy)."""
    return page.locator(".tf-calendar-day:not(.is-outside)").nth(day_number - 1)


def day_button(page, iso):
    return page.locator(f'form.tf-calendar-form:has(input[name="day"][value="{iso}"]) button')


def toggle_day(actor, iso):
    day_button(actor.page, iso).click()


def mark_days(actor, *isos):
    for iso in isos:
        toggle_day(actor, iso)
        expect(day_button(actor.page, iso)).to_have_attribute("aria-pressed", "true")


def proposal(page, name):
    return page.locator("li.tf-voting-item").filter(has_text=name)


def category_block(page, label):
    return page.locator(".tf-voting-category").filter(
        has=page.get_by_role("heading", name=label, exact=True))


def votes_of(page, name):
    return proposal(page, name).locator(".tf-voting-votes strong")


def vote(actor, name):
    proposal(actor.page, name).get_by_role("button", name="Głosuj", exact=True).click()


def add_proposal(actor, category, text):
    block = category_block(actor.page, category)
    block.locator("summary").click()
    block.get_by_label(f"Nowa propozycja: {category}").fill(text)
    block.get_by_role("button", name="Dodaj", exact=True).click()


# ----------------------------------------------------------------------------- US-5: logowanie

def test_01_us5_anonymous_user_is_sent_to_login(pawel):
    page = pawel.page
    for path in ("/", "/calendar"):
        page.goto(path)
        expect(page).to_have_url(re.compile(r"/login$"))
    expect(page.get_by_role("button", name="Zaloguj się")).to_be_visible()


def test_02_us5_wrong_password_is_rejected(tomasz):
    log_in(tomasz, password="zle-haslo-123")
    expect(tomasz.page).to_have_url(re.compile(r"/login$"))
    expect(alert(tomasz.page, "Nieprawidłowy e-mail lub hasło.")).to_be_visible()


def test_03_us5_organizer_logs_in_and_sees_his_trip(tomasz):
    log_in(tomasz)
    page = tomasz.page
    expect(page).to_have_url(re.compile(r"/$"))
    expect(page.get_by_role("heading", name="Twoje podróże")).to_be_visible()
    expect(page.locator(".tf-user-chip-name")).to_have_text("Tomasz")
    trip = page.locator(".tf-trip-card").filter(has_text=TRIP_TITLE)
    expect(trip).to_have_count(1)
    expect(trip.locator(".tf-role-badge")).to_have_text("Organizujesz")
    expect(trip).to_contain_text(f"{MEMBERS} osób")


def test_04_us5_participants_log_in(arkadiusz, pawel):
    for actor in (arkadiusz, pawel):
        log_in(actor)
        page = actor.page
        expect(page).to_have_url(re.compile(r"/$"))
        expect(page.locator(".tf-user-chip-name")).to_have_text(actor.name)
        trip = page.locator(".tf-trip-card").filter(has_text=TRIP_TITLE)
        expect(trip.locator(".tf-role-badge")).to_have_text("Uczestniczysz")


# ----------------------------------------------------------------------------- US-1: wspólny termin

def test_05_us1_empty_calendar_and_roles(tomasz, arkadiusz):
    open_trip(tomasz)
    page = tomasz.page
    expect(page.locator(".tf-eyebrow")).to_contain_text(f"Liczba osób: {MEMBERS}")
    expect(page.locator(".tf-card-heading h2").first).to_contain_text("Październik 2026")
    expect(page.locator(".tf-calendar .tf-day-count")).to_have_count(0)  # nikt jeszcze nie zaznaczył dni
    expect(page.get_by_role("heading", name="Zatwierdź termin")).to_be_visible()  # organizator

    open_trip(arkadiusz)
    expect(arkadiusz.page.get_by_role("heading", name="Zatwierdź termin")).to_have_count(0)  # uczestnik


def test_06_us1_organizer_marks_his_days(tomasz):
    open_trip(tomasz)
    mark_days(tomasz, D10, D11, D12)
    for n in (10, 11, 12):
        expect(cell(tomasz.page, n).locator(".tf-day-count")).to_have_text(f"1/{MEMBERS}")
        expect(cell(tomasz.page, n)).to_have_class(re.compile(r"\bis-mine\b"))


def test_07_us1_participant_sees_others_and_adds_own_availability(arkadiusz):
    open_trip(arkadiusz)
    page = arkadiusz.page
    # widzi dostępność Tomasza zanim zaznaczy cokolwiek sam
    expect(cell(page, 10).locator(".tf-day-count")).to_have_text(f"1/{MEMBERS}")
    expect(cell(page, 10)).not_to_have_class(re.compile(r"\bis-mine\b"))
    expect(cell(page, 10)).to_have_attribute("title", re.compile("Tomasz"))

    mark_days(arkadiusz, D10, D11, D12, D13)
    expect(cell(page, 10).locator(".tf-day-count")).to_have_text(f"2/{MEMBERS}")
    expect(cell(page, 10)).to_have_attribute("title", re.compile(r"w tym Ty.*Arkadiusz.*Tomasz"))
    expect(cell(page, 13).locator(".tf-day-count")).to_have_text(f"1/{MEMBERS}")


def test_08_us1_last_participant_makes_common_days_visible(pawel):
    open_trip(pawel)
    page = pawel.page
    mark_days(pawel, D10, D11, D12)
    for n in (10, 11, 12):
        expect(cell(page, n).locator(".tf-day-count")).to_have_text(f"3/{MEMBERS}")
        expect(cell(page, n)).to_have_class(re.compile(r"\bis-all\b"))  # dostępni wszyscy
    expect(cell(page, 13).locator(".tf-day-count")).to_have_text(f"1/{MEMBERS}")
    expect(cell(page, 13)).not_to_have_class(re.compile(r"\bis-all\b"))


def test_09_us1_clicking_again_withdraws_availability(pawel):
    open_trip(pawel)
    page = pawel.page
    mark_days(pawel, D14)
    expect(cell(page, 14).locator(".tf-day-count")).to_have_text(f"1/{MEMBERS}")
    toggle_day(pawel, D14)
    expect(day_button(page, D14)).to_have_attribute("aria-pressed", "false")
    expect(cell(page, 14).locator(".tf-day-count")).to_have_count(0)


def test_10_us1_organizer_sees_the_group_consensus(tomasz):
    open_trip(tomasz)
    page = tomasz.page
    for n in (10, 11, 12):
        expect(cell(page, n).locator(".tf-day-count")).to_have_text(f"3/{MEMBERS}")
    expect(cell(page, 13).locator(".tf-day-count")).to_have_text(f"1/{MEMBERS}")
    expect(cell(page, 14).locator(".tf-day-count")).to_have_count(0)


def test_11_us1_days_outside_the_trip_window_cannot_be_marked(tomasz):
    page = tomasz.page
    open_trip(tomasz)
    page.locator(".tf-month-change a").first.click()  # ◀ wrzesień 2026, przed oknem wyjazdu
    expect(page.locator(".tf-card-heading h2").first).to_contain_text("Wrzesień 2026")
    expect(page.locator("form.tf-calendar-form")).to_have_count(0)
    page.locator(".tf-month-change a").last.click()  # ▶ z powrotem październik
    expect(page.locator(".tf-card-heading h2").first).to_contain_text("Październik 2026")
    expect(page.locator("form.tf-calendar-form")).not_to_have_count(0)


def test_12_us1_end_before_start_is_rejected(tomasz):
    open_trip(tomasz)
    page = tomasz.page
    page.locator("#start_date").fill("2026-10-12")
    page.locator("#end_date").fill("2026-10-10")
    page.get_by_role("button", name="Zatwierdź", exact=True).click()
    expect(alert(page, "Data końcowa nie może być wcześniejsza niż początkowa.")).to_be_visible()
    expect(page.locator(".tf-badge-success", has_text="Zatwierdzono")).to_have_count(0)


def test_13_us1_organizer_approves_the_common_date(tomasz):
    open_trip(tomasz)
    page = tomasz.page
    page.locator("#start_date").fill("2026-10-10")
    page.locator("#end_date").fill("2026-10-12")
    page.get_by_role("button", name="Zatwierdź", exact=True).click()

    expect(alert(page, "Termin zatwierdzony.")).to_be_visible()
    expect(page.locator(".tf-badge-success", has_text="Zatwierdzono")).to_have_text("Zatwierdzono 10–12 października")
    for n in (10, 11, 12):
        expect(cell(page, n)).to_have_class(re.compile(r"\bis-approved\b"))
    expect(cell(page, 9)).not_to_have_class(re.compile(r"\bis-approved\b"))
    expect(cell(page, 13)).not_to_have_class(re.compile(r"\bis-approved\b"))
    # po zatwierdzeniu kalendarz jest zablokowany, a formularz zatwierdzania znika
    expect(page.locator("form.tf-calendar-form")).to_have_count(0)
    expect(page.get_by_role("heading", name="Zatwierdź termin")).to_have_count(0)
    expect(cell(page, 10).locator(".tf-day-count")).to_have_text(f"3/{MEMBERS}")  # zliczenia zostają


def test_14_us1_participants_see_the_approved_date_and_locked_calendar(arkadiusz, pawel):
    for actor in (arkadiusz, pawel):
        open_trip(actor)
        page = actor.page
        expect(page.locator(".tf-badge-success", has_text="Zatwierdzono")).to_have_text("Zatwierdzono 10–12 października")
        expect(page.locator("form.tf-calendar-form")).to_have_count(0)
        expect(cell(page, 10)).to_have_class(re.compile(r"\bis-approved\b"))


# ----------------------------------------------------------------------------- US-2: głosowanie

def test_15_us2_voting_is_open_with_proposed_places(arkadiusz):
    open_trip(arkadiusz)
    page = arkadiusz.page
    expect(page.get_by_role("heading", name="Głosowanie", exact=True)).to_be_visible()
    expect(page.locator(".tf-voting-heading .tf-badge")).to_have_text("Głosowanie otwarte")
    expect(category_block(page, "Noclegi").locator("li.tf-voting-item")).to_have_count(2)
    expect(category_block(page, "Atrakcje").locator("li.tf-voting-item")).to_have_count(2)
    for name in ("Schronisko na Hali Ornak", "Pensjonat pod Giewontem", "Morskie Oko", "Termy Chochołowskie"):
        expect(votes_of(page, name)).to_have_text("0")
    expect(proposal(page, "Pensjonat pod Giewontem")).to_contain_text("(Zakopane)")


def test_16_us2_casting_a_vote_increments_the_counter_by_one(arkadiusz):
    open_trip(arkadiusz)
    page = arkadiusz.page
    vote(arkadiusz, "Pensjonat pod Giewontem")
    expect(alert(page, "Głos został zapisany. Liczba głosów: 1.")).to_be_visible()
    item = proposal(page, "Pensjonat pod Giewontem")
    expect(votes_of(page, "Pensjonat pod Giewontem")).to_have_text("1")
    expect(item).to_have_class(re.compile(r"\bis-voted\b"))
    expect(item.locator(".tf-voting-tag.is-mine")).to_have_text("Twój głos")
    expect(item.get_by_role("button", name="Wycofaj głos")).to_be_visible()
    expect(item.get_by_role("button", name="Głosuj", exact=True)).to_have_count(0)  # drugi głos niemożliwy
    expect(votes_of(page, "Schronisko na Hali Ornak")).to_have_text("0")  # inne propozycje bez zmian


def test_17_us2_votes_of_the_whole_group_add_up(pawel, tomasz):
    for actor, expected in ((pawel, 2), (tomasz, 3)):
        open_trip(actor)
        vote(actor, "Pensjonat pod Giewontem")
        expect(alert(actor.page, f"Głos został zapisany. Liczba głosów: {expected}.")).to_be_visible()
    # każdy może głosować też w innej kategorii
    open_trip(pawel)
    vote(pawel, "Morskie Oko")
    expect(votes_of(pawel.page, "Morskie Oko")).to_have_text("1")
    open_trip(tomasz)
    vote(tomasz, "Termy Chochołowskie")
    expect(votes_of(tomasz.page, "Termy Chochołowskie")).to_have_text("1")


def test_18_us2_withdrawing_a_vote_decrements_the_counter(pawel):
    open_trip(pawel)
    page = pawel.page
    proposal(page, "Morskie Oko").get_by_role("button", name="Wycofaj głos").click()
    expect(alert(page, "Głos został wycofany. Liczba głosów: 0.")).to_be_visible()
    expect(votes_of(page, "Morskie Oko")).to_have_text("0")
    expect(proposal(page, "Morskie Oko").get_by_role("button", name="Głosuj", exact=True)).to_be_visible()
    expect(votes_of(page, "Pensjonat pod Giewontem")).to_have_text("3")  # pozostałe głosy nietknięte


def test_19_us2_other_users_see_the_current_tally(arkadiusz):
    open_trip(arkadiusz)
    page = arkadiusz.page
    expect(votes_of(page, "Pensjonat pod Giewontem")).to_have_text("3")
    expect(votes_of(page, "Schronisko na Hali Ornak")).to_have_text("0")
    expect(votes_of(page, "Termy Chochołowskie")).to_have_text("1")
    expect(proposal(page, "Termy Chochołowskie").locator(".tf-voting-tag.is-mine")).to_have_count(0)


def test_20_us2_participant_adds_a_proposal_from_a_link(arkadiusz):
    open_trip(arkadiusz)
    page = arkadiusz.page
    url = "https://example.com/noclegi/chata-pod-lasem"
    add_proposal(arkadiusz, "Noclegi", url)
    expect(alert(page, "Dodano propozycję")).to_be_visible()
    item = proposal(page, "example.com/noclegi/chata-pod-lasem")
    expect(item).to_have_count(1)
    expect(item.get_by_role("link")).to_have_attribute("href", url)
    expect(item.get_by_role("link")).to_have_attribute("target", "_blank")
    expect(votes_of(page, "example.com/noclegi/chata-pod-lasem")).to_have_text("0")


def test_21_us2_participant_adds_a_plain_name_proposal_and_duplicates_are_refused(arkadiusz):
    open_trip(arkadiusz)
    page = arkadiusz.page
    add_proposal(arkadiusz, "Atrakcje", "Kolejka na Kasprowy Wierch")
    expect(alert(page, "Dodano propozycję „Kolejka na Kasprowy Wierch”.")).to_be_visible()
    expect(proposal(page, "Kolejka na Kasprowy Wierch")).to_have_count(1)

    add_proposal(arkadiusz, "Atrakcje", "Kolejka na Kasprowy Wierch")
    expect(alert(page, "Taka propozycja już istnieje.")).to_be_visible()
    expect(proposal(page, "Kolejka na Kasprowy Wierch")).to_have_count(1)


def test_22_us2_participant_creates_a_category_and_others_use_it(pawel, arkadiusz):
    open_trip(pawel)
    page = pawel.page
    form = page.locator(".tf-voting-category-form")
    form.locator('input[name="name"]').fill("Restauracje")
    form.get_by_role("button", name="Dodaj kategorię").click()
    expect(alert(page, "Dodano kategorię „Restauracje”.")).to_be_visible()
    expect(category_block(page, "Restauracje")).to_contain_text("Brak propozycji.")

    form.locator('input[name="name"]').fill("restauracje")  # wielkość liter nie tworzy duplikatu
    form.get_by_role("button", name="Dodaj kategorię").click()
    expect(alert(page, "Taka kategoria już istnieje.")).to_be_visible()

    open_trip(arkadiusz)  # inny uczestnik widzi nową kategorię i dodaje do niej propozycję
    add_proposal(arkadiusz, "Restauracje", "Karczma Zbójnicka")
    expect(alert(arkadiusz.page, "Dodano propozycję „Karczma Zbójnicka”.")).to_be_visible()
    expect(category_block(arkadiusz.page, "Restauracje").locator("li.tf-voting-item")).to_have_count(1)


def test_23_us2_only_the_organizer_can_delete_proposals(arkadiusz, tomasz):
    open_trip(arkadiusz)
    expect(arkadiusz.page.get_by_role("button", name=re.compile("^Usuń propozycję"))).to_have_count(0)

    open_trip(tomasz)
    page = tomasz.page
    name = "example.com/noclegi/chata-pod-lasem"
    page.get_by_role("button", name=f"Usuń propozycję {name}").click()
    expect(alert(page, f"Usunięto propozycję „{name}”.")).to_be_visible()
    expect(proposal(page, name)).to_have_count(0)
    expect(proposal(page, "Pensjonat pod Giewontem")).to_have_count(1)  # reszta bez zmian


def test_24_final_state_of_the_trip_plan(tomasz):
    """Organizator na koniec widzi komplet ustaleń: termin oraz zwycięski nocleg."""
    open_trip(tomasz)
    page = tomasz.page
    expect(page.locator(".tf-badge-success", has_text="Zatwierdzono")).to_have_text("Zatwierdzono 10–12 października")
    expect(votes_of(page, "Pensjonat pod Giewontem")).to_have_text("3")
    expect(proposal(page, "Pensjonat pod Giewontem").locator(".tf-voting-tag.is-mine")).to_have_text("Twój głos")
    expect(votes_of(page, "Schronisko na Hali Ornak")).to_have_text("0")


def test_25_us5_logout_ends_the_session(tomasz):
    page = tomasz.page
    page.locator(".tf-user-chip").click()
    page.get_by_role("link", name="Wyloguj").click()
    expect(page).to_have_url(re.compile(r"/login$"))
    page.goto("/")
    expect(page).to_have_url(re.compile(r"/login$"))
    page.goto("/calendar")
    expect(page).to_have_url(re.compile(r"/login$"))


# ----------------------------------------------------------------------------- jeszcze nie zaimplementowane

@pytest.mark.skip(reason="US-3 (harmonogram wydarzeń) nie jest jeszcze zaimplementowana")
def test_26_us3_organizer_adds_an_event_to_the_schedule():
    """G: organizator ma dostęp do harmonogramu. W: dodaje wydarzenie (nazwa, data, godzina).
    T: wydarzenie widać w harmonogramie we wskazanym terminie, także u uczestników."""


@pytest.mark.skip(reason="US-4 (szacunkowy koszt wyjazdu) nie jest jeszcze zaimplementowana")
def test_27_us4_participant_checks_total_and_per_person_cost():
    """G: zapisano koszty noclegu, transportu, wyżywienia i atrakcji. W: uczestnik otwiera sekcję kosztów.
    T: widzi łączny koszt i koszt na osobę."""
