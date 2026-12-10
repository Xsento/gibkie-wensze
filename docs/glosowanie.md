# US-2: Głosowanie na noclegi i atrakcje

> Jako uczestnik wyjazdu grupowego chcę głosować na propozycje noclegów i atrakcji, aby grupa mogła wspólnie wybrać interesujące nas miejsca.

Dokument opisuje backend głosowania, dodawanie i usuwanie propozycji, kategorie, widok w zakładce wyjazdu oraz testy jednostkowe i komponentowe.

## 1. Kryteria akceptacji (GWT) i ich realizacja

| Kryterium | Realizacja |
| --- | --- |
| **G:** użytkownik należy do grupy | `voting_service._get_member` szuka uczestnika (`TripMember`) w wyjeździe, do którego należy propozycja. Jeśli go nie znajdzie, zgłasza błąd „Nie jesteś uczestnikiem tego wyjazdu.” |
| **G:** głosowanie jest otwarte | `voting_service.is_open`: głosowanie jest otwarte, gdy `Event.voteDeadline` jest puste albo jeszcze nie minęło |
| **W:** użytkownik wybiera propozycję i zatwierdza głos | Przycisk „Głosuj” w zakładce wyjazdu wysyła `POST /glosowanie/<id>` |
| **T:** system zapisuje głos | Zapis wiersza w tabeli `event_votes` (`EventVote`) |
| **T:** system aktualizuje liczbę głosów | Licznik liczony zapytaniem `COUNT` w bazie. Po zapisie pojawia się komunikat „Głos został zapisany. Liczba głosów: N.” i licznik przy propozycji |

## 2. Architektura

Głosowanie korzysta z tego samego podziału warstw co kalendarz (US-1):

```
routes/voting.py, routes/main.py   →   services/voting_service.py   →   repositories/voting_repository.py   →   models.py
(formularze, przekierowania, flash)    (reguły biznesowe)                 (zapytania SQLAlchemy)                  (Event, EventVote, EventCategory)
```

Członkostwo w grupie sprawdza istniejące `calendar_repository` (`get_member`, `get_membership`).

### 2.1 Model danych

| Model / tabela | Pola | Rola |
| --- | --- | --- |
| `Event` / `events` | `trip_id`, `name`, `description`, `location`, `category`, `date`, `voteDeadline` | Propozycja przypisana do wyjazdu. Jej rodzaj określa pole `category`. Nazwa jest unikalna w obrębie wyjazdu (`uq_trip_event_name`) |
| `EventVote` / `event_votes` | `trip_member_id`, `event_id`, `vote` | Głos. Łączy uczestnika, czyli użytkownika i grupę, z konkretną propozycją. Unikalność `(trip_member_id, event_id)` (`uq_member_event`) |
| `EventCategory` / `event_categories` | `trip_id`, `name` | Kategoria dodana przez uczestników danego wyjazdu. Unikalność `(trip_id, name)` (`uq_trip_category_name`) |

Modele `Event` i `EventVote` pochodzą z commita `ec5ce7f`. Uzupełniliśmy w nich:
- `Event.trip_id` (FK do `trips`). Bez tego relacja `Trip.events` nie miała warunku złączenia i aplikacja nie startowała.
- Unikalność nazwy propozycji w obrębie wyjazdu zamiast w całej bazie.
- Relacje `Trip.events`, `Trip.categories`, `TripMember.votes`, `Event.votes`.

