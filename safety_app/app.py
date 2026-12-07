import hmac
import os
import secrets
from datetime import date

import psycopg
from flask import (
    Flask, abort, g, jsonify, redirect, render_template, request, session, url_for,
)
from werkzeug.security import check_password_hash

from . import briefings, monitoring, references, reports
from .commands import register_commands
from .repository import InputError, close_db, row


def create_app(config=None):
    app = Flask(__name__)
    app.config.from_mapping(
        DATABASE_URL=os.environ.get("DATABASE_URL", ""),
        SECRET_KEY=os.environ.get("SECRET_KEY", ""),
        SESSION_COOKIE_SECURE=os.environ.get("SESSION_COOKIE_SECURE") == "1",
        SESSION_COOKIE_SAMESITE="Lax",
        MAX_CONTENT_LENGTH=64 * 1024,
    )
    if config:
        app.config.update(config)
    if not app.config["DATABASE_URL"] or not app.config["SECRET_KEY"]:
        raise RuntimeError("Задайте переменные DATABASE_URL и SECRET_KEY перед запуском.")

    app.teardown_appcontext(close_db)
    app.register_blueprint(references.blueprint)
    app.register_blueprint(briefings.blueprint)
    app.register_blueprint(monitoring.blueprint)
    app.register_blueprint(reports.blueprint)
    register_commands(app)

    @app.before_request
    def verify_request():
        g.user = None
        if request.endpoint == "static":
            return None
        if request.method in {"POST", "PUT", "DELETE"}:
            expected_token = session.get("csrf_token")
            supplied_token = request.headers.get("X-CSRF-Token", "") or request.form.get(
                "csrf_token", ""
            )
            if (
                not expected_token or not supplied_token.isascii()
                or not hmac.compare_digest(expected_token, supplied_token)
            ):
                abort(400, "Обновите страницу и повторите действие.")
        if "user_id" in session:
            g.user = row(
                """
                SELECT u.id_user, u.full_name, u.id_employee,
                       r.role_name, r.description AS role_label, e.id_department
                FROM users u
                JOIN roles r USING (id_role)
                LEFT JOIN employees e USING (id_employee)
                WHERE u.id_user = %s
                """,
                (session["user_id"],),
            )
        if g.user is None and request.endpoint not in {"login", None}:
            if request.path.startswith("/api/"):
                abort(401, "Войдите в систему.")
            return redirect(url_for("login"))
        return None

    @app.context_processor
    def template_data():
        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_urlsafe(24)
        return {"csrf_token": session["csrf_token"], "today": date.today().isoformat()}

    @app.template_filter("date_ru")
    def date_ru(value):
        return value.strftime("%d.%m.%Y") if value else "—"

    @app.after_request
    def response_headers(response):
        if request.endpoint != "static":
            response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
        )
        return response

    @app.get("/")
    def home():
        return redirect(url_for("briefings.journal"))

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if g.user is not None:
            return redirect(url_for("briefings.journal"))
        error = None
        if request.method == "POST":
            username = request.form.get("username", "").strip().lower()
            password = request.form.get("password", "")
            user = None
            if 0 < len(username) <= 100 and "\x00" not in username:
                user = row("SELECT id_user, password_hash FROM users WHERE username = %s", (username,))
            if user and len(password) <= 256 and check_password_hash(user["password_hash"], password):
                session.clear()
                session["user_id"] = user["id_user"]
                return redirect(url_for("briefings.journal"))
            error = "Проверьте логин и пароль."
        return render_template("login.html", error=error), (401 if error else 200)

    @app.post("/logout")
    def logout():
        session.clear()
        return redirect(url_for("login"))

    def show_error(status, message):
        if request.path.startswith("/api/"):
            return jsonify(error=message), status
        return render_template("error.html", title=f"Ошибка {status}", message=message), status

    @app.errorhandler(InputError)
    def bad_input(error):
        return show_error(400, str(error))

    @app.errorhandler(psycopg.OperationalError)
    def database_unavailable(error):
        app.logger.error("Не удалось подключиться к PostgreSQL.", exc_info=error)
        return show_error(503, "База данных временно недоступна.")

    messages = {
        400: "Проверьте параметры запроса.",
        401: "Войдите в систему.",
        403: "У вашей роли недостаточно прав для этого действия.",
        404: "Страница или запись не найдена.",
        405: "Этот способ обращения не поддерживается.",
        413: "Размер запроса превышает допустимый.",
        415: "Для этого действия требуется запрос JSON.",
    }
    for status in messages:
        app.register_error_handler(
            status,
            lambda error: show_error(
                error.code,
                error.description if error.code == 400 else messages[error.code],
            ),
        )
    return app
