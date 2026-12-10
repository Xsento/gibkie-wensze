from flask import Blueprint, current_app, flash, g, redirect, request, url_for

from app.forms import CategoryForm, ProposalForm, VoteForm
from app.routes.calendar import current_member_id, flash_errors
from app.services import voting_service
from app.services.voting_service import VotingError

bp = Blueprint("voting", __name__, url_prefix="/glosowanie")


def back_to(trip_id):
    return redirect(url_for("main.calendar", wyjazd=trip_id))


@bp.route("/")
def show():
    return back_to(request.args.get("wyjazd", type=int))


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


@bp.route("/kategorie", methods=["POST"])
def add_category():
    if not g.user and not current_app.config["ALLOW_ACT_AS"]:
        return redirect(url_for("auth.login"))
    form = CategoryForm()
    if form.validate_on_submit():
        try:
            category = voting_service.create_category(current_member_id(), form.trip_id.data, form.name.data)
            flash(f"Dodano kategorię „{category.name}”.", "success")
        except VotingError as e:
            flash(str(e), "danger")
    flash_errors(form)
    return back_to(form.trip_id.data)


@bp.route("/propozycje", methods=["POST"])
def add_proposal():
    if not g.user and not current_app.config["ALLOW_ACT_AS"]:
        return redirect(url_for("auth.login"))
    form = ProposalForm()
    if form.validate_on_submit():
        try:
            event = voting_service.add_proposal(current_member_id(), form.trip_id.data, form.name.data,
                                                form.category.data)
            flash(f"Dodano propozycję „{event.name}”.", "success")
        except VotingError as e:
            flash(str(e), "danger")
    flash_errors(form)
    return back_to(form.trip_id.data)


@bp.route("/<int:proposal_id>/usun", methods=["POST"])
def delete_proposal(proposal_id):
    if not g.user and not current_app.config["ALLOW_ACT_AS"]:
        return redirect(url_for("auth.login"))
    form = VoteForm()
    if form.validate_on_submit():
        try:
            name, trip_id = voting_service.delete_proposal(current_member_id(), proposal_id)
            flash(f"Usunięto propozycję „{name}”.", "success")
            return back_to(trip_id)
        except VotingError as e:
            flash(str(e), "danger")
    flash_errors(form)
    return back_to(form.trip_id.data)