```python
# app/models.py
class Event(db.Model):
    __tablename__ = 'events'

    id = db.Column(db.Integer, primary_key=True)
    trip_id = db.Column(db.Integer, db.ForeignKey('trips.id', ondelete='CASCADE'), nullable=False)
    name = db.Column(db.String(80), nullable=False)
    description = db.Column(db.String(500))
    location = db.Column(db.String(80))
    category = db.Column(db.String(32), nullable=False)
    date = db.Column(db.DateTime)
    voteDeadline = db.Column(db.DateTime)

    votes = db.relationship('EventVote', backref='event', lazy=True, cascade='all, delete-orphan')

    __table_args__ = (
        UniqueConstraint('trip_id', 'name', name='uq_trip_event_name'),
    )


class EventVote(db.Model):
    __tablename__ = 'event_votes'

    id = db.Column(db.Integer, primary_key=True)
    trip_member_id = db.Column(db.Integer, db.ForeignKey('trip_members.id', ondelete='CASCADE'), nullable=False)
    event_id = db.Column(db.Integer, db.ForeignKey('events.id', ondelete='CASCADE'), nullable=False)
    vote = db.Column(db.Boolean, nullable=False, default=True)

    __table_args__ = (
        UniqueConstraint('trip_member_id', 'event_id', name='uq_member_event'),
    )


class EventCategory(db.Model):
    __tablename__ = 'event_categories'

    id = db.Column(db.Integer, primary_key=True)
    trip_id = db.Column(db.Integer, db.ForeignKey('trips.id', ondelete='CASCADE'), nullable=False)
    name = db.Column(db.String(32), nullable=False)

    __table_args__ = (
        UniqueConstraint('trip_id', 'name', name='uq_trip_category_name'),
    )
```

### 2.2 Kategorie

- Wbudowane kategorie `nocleg` („Noclegi”) i `atrakcja` („Atrakcje”) są w `voting_service.CATEGORIES` i nie wymagają wpisów w bazie.
- Uczestnik może dodać własną kategorię (np. „Restauracje”) formularzem pod listą propozycji. Taka kategoria obowiązuje tylko w jego wyjeździe.
- `voting_service.categories_of_trip(trip_id)` zwraca wszystkie kategorie wyjazdu jako słownik `{klucz: etykieta}`.
- Nazwa kategorii jest wymagana i może mieć najwyżej 32 znaki. Nie może powtarzać istniejącej kategorii, przy czym wielkość liter nie ma znaczenia, a porównanie obejmuje też „nocleg”, „Noclegi” itd.
- Liczniki są liczone dla każdej propozycji osobno, a widok grupuje propozycje według kategorii. Dlatego głosy w jednej kategorii nie wpływają na wyniki innej.
- Wydarzenia z kategorią spoza listy wyjazdu nie są propozycjami do głosowania.

```python
# app/services/voting_service.py
ACCOMMODATION = "nocleg"
ATTRACTION = "atrakcja"
CATEGORIES = {ACCOMMODATION: "Noclegi", ATTRACTION: "Atrakcje"}
MAX_CATEGORY_LENGTH = 32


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


def categories_of_trip(trip_id):
    labels = dict(CATEGORIES)
    labels.update((category.name, category.name) for category in repo.categories_of_trip(trip_id))
    return labels
```

### 2.3 Dodawanie i usuwanie propozycji

- **Dodawanie:** każdy uczestnik wyjazdu może dodać propozycję przyciskiem „+ Dodaj propozycję (wklej link)”, który rozwija formularz z polami „Kategoria (opcjonalnie)” i „Wpisz nazwę lub wklej link”.
  - Zwykły tekst staje się nazwą propozycji (najwyżej 80 znaków).
  - Link (`http://` lub `https://`, najwyżej 500 znaków) jest zapisywany w `Event.description`. Nazwą zostaje adres bez protokołu, np. `www.booking.com/hotel/pl/tatry.html`, w razie potrzeby skrócony do 80 znaków. W widoku nazwa jest linkiem otwieranym w nowej karcie (`rel="noopener noreferrer"`).
  - Puste pole kategorii oznacza „nocleg”. Wpisana kategoria jest dopasowywana do istniejących bez względu na wielkość liter, zarówno po kluczu, jak i po etykiecie („nocleg”, „Noclegi”, „ATRAKCJE”). Nieznana kategoria jest tworzona automatycznie przez `create_category`, z tą samą walidacją. Pole ma podpowiedzi z istniejących kategorii (`<datalist>`).
  - Nazwa propozycji jest unikalna w obrębie wyjazdu (`uq_trip_event_name`). Duplikat daje komunikat „Taka propozycja już istnieje.”
