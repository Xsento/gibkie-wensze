from flask_wtf import FlaskForm
from wtforms import DateField, EmailField, HiddenField, IntegerField, PasswordField, StringField
from wtforms.validators import EqualTo, InputRequired, Length, Optional


class DayForm(FlaskForm):
    day = DateField("Dzień", validators=[InputRequired("Podaj dzień.")])
    trip_id = IntegerField(validators=[Optional()])


class RangeForm(FlaskForm):
    start_date = DateField("Od", validators=[InputRequired("Podaj datę początkową.")])
    end_date = DateField("Do", validators=[InputRequired("Podaj datę końcową.")])
    trip_id = IntegerField(validators=[Optional()])


class LoginForm(FlaskForm):
    email = EmailField("E-mail", validators=[InputRequired("Podaj e-mail.")])
    password = PasswordField("Hasło", validators=[InputRequired("Podaj hasło.")])


class RegisterForm(FlaskForm):
    name = StringField("Imię", validators=[InputRequired("Podaj imię."), Length(max=80)])
    email = EmailField("E-mail", validators=[InputRequired("Podaj e-mail."), Length(max=120)])
    password = PasswordField("Hasło", validators=[InputRequired("Podaj hasło."),
                                                  Length(min=8, message="Hasło musi mieć co najmniej 8 znaków.")])
    confirm = PasswordField("Powtórz hasło", validators=[EqualTo("password", "Hasła nie są takie same.")])


class VoteForm(FlaskForm):
    trip_id = IntegerField(validators=[Optional()])


class ProposalForm(FlaskForm):
    name = StringField("Propozycja", validators=[InputRequired("Podaj nazwę propozycji albo wklej link."),
                                                 Length(max=500)])
    category = HiddenField(validators=[InputRequired("Wybierz kategorię."), Length(max=32)])
    trip_id = IntegerField(validators=[Optional()])


class CategoryForm(FlaskForm):
    name = StringField("Nazwa kategorii", validators=[InputRequired("Podaj nazwę kategorii."), Length(max=32)])
    trip_id = IntegerField(validators=[Optional()])
