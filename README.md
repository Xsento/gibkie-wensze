# ✈️ TripForge

> Wspólne planowanie wyjazdu w grupie, w jednym miejscu: **kiedy**, **dokąd**, **co robimy** i **ile to kosztuje**.

Dziś grupa planuje wyjazd w kilku narzędziach naraz: ustalenia giną na WhatsAppie, dostępność zbiera się w Doodle, a koszty liczy się w arkuszu. TripForge łączy to w jednej prostej aplikacji webowej.

Projekt powstał na zajęcia z **Inżynierii Oprogramowania**. Zespół liczy 3 osoby.

---

## ✨ Funkcje

|     | Funkcja                                                | Historia |
| --- | ------------------------------------------------------ | -------- |
| 🔐  | Logowanie e-mailem i hasłem                            | US-5     |
| 📅  | Kalendarz dostępności z liczbą chętnych na każdy dzień | US-1     |
| 🗳️  | Głosowanie na noclegi i atrakcje                       | US-2     |
| 🗓️  | Harmonogram wydarzeń (dodaje organizator)              | US-3     |
| 💰  | Szacunkowy koszt wyjazdu, łącznie i na osobę           | US-4     |

## 🗂️ Artefakty projektu

| Artefakt                  | Gdzie                                                                  | Opis                                                          |
| ------------------------- | ---------------------------------------------------------------------- | ------------------------------------------------------------- |
| Historie użytkownika      | [`use_case.md`](use_case.md)                                           | 5 historii w standardzie INVEST z kryteriami Given-When-Then  |
| Diagram przypadków użycia | [`docs/diagrams/use-case.puml`](docs/diagrams/use-case.puml)           | Aktorzy, przypadki użycia, relacje «include» i «extend»       |
| Diagram wymagań           | [`docs/diagrams/requirements.puml`](docs/diagrams/requirements.puml)   | 5 FR i 6 NFR z kategoriami SQuaRE i metrykami                 |
| Diagram klas              | [`docs/diagrams/classes.puml`](docs/diagrams/classes.puml)             | Model dziedziny ze specyfikacji: 6 encji, relacje i krotności |
| Diagram komunikacji       | [`docs/diagrams/communication.puml`](docs/diagrams/communication.puml) | US-1 zaznaczanie dostępności według założeń                   |
| Diagram sekwencji         | [`docs/diagrams/sequence.puml`](docs/diagrams/sequence.puml)           | US-1 zaznaczanie dostępności według założeń                   |
| Specyfikacja SDD          | [`.specify/spec.md`](.specify/spec.md)                                 | Jedno źródło prawdy o wymaganiach                             |
| Głosowanie (US-2)         | [`docs/glosowanie.md`](docs/glosowanie.md)                             | Backend, widok, zabezpieczenia i testy głosowania             |

Wszystkie artefakty używają tych samych identyfikatorów (US-1…US-5, FR-1…FR-5, NFR-1…NFR-6), więc od historii można przejść do wymagania i diagramu.

## 🛠️ Technologie