- **Usuwanie:** przycisk „×” przy propozycji widzi tylko organizator wyjazdu i tylko przy otwartym głosowaniu. Usunięcie propozycji usuwa też jej głosy (`cascade='all, delete-orphan'` oraz `ON DELETE CASCADE`). Serwis sprawdza te same warunki niezależnie od widoku, więc żądanie wysłane z pominięciem przycisku też jest odrzucane.

```python
# app/services/voting_service.py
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
```

### 2.4 Metoda głosowania

Reguły są w słowniku `voting_service.POLICIES`, a wybiera się je zmienną konfiguracyjną `VOTING_POLICY`:

| Wartość | Reguła |
| --- | --- |
| `jeden_na_propozycje` (domyślna, zgodna z FR-2) | Jeden głos uczestnika na daną propozycję. Można głosować na kilka propozycji |
| `jeden_na_kategorie` | Jeden głos uczestnika w danej kategorii, np. jeden nocleg i jedna atrakcja |

Nowa reguła to kolejny wpis `VotingPolicy(already_voted, message)` w tym słowniku.

```python
# app/services/voting_service.py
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
```

```python
# app/__init__.py
app.config["VOTING_POLICY"] = os.getenv("VOTING_POLICY", "jeden_na_propozycje")
```

Oddanie głosu, czyli główna funkcja logiki biznesowej:

```python
# app/services/voting_service.py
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


def is_open(event, now=None):
    return event.voteDeadline is None or (now or datetime.now()) < event.voteDeadline
```

### 2.5 Endpointy

| Metoda i adres | Działanie |
| --- | --- |
| `GET /calendar?wyjazd=<id>` | Zakładka wyjazdu: kalendarz oraz sekcja „Głosowanie” (zmienna `voting` w `calendar.html`) |
| `POST /glosowanie/<id>` | Oddanie głosu. Pokazuje komunikat i wraca do zakładki wyjazdu |
| `POST /glosowanie/<id>/wycofaj` | Wycofanie własnego głosu, możliwe tylko przy otwartym głosowaniu |
| `POST /glosowanie/kategorie` | Utworzenie kategorii (pola `name`, `trip_id`) |
| `POST /glosowanie/propozycje` | Dodanie propozycji (pola `name`, czyli nazwa lub link, oraz opcjonalne `category` i `trip_id`) |
| `POST /glosowanie/<id>/usun` | Usunięcie propozycji razem z głosami, tylko organizator i tylko przy otwartym głosowaniu |
| `GET /glosowanie/` | Przekierowanie do zakładki wyjazdu (dawny adres) |

Wszystkie formularze POST wymagają tokenu CSRF (`VoteForm`, `ProposalForm`, `CategoryForm`). Niezalogowany użytkownik jest przekierowywany do `/login`.

```python
# app/routes/voting.py
def handle_vote(action, message):
    if not g.user and not current_app.config["ALLOW_ACT_AS"]:
        return redirect(url_for("auth.login"))
    form = VoteForm()
    if not form.validate_on_submit():
        flash_errors(form)
        return back_to(form.trip_id.data)
    try:
        result = action()
    except VotingError as e:
        flash(str(e), "danger")
        return back_to(form.trip_id.data)
    flash(f"{message} Liczba głosów: {result.votes}.", "success")
    return back_to(result.trip_id)


@bp.route("/<int:proposal_id>", methods=["POST"])
def vote(proposal_id):
    return handle_vote(lambda: voting_service.cast_vote(current_member_id(), proposal_id,
                                                        current_app.config["VOTING_POLICY"]),
                       "Głos został zapisany.")


@bp.route("/<int:proposal_id>/wycofaj", methods=["POST"])
def withdraw(proposal_id):
    return handle_vote(lambda: voting_service.withdraw_vote(current_member_id(), proposal_id),
                       "Głos został wycofany.")
```

Zakładka wyjazdu (`app/routes/main.py`) dołącza dane głosowania do widoku kalendarza:

