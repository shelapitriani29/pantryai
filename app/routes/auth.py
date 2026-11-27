from datetime import datetime, timezone
from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user
from flask_wtf import FlaskForm
from flask_wtf.file import FileField
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from wtforms import PasswordField, StringField, BooleanField
from wtforms.validators import DataRequired, Email, EqualTo, Length
from app.extensions import db, limiter
from app.models import User, UserPreference
from app.utils.validators import clean_text, save_validated_image

auth_bp = Blueprint("auth", __name__, url_prefix="/auth")


class RegisterForm(FlaskForm):
    name = StringField("Nama Lengkap", validators=[DataRequired(), Length(min=2, max=120)])
    email = StringField("Email", validators=[DataRequired(), Email(), Length(max=180)])
    password = PasswordField("Password", validators=[DataRequired(), Length(min=8, max=128)])
    confirm_password = PasswordField(
        "Konfirmasi Password",
        validators=[DataRequired(), EqualTo("password", message="Konfirmasi password tidak cocok.")],
    )


class LoginForm(FlaskForm):
    email = StringField("Email", validators=[DataRequired(), Email()])
    password = PasswordField("Password", validators=[DataRequired()])
    remember = BooleanField("Ingat saya")


class ForgotPasswordForm(FlaskForm):
    email = StringField("Email Terdaftar", validators=[DataRequired(), Email()])


class ResetPasswordForm(FlaskForm):
    password = PasswordField("Password Baru", validators=[DataRequired(), Length(min=8, max=128)])
    confirm_password = PasswordField(
        "Konfirmasi Password Baru",
        validators=[DataRequired(), EqualTo("password", message="Password tidak cocok.")],
    )


class EditProfileForm(FlaskForm):
    name = StringField("Nama Lengkap", validators=[DataRequired(), Length(min=2, max=120)])
    avatar = FileField("Foto Profil")


class ChangePasswordForm(FlaskForm):
    current_password = PasswordField("Password Saat Ini", validators=[DataRequired()])
    new_password = PasswordField("Password Baru", validators=[DataRequired(), Length(min=8, max=128)])
    confirm_password = PasswordField(
        "Konfirmasi Password Baru",
        validators=[DataRequired(), EqualTo("new_password", message="Konfirmasi password baru tidak cocok.")],
    )


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt="pantryai-password-reset")


@auth_bp.route("/register", methods=["GET", "POST"])
@limiter.limit("15 per minute")
def register():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))

    form = RegisterForm()
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        if User.query.filter_by(email=email).first():
            flash("Email sudah terdaftar. Silakan masuk atau gunakan email lain.", "warning")
            return render_template("auth/register.html", form=form)

        user = User(name=clean_text(form.name.data, 120), email=email, role="user")
        user.set_password(form.password.data)
        db.session.add(user)
        db.session.flush()
        db.session.add(UserPreference(user_id=user.id, is_halal=True, default_servings=2))
        db.session.commit()

        login_user(user)
        flash("Akun PantryAI berhasil dibuat! Selamat datang.", "success")
        return redirect(url_for("main.dashboard"))

    return render_template("auth/register.html", form=form)


@auth_bp.route("/login", methods=["GET", "POST"])
@limiter.limit("20 per minute")
def login():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))

    form = LoginForm()
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        user = User.query.filter_by(email=email).first()
        if not user or not user.check_password(form.password.data):
            flash("Email atau password salah.", "danger")
            return render_template("auth/login.html", form=form)

        if not user.is_active:
            flash("Akun Anda sedang dinonaktifkan oleh administrator.", "danger")
            return render_template("auth/login.html", form=form)

        login_user(user, remember=form.remember.data)
        flash(f"Selamat datang kembali, {user.name}!", "success")
        next_page = request.args.get("next")
        if next_page and next_page.startswith("/") and not next_page.startswith("//"):
            return redirect(next_page)
        return redirect(url_for("main.dashboard"))

    return render_template("auth/login.html", form=form)


@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    logout_user()
    flash("Anda telah keluar dari akun.", "info")
    return redirect(url_for("auth.login"))


@auth_bp.route("/forgot-password", methods=["GET", "POST"])
@limiter.limit("10 per minute")
def forgot_password():
    form = ForgotPasswordForm()
    reset_link = None
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        user = User.query.filter_by(email=email).first()
        if user:
            token = _serializer().dumps({"uid": user.id, "email": user.email})
            reset_link = url_for("auth.reset_password", token=token, _external=True)
        flash(
            "Jika email terdaftar, tautan reset password telah disiapkan (berlaku 30 menit).",
            "info",
        )
    return render_template("auth/forgot_password.html", form=form, reset_link=reset_link)


@auth_bp.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token: str):
    try:
        payload = _serializer().loads(token, max_age=1800)
        user = db.session.get(User, int(payload["uid"]))
    except (BadSignature, SignatureExpired, KeyError, TypeError, ValueError):
        flash("Token reset password tidak valid atau telah kedaluwarsa.", "danger")
        return redirect(url_for("auth.forgot_password"))

    if not user or user.email != payload.get("email"):
        flash("Pengguna tidak ditemukan.", "danger")
        return redirect(url_for("auth.forgot_password"))

    form = ResetPasswordForm()
    if form.validate_on_submit():
        user.set_password(form.password.data)
        user.reset_token_used_at = datetime.now(timezone.utc).replace(tzinfo=None)
        db.session.commit()
        flash("Password berhasil direset. Silakan masuk dengan password baru Anda.", "success")
        return redirect(url_for("auth.login"))

    return render_template("auth/reset_password.html", form=form)


@auth_bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    profile_form = EditProfileForm(obj=current_user)
    pw_form = ChangePasswordForm()

    if request.form.get("action") == "update_profile" and profile_form.validate_on_submit():
        current_user.name = clean_text(profile_form.name.data, 120)
        if profile_form.avatar.data and getattr(profile_form.avatar.data, "filename", ""):
            try:
                saved_path = save_validated_image(
                    profile_form.avatar.data,
                    current_app.config["UPLOAD_FOLDER"],
                    current_app.config["ALLOWED_IMAGE_EXTENSIONS"],
                )
                if saved_path:
                    current_user.avatar_path = saved_path
            except ValueError as exc:
                flash(str(exc), "danger")
                return render_template("auth/profile.html", profile_form=profile_form, pw_form=pw_form)

        db.session.commit()
        flash("Profil berhasil diperbarui.", "success")
        return redirect(url_for("auth.profile"))

    if request.form.get("action") == "change_password" and pw_form.validate_on_submit():
        if not current_user.check_password(pw_form.current_password.data):
            flash("Password saat ini tidak sesuai.", "danger")
        else:
            current_user.set_password(pw_form.new_password.data)
            db.session.commit()
            flash("Password berhasil diubah.", "success")
            return redirect(url_for("auth.profile"))

    return render_template("auth/profile.html", profile_form=profile_form, pw_form=pw_form)
