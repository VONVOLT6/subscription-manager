"""Application factory."""

from __future__ import annotations

import os
import secrets
from datetime import date, timedelta

from dotenv import load_dotenv
from flask import Flask, abort, render_template, request

from subscription_app import security
from subscription_app.batch import MAX_BATCH_BYTES
from subscription_app.db import DatabaseUnavailable
from subscription_app.helpers import days_until, inr, service_hue
from subscription_app.uploads import MAX_UPLOAD_BYTES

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

    # Formatting every template shares: money in rupees with Indian digit
    # grouping, and a stable colour for each service's letter badge.
    app.jinja_env.filters["inr"] = inr
    app.jinja_env.filters["service_hue"] = service_hue
    app.jinja_env.globals["days_until"] = days_until

    @app.context_processor
    def inject_today() -> dict:
        # Per request, not at import: a server left running past midnight
        # must not keep showing yesterday's date.
        return {"today": date.today()}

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
        # Screenshot upload needs headroom a text form does not: a batch of
        # images, each still held to MAX_UPLOAD_BYTES by uploads.load_image,
        # plus a little for the rest of the multipart body. Every other
        # endpoint is held to FORM_BODY_LIMIT by the hook below.
        MAX_CONTENT_LENGTH=MAX_BATCH_BYTES + (256 * 1024),
        # Where Tesseract lives, when it is not on PATH. The Windows installer
        # does not add it, so this is the usual thing to set.
        TESSERACT_CMD=os.getenv("TESSERACT_CMD", ""),
    )
    app.config.update(overrides)

    if _is_production() and not os.getenv("SECRET_KEY"):
        raise RuntimeError(
            "SECRET_KEY must be set when FLASK_ENV=production. "
            "Generate one with:  python manage.py new-secret"
        )


def _is_production() -> bool:
    return os.getenv("FLASK_ENV", "development").lower() == "production"


#: The largest body any endpoint other than the screenshot upload may send.
#: Raising MAX_CONTENT_LENGTH for one route would otherwise let every form in
#: the app accept a ten-megabyte POST.
FORM_BODY_LIMIT = 1 * 1024 * 1024

#: Endpoints allowed to receive a file upload.
UPLOAD_ENDPOINTS = frozenset({"main.scan_subscription"})


def _register_security(app: Flask) -> None:
    app.before_request(_limit_body_size)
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


def _limit_body_size() -> None:
    """Hold ordinary forms to a small body, whatever the global limit is.

    Runs before the CSRF check, so a huge body is refused before anything
    parses it.
    """
    if request.endpoint in UPLOAD_ENDPOINTS:
        return
    length = request.content_length
    if length is not None and length > FORM_BODY_LIMIT:
        abort(413)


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

    @app.errorhandler(413)
    def handle_too_large(error):
        """A body over the limit.

        Flask aborts the request before any view runs, so the message has to
        be written here rather than next to the upload field.
        """
        return (
            render_template(
                "error.html",
                code=413,
                heading="That upload is too large",
                message=(
                    f"Each image must be under "
                    f"{MAX_UPLOAD_BYTES // (1024 * 1024)} MB, and one upload "
                    f"under {MAX_BATCH_BYTES // (1024 * 1024)} MB in total. A "
                    "screenshot is normally well under 1 MB; a photo of a "
                    "screen can be cropped to just the part showing the "
                    "subscription."
                ),
                title="Too large",
            ),
            413,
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