```python
voting = None
if view:
    try:
        voting = voting_service.get_voting(member_id, view.trip_id, current_app.config["VOTING_POLICY"])
    except VotingError as e:
        flash(str(e), "danger")
```

### 2.6 Zabezpieczenia i spójność danych

| Zagrożenie | Zabezpieczenie |
| --- | --- |
| Głos osoby spoza grupy lub na propozycję innej grupy | Uczestnik jest wyszukiwany w wyjeździe, do którego należy propozycja (`_get_member`) |
| Głos po zamknięciu głosowania | `is_open` sprawdzane przed zapisem i przed wycofaniem |
| Ponowny głos | Reguła z `POLICIES` oraz unikalność `uq_member_event` w bazie. `IntegrityError` jest zamieniany na komunikat |
| Równoczesne głosy różnych osób | Licznik nie jest przechowywany. Liczy go `COUNT` w bazie, więc nie ma utraconych aktualizacji |
| Równoczesne głosy tej samej osoby (reguła „jeden na kategorię”) | `SELECT … FOR UPDATE` na wierszu uczestnika (`lock_member`) szereguje sprawdzenie i zapis |
| Równoczesne wycofania | Jedno zapytanie `DELETE`. Kolejne zwraca 0 usuniętych wierszy i komunikat „Nie masz głosu na tę propozycję.” |
| CSRF | Token w każdym formularzu oraz w `<meta name="csrf-token">` w `base.html` na każdej stronie |
| Usunięcie cudzej propozycji przez zwykłego uczestnika | `delete_proposal` wymaga `TripMember.is_organizer` w wyjeździe tej propozycji |
| Złośliwy link (`javascript:` itp.) | Za link uznawany jest tylko tekst zaczynający się od `http://` lub `https://`. Każdy inny tekst trafia do nazwy, którą Jinja wyświetla z escapowaniem |

Zapytania, od których zależy spójność danych:

```python
# app/repositories/voting_repository.py
def lock_member(member_id):
    db.session.execute(select(TripMember.id).where(TripMember.id == member_id).with_for_update())


def delete_vote(member_id, event_id):
    deleted = EventVote.query.filter_by(trip_member_id=member_id, event_id=event_id).delete()
    db.session.commit()
    return deleted


def count_votes(event_id):
    return EventVote.query.filter_by(event_id=event_id, vote=True).count()
```

## 3. Widok

Sekcja „Głosowanie” w `app/templates/calendar.html` (prawa kolumna obok kalendarza) zawiera:
- plakietkę „Głosowanie otwarte” albo „Głosowanie zamknięte”,
- listę propozycji w każdej kategorii z liczbą głosów, oznaczeniem „Twój głos” oraz przyciskami „Głosuj” i „Wycofaj głos”; propozycje z linkiem mają klikalną nazwę,
- przycisk „×” (usuń propozycję), widoczny tylko dla organizatora,
- przycisk „+ Dodaj propozycję (wklej link)”, który rozwija formularz: kategoria, nazwa lub link, „Dodaj” i „×” (anuluj). Działa bez JavaScriptu, na elemencie `<details>`,
- formularz „Nowa kategoria” na dole sekcji.

Komunikaty o sukcesie i błędach (flash) wyświetla `base.html`, tak samo jak dla kalendarza.

