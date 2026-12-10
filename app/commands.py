import os
import secrets
from datetime import date

import click
from flask.cli import with_appcontext

from app.extensions import db
from app.models import Event, User
from app.services.calendar_service import create_trip
from app.services.voting_service import ACCOMMODATION, ATTRACTION

DEMO_PROPOSALS = [
    ("Schronisko na Hali Ornak", ACCOMMODATION, "Kościelisko"),
    ("Pensjonat pod Giewontem", ACCOMMODATION, "Zakopane"),
    ("Morskie Oko", ATTRACTION, "Palenica Białczańska"),
    ("Termy Chochołowskie", ATTRACTION, "Chochołów"),
]

DEMO_USERS = [
    ("Tomasz", "tomasz@tripforge.local"),
    ("Arkadiusz", "arkadiusz@tripforge.local"),
    ("Paweł", "pawel@tripforge.local"),
]


def _seed_user(name, email, password):
    user = User(name=name, email=email)
    user.set_password(password)
    db.session.add(user)
    return user


@click.command("init-db")
@with_appcontext
def init_db_command():
    db.drop_all()
    db.create_all()
    password = os.getenv("SEED_PASSWORD") or secrets.token_urlsafe(12)
    if not os.getenv("SEED_PASSWORD"):
        click.echo(f"Hasło kont demo (SEED_PASSWORD pozwala podać własne): {password}")
    tomasz, arkadiusz, pawel = (_seed_user(name, email, password) for name, email in DEMO_USERS)
    db.session.commit()
    trip = create_trip("Majówka w Tatrach", date(2026, 10, 1), date(2027, 2, 28), tomasz, [arkadiusz, pawel])
    db.session.add_all(Event(trip_id=trip.id, name=name, category=category, location=location)
                       for name, category, location in DEMO_PROPOSALS)
    db.session.commit()
    click.echo("Gotowe. Do dupy ta baza ale dziala.")