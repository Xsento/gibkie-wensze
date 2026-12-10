import calendar
import random
import re

from locust import HttpUser, between, task

# locust -f locustfile.py --host http://127.0.0.1:5000 --users 50 --spawn-rate 5 --run-time 1m --headless --html raport.html

CSRF_INPUT_RE = re.compile(
    r'name=["\']csrf_token["\'][^>]*value=["\']([^"\']+)["\']|'
    r'value=["\']([^"\']+)["\'][^>]*name=["\']csrf_token["\']'
)


def extract_csrf_token(html: str) -> str | None:
    match = CSRF_INPUT_RE.search(html)
    if not match:
        return None
    return match.group(1) or match.group(2)


class TripForgeUser(HttpUser):
    wait_time = between(0.5, 2.0)

    test_email = "tomasz@tripforge.local"
    test_password = "gkxAOd_CvzbVcia0"
    trip_ids = [1, 2]
    proposal_ids = [1, 2, 3]

    def _get_calendar_csrf(self, trip_id: int) -> str | None:
        with self.client.get(
            "/calendar",
            params={"wyjazd": trip_id},
            allow_redirects=True,
            name="/calendar [csrf]",
            catch_response=True,
        ) as resp:
            if resp.status_code != 200:
                resp.failure(f"Błąd pobierania kalendarza: HTTP {resp.status_code}")
                return None
            token = extract_csrf_token(resp.text)
            if not token:
                resp.failure("Nie znaleziono csrf_token na stronie kalendarza")
                return None
            resp.success()
            return token

    def _post_form(self, path: str, data: dict, name: str) -> bool:
        with self.client.post(
            path,
            data=data,
            allow_redirects=True,
            name=name,
            catch_response=True,
        ) as resp:
            if resp.status_code >= 400:
                resp.failure(f"HTTP {resp.status_code} dla {name}")
                return False
            if "/login" in resp.url:
                resp.failure(f"Przekierowano do /login (brak sesji) dla {name}")
                return False
            if "csrf" in resp.text.lower() and "invalid" in resp.text.lower():
                resp.failure(f"Nieprawidłowy token CSRF dla {name}")
                return False
            resp.success()
            return True

    def on_start(self):
        with self.client.get(
            "/login", allow_redirects=True, name="/login [GET]", catch_response=True
        ) as login_page:
            if login_page.status_code != 200:
                login_page.failure(f"Błąd GET /login: HTTP {login_page.status_code}")
                return
            csrf_token = extract_csrf_token(login_page.text)
            if not csrf_token:
                login_page.failure("Brak csrf_token na stronie /login")
                return

        payload = {
            "email": self.test_email,
            "password": self.test_password,
            "csrf_token": csrf_token,
        }

        with self.client.post(
            "/login",
            data=payload,
            allow_redirects=True,
            name="/login [POST]",
            catch_response=True,
        ) as login_resp:
            if login_resp.status_code >= 400 or "/login" in login_resp.url:
                login_resp.failure("Nieudane logowanie użytkownika testowego")

    @task(4)
    def view_calendar(self):
        """Odczyt widoku kalendarza i głosowania dla różnych wyjazdów i miesięcy."""
        trip_id = random.choice(self.trip_ids)
        year = random.choice([2026, 2027])
        month = random.randint(1, 12)
        with self.client.get(
            "/calendar",
            params={"wyjazd": trip_id, "rok": year, "miesiac": month},
            allow_redirects=True,
            name="/calendar",
            catch_response=True,
        ) as resp:
            if resp.status_code >= 400 or "/login" in resp.url:
                resp.failure(f"Błąd odczytu /calendar: HTTP {resp.status_code}")

    @task(2)
    def toggle_day(self):
        """Małe zadanie: przełączenie pojedynczego dnia (DayForm)."""
        trip_id = random.choice(self.trip_ids)
        csrf_token = self._get_calendar_csrf(trip_id)
        if not csrf_token:
            return

        data = {
            "day": f"2026-07-{random.randint(1, 28):02d}",
            "trip_id": trip_id,
            "csrf_token": csrf_token,
        }
        self._post_form("/toggle", data=data, name="/toggle")

    @task(2)
    def approve_range_variable_size(self):
        """Zmienny rozmiar zadania: zatwierdzenie krótkiego lub długiego zakresu dat (RangeForm)."""
        trip_id = random.choice(self.trip_ids)
        csrf_token = self._get_calendar_csrf(trip_id)
        if not csrf_token:
            return

        year, month = 2026, 8
        _, max_day = calendar.monthrange(year, month)
        span_days = random.choice([3, 10, 21])
        max_start = max(1, max_day - span_days)
        start_day = random.randint(1, max_start)
        end_day = min(max_day, start_day + span_days)

        data = {
            "start_date": f"{year}-{month:02d}-{start_day:02d}",
            "end_date": f"{year}-{month:02d}-{end_day:02d}",
            "trip_id": trip_id,
            "csrf_token": csrf_token,
        }
        self._post_form(
            "/zatwierdz",
            data=data,
            name=f"/zatwierdz (span={span_days}d)",
        )

    @task(1)
    def vote_and_withdraw(self):
        """Oddanie głosu i wycofanie go (VoteForm przyjmuje wyłącznie trip_id)."""
        trip_id = random.choice(self.trip_ids)
        proposal_id = random.choice(self.proposal_ids)
        csrf_token = self._get_calendar_csrf(trip_id)
        if not csrf_token:
            return

        data = {"trip_id": trip_id, "csrf_token": csrf_token}
        ok = self._post_form(
            f"/glosowanie/{proposal_id}",
            data=data,
            name="/glosowanie/[proposal_id]",
        )
        if ok:
            self._post_form(
                f"/glosowanie/{proposal_id}/wycofaj",
                data=data,
                name="/glosowanie/[proposal_id]/wycofaj",
            )