```html
<!-- app/templates/calendar.html (fragment) -->
{% for category, label in voting.labels.items() %}
  <h3 class="tf-voting-category-title">{{ label }}</h3>
  {% for p in voting.categories[category] %}
    <strong>{{ p.name }}</strong> Głosy: <strong>{{ p.votes }}</strong>
    {% if p.open and not p.voted %}
      <form method="post" action="{{ url_for('voting.vote', proposal_id=p.id) }}">
        {{ vote_form.csrf_token }}
        <input type="hidden" name="trip_id" value="{{ view.trip_id }}" />
        <button type="submit" class="tf-btn-vote tf-btn-cast">Głosuj</button>
      </form>
    {% endif %}
  {% endfor %}
{% endfor %}

<details class="tf-voting-add">
  <summary>+ Dodaj propozycję (wklej link)</summary>
  <form method="post" action="{{ url_for('voting.add_proposal') }}" class="tf-voting-add-form">
    {{ proposal_form.csrf_token }}
    <input type="hidden" name="trip_id" value="{{ view.trip_id }}" />
    {{ proposal_form.category(placeholder="Kategoria (opcjonalnie)", list="tf-voting-categories", class="tf-voting-add-category") }}
    {{ proposal_form.name(placeholder="Wpisz nazwę lub wklej link", class="tf-voting-add-name") }}
    <button type="submit" class="tf-btn-vote tf-btn-cast">Dodaj</button>
    <button type="button" class="tf-btn-delete" onclick="this.closest('details').open = false">×</button>
  </form>
</details>

<form method="post" action="{{ url_for('voting.add_category') }}" class="tf-voting-category-form">
  {{ category_form.csrf_token }}
  <input type="hidden" name="trip_id" value="{{ view.trip_id }}" />
  {{ category_form.name(placeholder="np. Restauracje", maxlength=32) }}
  <button type="submit" class="tf-btn-vote tf-btn-cast">Dodaj kategorię</button>
</form>
```

## 4. Migracje i dane przykładowe

| Plik | Opis |
| --- | --- |
| `migrations/002_events_votes.sql` | Tabele `events` i `event_votes` |
| `migrations/003_event_categories.sql` | Tabela `event_categories` |

Nowa baza: `flask --app run init-db` tworzy wszystkie tabele i 4 przykładowe propozycje.

Istniejąca baza w Dockerze, bez kasowania danych:

```
docker cp migrations/003_event_categories.sql tripforge_db:/tmp/
docker exec tripforge_db psql -U gibki_wonsz -d tripforge_db -f /tmp/003_event_categories.sql
```

Obie migracje można bezpiecznie uruchomić ponownie (`CREATE TABLE IF NOT EXISTS`). Na PostgreSQL 16 sprawdziliśmy, że schemat po migracji jest identyczny ze schematem tworzonym z modeli.

## 5. Testy

Uruchomienie: `pytest -q`. Każdy test komponentowy dostaje własną, tymczasową bazę SQLite, więc rzeczywiste dane nie są modyfikowane.

### 5.1 Testy jednostkowe: `tests/test_voting_service.py` (56 przypadków)

Testują `voting_service` bez Flaska i bez bazy. Repozytoria są zastąpione atrapami w pamięci (`FakeVotingRepo`, `FakeMemberRepo`).

| Obszar | Testy |
| --- | --- |
| Oddanie głosu i licznik +1 | `test_member_casts_vote_and_it_is_saved`, `test_vote_increases_counter_by_one`, `test_counter_sums_votes_of_different_members` |
| Użytkownik spoza grupy / inna grupa / brak logowania | `test_user_outside_group_cannot_vote`, `test_cannot_vote_on_proposal_of_another_group`, `test_anonymous_user_cannot_vote` |
| Zamknięte głosowanie | `test_cannot_vote_after_voting_closed`, `test_voting_open_until_deadline`, `test_voting_is_open_while_any_proposal_accepts_votes` |
| Blokada ponownego głosu | `test_second_vote_on_same_proposal_is_blocked`, `test_duplicate_detected_by_database_constraint_is_reported` |
| Metody głosowania | `test_default_policy_allows_votes_on_different_proposals`, `test_one_per_category_policy_blocks_second_proposal_in_same_category`, `test_one_per_category_policy_allows_vote_in_other_category`, `test_unknown_policy_is_rejected` |
| Rozdział kategorii i liczenie głosów | `test_votes_are_split_by_category`, `test_votes_in_one_category_do_not_affect_other_category`, `test_view_marks_own_votes_and_closed_proposals`, `test_events_outside_voting_categories_are_not_proposals`, `test_missing_proposal_returns_not_found` |
| Współbieżność | `test_member_row_is_locked_before_vote_is_checked` |
| Wycofanie głosu | `test_withdrawing_vote_decreases_counter_by_one`, `test_member_can_vote_again_after_withdrawing`, `test_withdrawing_frees_category_under_one_per_category_policy`, `test_cannot_withdraw_vote_that_was_not_cast`, `test_cannot_withdraw_vote_after_voting_closed`, `test_user_outside_group_cannot_withdraw_votes` |
| Tworzenie kategorii | `test_member_creates_category_for_own_trip`, `test_new_category_appears_in_voting_view`, `test_category_name_is_required` (3 warianty), `test_category_name_length_is_limited`, `test_duplicate_category_is_rejected` (4 warianty), `test_user_outside_group_cannot_create_category` |
| Dodawanie propozycji | `test_member_adds_proposal_by_name_to_default_category`, `test_member_adds_proposal_from_link`, `test_long_link_name_is_shortened`, `test_proposal_category_matches_existing_categories` (4 warianty), `test_proposal_with_new_category_creates_it`, `test_proposal_needs_name_or_link` (3 warianty), `test_too_long_proposal_name_is_rejected`, `test_duplicate_proposal_is_rejected`, `test_user_outside_group_cannot_add_proposal` |
| Usuwanie propozycji | `test_organizer_deletes_proposal_with_its_votes`, `test_participant_cannot_delete_proposal`, `test_organizer_of_other_trip_cannot_delete_proposal`, `test_closed_proposal_cannot_be_deleted` |

