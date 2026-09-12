"""Application factory."""

from __future__ import annotations

import os
import secrets
from datetime import timedelta

from dotenv import load_dotenv
from flask import Flask, render_template

from subscription_app import security
from subscription_app.db import DatabaseUnavailable

__version__ = "2.0.0"


def create_app(config_overrides: dict | None = None) -> Flask:
    """Build the Flask application.

    Args:
        config_overrides: values applied last, used by the test suite to point
            at a throwaway database without touching the real ``.env``.
    """
    load_dotenv()

    app = Flask(__name__)
    _configure(app, config_overrides or {})
    _register_security(app)
    _register_error_handlers(app)

    from subscription_app.routes import main

    app.register_blueprint(main)
    return app


def _configure(app: Flask, overrides: dict) -> None:
    secret_key = os.getenv("SECRET_KEY", "")
    if not secret_key:
        # A random key per process keeps development working, at the cost of
        # invalidating sessions on restart. Production must set a real one, and
        # the check below refuses to start without it.
        secret_key = secrets.token_hex(32)

    app.config.update(
        SECRET_KEY=secret_key,
        MYSQL_HOST=os.getenv("MYSQL_HOST", "localhost"),
        MYSQL_PORT=os.getenv("MYSQL_PORT", "3306"),
        MYSQL_USER=os.getenv("MYSQL_USER", "root"),
        MYSQL_PASSWORD=os.getenv("MYSQL_PASSWORD", ""),
        MYSQL_DB=os.getenv("MYSQL_DB", "subscription_management"),
        # Session cookie hardening.
        #   HTTPONLY  - JavaScript cannot read the cookie, so an XSS bug
        #               cannot walk off with the session.
        #   SAMESITE  - the browser will not attach it to cross-site POSTs,
        #               which backs up the CSRF token.
        #   SECURE    - HTTPS only; off in development, where there is none.
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=_is_production(),
        PERMANENT_SESSION_LIFETIME=timedelta(days=7),
        # Rejects an oversized request body before it is read into memory.
        MAX_CONTENT_LENGTH=1 * 1024 * 1024,
    )
    app.config.update(overrides)

    if _is_production() and not os.getenv("SECRET_KEY"):
        raise RuntimeError(
            "SECRET_KEY must be set when FLASK_ENV=production. "
            "Generate one with:  python manage.py new-secret"
        )


def _is_production() -> bool:
    return os.getenv("FLASK_ENV", "development").lower() == "production"


def _register_security(app: Flask) -> None:
    app.before_request(security.csrf_protect)

    # Makes csrf_token() callable from any template, so a form cannot forget
    # to include one because the view did not pass it in.
    app.jinja_env.globals["csrf_token"] = security.generate_token

    @app.after_request
    def set_security_headers(response):
        """Headers that cost nothing and close off common attacks."""
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        return response


def _register_error_handlers(app: Flask) -> None:
    @app.errorhandler(DatabaseUnavailable)
    def handle_database_unavailable(error: DatabaseUnavailable):
        """Explain how to fix the setup instead of showing a stack trace.

        This is the single most common failure for anyone opening the project
        for the first time: MySQL is not running, or the schema has never been
        applied. A traceback tells them nothing; this page tells them the
        command to run.
        """
        return (
            render_template(
                "setup_required.html",
                message=str(error),
                hint=error.hint,
                title="Database not ready",
            ),
            503,
        )

    @app.errorhandler(404)
    def handle_not_found(error):
        return (
            render_template(
                "error.html",
                code=404,
                heading="Page not found",
                message="That page does not exist. The link may be out of date.",
                title="Not found",
            ),
            404,
        )

    @app.errorhandler(400)
    def handle_bad_request(error):
        return (
            render_template(
                "error.html",
                code=400,
                heading="That request could not be processed",
                message=getattr(error, "description", "The form data was not valid."),
                title="Bad request",
            ),
            400,
        )

    @app.errorhandler(500)
    def handle_server_error(error):
        return (
            render_template(
                "error.html",
                code=500,
                heading="Something went wrong",
                message=(
                    "An unexpected error occurred. The details are in the "
                    "server log."
                ),
                title="Server error",
            ),
            500,
        )
