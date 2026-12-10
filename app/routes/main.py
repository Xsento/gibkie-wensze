from flask import Blueprint, current_app, flash, g, redirect, render_template, request, url_for

from app.forms import CategoryForm, DayForm, ProposalForm, RangeForm, VoteForm
from app.routes.calendar import current_member_id
from app.services import calendar_service, voting_service
from app.services.calendar_service import CalendarError
from app.services.voting_service import VotingError

bp = Blueprint("main", __name__)


@bp.route("/")
def index():
    if not g.user:
        return redirect(url_for("auth.login"))
    return render_template("index.html", memberships=g.user.memberships)


@bp.route("/calendar")
def calendar():
    if not g.user and not current_app.config["ALLOW_ACT_AS"]:
        return redirect(url_for("auth.login"))
    member_id = current_member_id()
    if g.user and member_id is None:
        return render_template("calendar.html", view=None, form=DayForm(), range_form=RangeForm())
    try:
        view = calendar_service.get_calendar(member_id,
                                             request.args.get("rok", type=int),
                                             request.args.get("miesiac", type=int),
                                             request.args.get("wyjazd", type=int))
    except CalendarError as e:
        flash(str(e), "danger")
        view = None
    voting = None
    if view:
        try:
            voting = voting_service.get_voting(member_id, view.trip_id, current_app.config["VOTING_POLICY"])
        except VotingError as e:
            flash(str(e), "danger")
    user = g.user or ({"name": view.user_name} if view else None)
    return render_template("calendar.html", view=view, form=DayForm(), range_form=RangeForm(),
                           vote_form=VoteForm(), category_form=CategoryForm(), proposal_form=ProposalForm(),
                           voting=voting, user=user)