Przykład: atrapa repozytorium podstawiona w miejsce prawdziwego oraz test licznika +1:

```python
# tests/test_voting_service.py
@pytest.fixture
def repo(monkeypatch):
    ...
    fake = FakeVotingRepo(events)
    monkeypatch.setattr(voting_service, "repo", fake)
    monkeypatch.setattr(voting_service, "member_repo", FakeMemberRepo(members))
    return fake


def test_vote_increases_counter_by_one(repo):
    before = repo.count_votes(HOTEL)

    result = vote(ANNA, HOTEL)

    assert result.votes == before + 1


def test_votes_in_one_category_do_not_affect_other_category(repo):
    vote(ANNA, HOTEL)
    vote(BARTEK, HOSTEL)

    view = voting_service.get_voting(ANNA, TRIP_A, now=NOW)

    assert all(p.votes == 0 for p in view.categories[ATTRACTION])
```

### 5.2 Testy komponentowe: `tests/test_voting.py` (47 przypadków)

Testują pełny przepływ: żądanie HTTP (klient testowy Flaska, logowanie przez `/login`), trasa, serwis, repozytorium i baza SQLite. Dane przekazane do `calendar.html` są odczytywane sygnałem `template_rendered`.

| Scenariusz z zadania | Testy |
| --- | --- |
| 1. Członek grupy wybiera propozycję i głosuje | `test_member_votes_and_sees_updated_count_in_trip_tab`, `test_vote_form_from_trip_tab_works_with_csrf` |
| 2. Głos zapisany w bazie | `test_vote_is_saved_in_database` |
| 3. Zwracana zaktualizowana liczba głosów | `test_trip_tab_shows_updated_counts`, `test_trip_tab_html_lists_proposals_with_counts_and_vote_buttons`, `test_trip_tab_marks_own_votes` |
| 4. Blokada ponownego głosu | `test_second_vote_on_same_proposal_is_blocked`, `test_one_per_category_policy_from_config` |
| 5. Użytkownik spoza grupy nie głosuje | `test_user_outside_group_cannot_vote`, `test_member_cannot_vote_on_proposal_of_another_group`, `test_not_logged_in_user_is_sent_to_login` |
| 6. Zamknięte głosowanie | `test_closed_voting_rejects_new_votes` |
| 7. Rozdział noclegów i atrakcji | `test_votes_are_split_between_accommodation_and_attractions`, `test_votes_of_other_group_do_not_affect_trip_tab` |
| Współbieżność | `test_concurrent_votes_of_different_members_are_all_counted`, `test_concurrent_duplicate_votes_of_one_member_count_once`, `test_concurrent_withdrawals_remove_vote_once` |
| Wycofanie głosu | `test_member_withdraws_vote_and_count_decreases`, `test_member_can_vote_again_after_withdrawing`, `test_withdrawing_without_vote_is_reported`, `test_user_cannot_withdraw_vote_of_another_member`, `test_cannot_withdraw_vote_after_voting_closed`, `test_trip_tab_html_shows_withdraw_button_for_own_vote` |
| Kategorie | `test_member_creates_category_shown_in_trip_tab`, `test_category_of_one_trip_is_not_visible_in_another`, `test_votes_in_new_category_are_counted_separately`, `test_duplicate_category_is_rejected`, `test_empty_category_name_is_rejected`, `test_user_outside_group_cannot_create_category`, `test_not_logged_in_user_cannot_create_category` |
| Dodawanie i usuwanie propozycji | `test_member_adds_proposal_and_can_vote_for_it`, `test_proposal_from_link_is_shown_as_link`, `test_proposal_with_new_category_creates_category`, `test_adding_proposal_without_name_is_rejected`, `test_duplicate_proposal_is_rejected`, `test_user_outside_group_cannot_add_proposal`, `test_organizer_deletes_proposal_with_votes`, `test_participant_cannot_delete_proposal`, `test_closed_proposal_cannot_be_deleted`, `test_delete_button_is_shown_only_to_organizer`, `test_add_proposal_form_requires_csrf_token` |
| CSRF i obsługa błędów | `test_vote_requires_csrf_token_when_protection_enabled`, `test_category_form_requires_csrf_token`, `test_every_trip_tab_page_has_csrf_token`, `test_missing_proposal_is_reported`, `test_get_on_vote_endpoint_is_not_allowed`, `test_old_voting_address_leads_to_trip_tab` |