![Python](https://img.shields.io/badge/Python-3.15-3776AB?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-3-000000?logo=flask)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white)
![Bootstrap](https://img.shields.io/badge/Bootstrap-5-7952B3?logo=bootstrap&logoColor=white)

## 🚀 Uruchomienie

Aplikacja i baza PostgreSQL działają w Dockerze. Przy włączonym Docker Desktop wpisz:

```powershell
powershell -ExecutionPolicy Bypass -File .\start.ps1          # uruchamia aplikację na http://localhost:5000
powershell -ExecutionPolicy Bypass -File .\start.ps1 -InitDb  # to samo + nowa baza z kontami demo (kasuje dane)
powershell -ExecutionPolicy Bypass -File .\start.ps1 -Stop    # zatrzymuje kontenery
```

Konta demo: `tomasz@tripforge.local`, `arkadiusz@tripforge.local`, `pawel@tripforge.local`. Hasło podajesz przy `-InitDb`, a gdy je pominiesz, zostanie wylosowane i wypisane w konsoli.

Migracje dla istniejącej bazy leżą w [`migrations/`](migrations). Brakujące tabele zakłada też `run.py` przy starcie aplikacji.

## 🧪 Testy

Projekt ma cztery rodzaje testów:

| Rodzaj | Pliki | Co sprawdza |
| --- | --- | --- |
| Jednostkowe | [`tests/test_voting_service.py`](tests/test_voting_service.py) | Logika głosowania, propozycji i kategorii bez Flaska i bez bazy (repozytoria zastąpione atrapami) |
| Komponentowe | [`tests/test_voting.py`](tests/test_voting.py), [`tests/test_availability.py`](tests/test_availability.py), [`tests/test_calendar.py`](tests/test_calendar.py), [`tests/test_auth.py`](tests/test_auth.py) | Pełny przepływ: żądanie HTTP → trasa → serwis → baza, także CSRF i równoczesne żądania |
| Akceptacyjne (UAT) | [`tests/uat/`](tests/uat) | Pełny scenariusz biznesowy klikany w prawdziwej przeglądarce (Playwright): US-5, US-1, US-2 |
| Wydajnościowe | [`locustfile.py`](locustfile.py) | Obciążenie działającej aplikacji (logowanie, kalendarz, zatwierdzanie terminu, głosowanie) |

### Testy jednostkowe i komponentowe (pytest)

Każdy test tworzy własną tymczasową bazę SQLite, więc nie potrzebuje PostgreSQL i nie zmienia Twoich danych.

W kontenerze, przy uruchomionej aplikacji:

```powershell
docker compose exec web python -m pytest -q
```

Lokalnie, w środowisku wirtualnym:

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m pytest -q
```

Przydatne warianty:

```powershell
python -m pytest -q tests/test_voting_service.py            # tylko testy jednostkowe głosowania
python -m pytest -q tests/test_voting.py                    # tylko testy komponentowe głosowania
python -m pytest -v -k "proposal"                           # testy, których nazwa zawiera "proposal"
```

Oczekiwany wynik: `146 passed`.

### Testy akceptacyjne UAT (Playwright)

Jedna historia z życia grupy „Majówka w Tatrach”, przeklikana przez UI trzema osobnymi sesjami przeglądarki (Tomasz – organizator, Arkadiusz i Paweł – uczestnicy):

1. **US-5** – dostęp bez logowania przekierowuje na `/login`, złe hasło daje komunikat, wszyscy trzej się logują i widzą swój wyjazd z właściwą rolą.
2. **US-1** – każdy zaznacza dostępne dni, liczniki rosną (`1/3`, `2/3`, `3/3`), ponowne kliknięcie cofa dostępność, dni spoza okna wyjazdu są zablokowane, organizator zatwierdza wspólny termin (10–12 października), po czym kalendarz się blokuje.
3. **US-2** – głosowanie na noclegi i atrakcje (głos, licznik +1, wycofanie), dodawanie propozycji z linku i z nazwy, nowa kategoria, usuwanie propozycji tylko przez organizatora.
4. **US-3 i US-4** – kroki są w pliku jako pominięte (`skip`), do odblokowania po implementacji historii.

Po pierwszym błędzie kolejne kroki są pomijane (stan jednego jest warunkiem następnego), a zrzuty ekranu trafiają do `tests/uat/artifacts/`.

```powershell
pip install -r requirements.txt -r requirements-uat.txt
python -m playwright install chromium
python -m pytest tests/uat -v
```

Domyślnie test sam stawia aplikację na tymczasowej bazie SQLite i zasiewa ją prawdziwym `flask init-db`, więc nie potrzebuje Dockera ani hasła z terminala. Przydatne zmienne:

```powershell
$env:UAT_HEADED = "1"; $env:UAT_SLOWMO = "300"     # patrz, jak przeglądarka klika
# tryb zewnętrzny: testy na działającej aplikacji (TYLKO na świeżej bazie po init-db, scenariusz zmienia dane)
$env:UAT_BASE_URL = "http://localhost:5000"; $env:UAT_PASSWORD = "haslo-z-init-db"
```

Zwykłe `python -m pytest -q` nie wymaga Playwrighta: bez niego moduł UAT jest pomijany. Żeby go wykluczyć całkiem, dodaj `--ignore=tests/uat`.

### Testy wydajnościowe (Locust)

Locust loguje się na konto demo, więc potrzebuje jego hasła w zmiennej `SEED_PASSWORD`. Inne konto można wskazać zmiennymi `LOCUST_EMAIL` i `LOCUST_PASSWORD`. Aplikacja musi działać.

```powershell
$env:SEED_PASSWORD = "haslo-konta-demo"; locust -f locustfile.py --host http://127.0.0.1:5000 --users 50 --spawn-rate 5 --run-time 1m --headless --html raport.html
```

Raport trafia do `raport.html`. Bez `--headless` Locust uruchamia panel na http://localhost:8089.

## 📐 Diagramy

Wszystkie diagramy leżą w [`docs/diagrams/`](docs/diagrams) i są zapisane w PlantUML.

| Diagram           | Plik                                                     | Co pokazuje                                                                     |
| ----------------- | -------------------------------------------------------- | ------------------------------------------------------------------------------- |
| Przypadki użycia  | [`use-case.puml`](docs/diagrams/use-case.puml)           | Aktorzy (Użytkownik, Uczestnik, Organizator) i 5 historii                       |
| Wymagania (SysML) | [`requirements.puml`](docs/diagrams/requirements.puml)   | FR-1…FR-5 i NFR z metrykami                                                     |
| Klasy (UML)       | [`classes.puml`](docs/diagrams/classes.puml)             | `User`, `Availability`, `Proposal`, `Vote` (klasa asocjacyjna), `Event`, `Cost` |
| Komunikacja (UML) | [`communication.puml`](docs/diagrams/communication.puml) | US-1: zalogowany uczestnik zaznacza albo odznacza dzień                         |
| Sekwencja (UML)   | [`sequence.puml`](docs/diagrams/sequence.puml)           | Ten sam scenariusz US-1 w kolejności czasowej                                   |

**Renderowanie:** w VS Code rozszerzeniem **PlantUML** (Alt+D). W ustawieniach rozszerzenia trzeba wybrać `Plantuml: Render` = `Local`, co wymaga zainstalowanej Javy. Diagramy klas, komponentów i komunikacji potrzebują też **Graphviza**. Bez niego dopisz pod `@startuml` linię `!pragma layout smetana`.

## 👥 Zespół

| Osoba               |
| ------------------- |
| _Tomasz Wiczyński_  |
| _Arkadiusz Woźniak_ |
| _Paweł Wołkowicz_   |

![alt text](image.png)
