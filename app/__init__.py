import os
from flask import Flask
from flask_wtf.csrf import generate_csrf

from app.extensions import db

def create_app(test_config=None):
    app = Flask(__name__)
    app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "dev")
    app.config['SQLALCHEMY_DATABASE_URI'] = os.getenv(
        'DATABASE_URL',
        'postgresql+psycopg2://gibki_wonsz:januszpawlacz@localhost:5432/tripforge_db'
    )
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    app.config["VOTING_POLICY"] = os.getenv("VOTING_POLICY", "jeden_na_propozycje")
    if test_config:
        app.config.update(test_config)
    # tymczasowe /jako/<id> (bez hasła) tylko w testach albo po ustawieniu ALLOW_ACT_AS=1
    app.config.setdefault("ALLOW_ACT_AS", bool(app.config.get("TESTING")) or os.getenv("ALLOW_ACT_AS") == "1")

    db.init_app(app)
    app.jinja_env.globals["csrf_token"] = generate_csrf

    with app.app_context():
        from app import models

    from .routes import auth, calendar, costs, main, schedule, voting
    for module in (main, auth, calendar, voting, schedule, costs):
        app.register_blueprint(module.bp)

    from app.commands import init_db_command
    app.cli.add_command(init_db_command)

    return app