Przykład: odczyt danych przekazanych do szablonu i test równoległych głosów jednej osoby:

```python
# tests/test_voting.py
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


def test_votes_are_split_between_accommodation_and_attractions(app):
    tomasz, pawel = client_of(app, "Tomasz"), client_of(app, "Pawel")
    vote(tomasz, HOTEL)
    vote(pawel, HOTEL)
    vote(tomasz, MUSEUM)

    voting = trip_tab(app, tomasz)

    assert counts(voting, ACCOMMODATION) == {HOTEL: 2, HOSTEL: 0}
    assert counts(voting, ATTRACTION) == {MUSEUM: 1, CLOSED: 0}


def test_concurrent_duplicate_votes_of_one_member_count_once(app):
    with ThreadPoolExecutor(max_workers=4) as pool:
        pages = list(pool.map(lambda _: vote(client_of(app, "Tomasz"), HOTEL).get_data(as_text=True), range(4)))

    assert sum("Głos został zapisany." in page for page in pages) == 1
    assert votes_in_db(app, HOTEL) == 1
```

### 5.3 Wyniki

| Uruchomienie | Wynik |
| --- | --- |
| `pytest -q` (cały projekt, SQLite) | **144 passed** (41 wcześniejszych + 56 jednostkowych + 47 komponentowych) |
| Testy komponentowe głosowania i dostępności na PostgreSQL 16 | **60 passed** (w tym współbieżność z prawdziwym `FOR UPDATE`) |
| Locust, 50 użytkowników, 30 s (`locustfile.py`) | **1623 żądania, 0 błędów** |

### 5.4 Testy wydajnościowe (Locust) i poprawka CSRF

W pierwszym raporcie `raport.html` 633 z 1239 żądań `/calendar [csrf]` kończyło się błędem „Nie znaleziono csrf_token na stronie kalendarza”. Przyczyny:
1. `locustfile.py` miał na stałe wpisane wyjazdy `[1, 2]`, a użytkownik testowy należy tylko do wyjazdu 1. Strona wyjazdu 2 nie zawierała żadnego formularza, a więc i tokenu.
2. Token CSRF był dostępny tylko wewnątrz formularzy, więc strona bez formularzy (wyjazd zatwierdzony, brak propozycji, brak członkostwa) nie miała go wcale.

