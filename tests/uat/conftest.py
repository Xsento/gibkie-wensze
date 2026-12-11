"""Infrastruktura testów akceptacyjnych (UAT) sterowanych przez UI.

Tryby pracy:

* domyślny (samodzielny): test sam stawia aplikację na wolnym porcie, na tymczasowej bazie SQLite,
  zasiewa ją prawdziwą komendą ``flask init-db`` (konta demo + wyjazd "Majówka w Tatrach")
  i sterownik przeglądarki klika po prawdziwym interfejsie. Nie potrzeba Dockera ani PostgreSQL.
* zewnętrzny: ``UAT_BASE_URL=http://localhost:5000 UAT_PASSWORD=<hasło z init-db>`` kieruje testy
  na już działającą aplikację. Scenariusz ZMIENIA dane (zatwierdza termin, oddaje głosy), więc
  wymaga świeżej bazy po ``init-db``.

Zmienne środowiskowe:

    UAT_BASE_URL            adres działającej aplikacji (tryb zewnętrzny)
    UAT_PASSWORD            hasło kont demo (tryb zewnętrzny; w samodzielnym domyślnie stałe testowe)
    UAT_ORGANIZER_EMAIL     domyślnie tomasz@tripforge.local
    UAT_PARTICIPANT1_EMAIL  domyślnie arkadiusz@tripforge.local
    UAT_PARTICIPANT2_EMAIL  domyślnie pawel@tripforge.local
    UAT_HEADED=1            pokaż okno przeglądarki
    UAT_SLOWMO=<ms>         spowolnienie każdej akcji (przydatne razem z UAT_HEADED)
    UAT_BROWSER             chromium (domyślnie), firefox albo webkit
"""
import os
import threading
from dataclasses import dataclass
from pathlib import Path

import pytest

ARTIFACTS_DIR = Path(__file__).parent / "artifacts"
SELF_HOSTED_PASSWORD = "uat-haslo-123"
DEFAULT_TIMEOUT_MS = 10_000


@dataclass(frozen=True)
class UatEnv:
    base_url: str
    password: str
    organizer_email: str
    participant1_email: str
    participant2_email: str


class Actor:
    """Jeden użytkownik w osobnym kontekście przeglądarki (własne ciasteczka i sesja)."""

    def __init__(self, browser, env, name, email):
        self.name = name
        self.email = email
        self.password = env.password
        self.context = browser.new_context(base_url=env.base_url, locale="pl-PL")
        self.context.set_default_timeout(DEFAULT_TIMEOUT_MS)
        self.page = self.context.new_page()

    def close(self):
        self.context.close()


@pytest.fixture(scope="session")
def uat_env(tmp_path_factory):
    external = os.getenv("UAT_BASE_URL")
    emails = dict(
        organizer_email=os.getenv("UAT_ORGANIZER_EMAIL", "tomasz@tripforge.local"),
        participant1_email=os.getenv("UAT_PARTICIPANT1_EMAIL", "arkadiusz@tripforge.local"),
        participant2_email=os.getenv("UAT_PARTICIPANT2_EMAIL", "pawel@tripforge.local"),
    )
    if external:
        password = os.getenv("UAT_PASSWORD")
        if not password:
            pytest.fail("Tryb zewnętrzny wymaga UAT_PASSWORD (hasło wypisane przez init-db).")
        yield UatEnv(base_url=external.rstrip("/"), password=password, **emails)
        return

    from werkzeug.serving import make_server

    from app import create_app
    from app.commands import init_db_command

    password = os.getenv("UAT_PASSWORD", SELF_HOSTED_PASSWORD)
    db_path = tmp_path_factory.mktemp("uat-db") / "uat.db"
    app = create_app({
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{db_path}",
        "SECRET_KEY": "uat-secret",
        "ALLOW_ACT_AS": False,  # tożsamość wyłącznie z logowania (US-5), bez skrótu /jako/<id>
    })
    # prawdziwe seedowanie: te same konta, wyjazd i propozycje co w środowisku demo
    result = app.test_cli_runner().invoke(init_db_command, env={"SEED_PASSWORD": password})
    assert result.exit_code == 0, result.output

    server = make_server("127.0.0.1", 0, app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield UatEnv(base_url=f"http://127.0.0.1:{server.server_port}", password=password, **emails)
    finally:
        server.shutdown()
        thread.join(timeout=5)


@pytest.fixture(scope="session")
def browser():
    from playwright.sync_api import sync_playwright

    kind = os.getenv("UAT_BROWSER", "chromium")
    with sync_playwright() as pw:
        try:
            instance = getattr(pw, kind).launch(
                headless=os.getenv("UAT_HEADED") != "1",
                slow_mo=int(os.getenv("UAT_SLOWMO", "0")),
            )
        except Exception as exc:  # brak pobranej przeglądarki to najczęstszy problem
            pytest.fail(f"Nie można uruchomić przeglądarki '{kind}': {exc}\n"
                        f"Zainstaluj ją poleceniem: python -m playwright install {kind}")
        yield instance
        instance.close()


def _actor_fixture(email_attr, name):
    @pytest.fixture(scope="module")
    def fixture(browser, uat_env):
        actor = Actor(browser, uat_env, name, getattr(uat_env, email_attr))
        yield actor
        actor.close()
    return fixture


tomasz = _actor_fixture("organizer_email", "Tomasz")
arkadiusz = _actor_fixture("participant1_email", "Arkadiusz")
pawel = _actor_fixture("participant2_email", "Paweł")


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item, call):
    """Po błędzie zapisuje zrzuty ekranu wszystkich użytkowników użytych w teście
    i zapamiętuje błąd, żeby kolejne kroki scenariusza zostały pominięte."""
    report = yield
    if report.when == "call" and report.failed:
        item.module._scenario_failed_at = item.name
        ARTIFACTS_DIR.mkdir(exist_ok=True)
        for value in item.funcargs.values():
            if isinstance(value, Actor):
                try:
                    value.page.screenshot(path=str(ARTIFACTS_DIR / f"{item.name}-{value.name}.png"),
                                          full_page=True)
                except Exception:
                    pass
    return report


@pytest.fixture(autouse=True)
def _skip_after_failed_step(request):
    """Scenariusz jest sekwencją zależnych kroków: po pierwszym błędzie reszta nie ma sensu."""
    failed_at = getattr(request.module, "_scenario_failed_at", None)
    if failed_at:
        pytest.skip(f"wcześniejszy krok scenariusza nie przeszedł: {failed_at}")