Poprawki:
- `app/__init__.py` udostępnia w szablonach funkcję `csrf_token()` (`flask_wtf.csrf.generate_csrf`), a `base.html` umieszcza token w `<meta name="csrf-token">` na każdej stronie.
- `locustfile.py` odczytuje token z meta tagu, pobiera listę wyjazdów użytkownika ze strony głównej po zalogowaniu, a propozycje do głosowania ze strony wyjazdu. Jeśli logowanie się nie uda, zatrzymuje użytkownika testowego (`StopUser`).

```python
# app/__init__.py
app.jinja_env.globals["csrf_token"] = generate_csrf
```

```html
<!-- app/templates/base.html -->
<meta name="csrf-token" content="{{ csrf_token() }}" />
```

```python
# locustfile.py
CSRF_META_RE = re.compile(r'<meta name=["\']csrf-token["\'] content=["\']([^"\']+)["\']')
TRIP_LINK_RE = re.compile(r'/calendar\?wyjazd=(\d+)')

# on_start, po zalogowaniu:
self.trip_ids = sorted({int(t) for t in TRIP_LINK_RE.findall(login_resp.text)})
if not self.trip_ids:
    login_resp.failure("Użytkownik testowy nie należy do żadnego wyjazdu")
    raise StopUser()
```

Hasło konta testowego Locust czyta ze zmiennej `SEED_PASSWORD`, tej samej, którą podaje się przy `flask --app run init-db`. Inne konto można wskazać zmiennymi `LOCUST_EMAIL` i `LOCUST_PASSWORD`. Wcześniej hasło było wpisane w kodzie i po ponownym `init-db`, które losuje nowe hasło, wszystkie logowania kończyły się błędem.

```
$env:SEED_PASSWORD = "haslo-z-init-db"
locust -f locustfile.py --host http://127.0.0.1:5000 --users 50 --spawn-rate 5 --run-time 1m --headless --html raport.html
```

## 6. Pliki

| Plik | Zmiana |
| --- | --- |
| `app/models.py` | `Event` (+`trip_id`), `EventVote`, `EventCategory`, relacje |
| `app/repositories/voting_repository.py` | Nowy: zapytania głosowania, propozycji i kategorii |
| `app/services/voting_service.py` | Nowy: logika głosowania, wycofania, propozycji, kategorii, reguły głosowania |
| `app/routes/voting.py` | Endpointy głosowania, wycofania, dodawania i usuwania propozycji, tworzenia kategorii |
| `app/routes/main.py` | Zakładka wyjazdu przekazuje dane głosowania do `calendar.html` |
| `app/forms.py` | `VoteForm`, `ProposalForm`, `CategoryForm` |
| `app/__init__.py` | `VOTING_POLICY`, funkcja `csrf_token()` w szablonach |
| `app/commands.py` | `init-db` dodaje przykładowe propozycje |
| `app/templates/base.html` | `<meta name="csrf-token">` |
| `app/templates/calendar.html` | Sekcja „Głosowanie”, dodawanie i usuwanie propozycji, formularz nowej kategorii |
| `app/static/css/style.css` | Style formularzy propozycji i kategorii oraz przycisku „×” |
| `migrations/002_events_votes.sql`, `migrations/003_event_categories.sql` | Migracje |
| `tests/test_voting_service.py`, `tests/test_voting.py` | Testy jednostkowe i komponentowe |
| `locustfile.py` | Poprawka odczytu tokenu CSRF i doboru wyjazdów |
| `docs/diagrams/ERD.md` | Tabele `events`, `event_votes`, `event_categories` |

## 7. Ograniczenia

- Kategorię i propozycję może dodać każdy uczestnik wyjazdu, ale usuwać propozycje może tylko organizator. Model `Event` nie zapamiętuje autora propozycji, więc uczestnik nie może usunąć nawet własnej.
- Pustych kategorii nie da się usunąć z poziomu widoku.
