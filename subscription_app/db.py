"""Database access.

Every connection in the application is opened through this module, so the
retry, error-translation and cleanup rules live in one place instead of being
repeated in each view.
"""

from __future__ import annotations

import contextlib
from collections.abc import Iterator
from typing import Any

import pymysql
from flask import current_app
from pymysql.cursors import DictCursor


class DatabaseUnavailable(RuntimeError):
    """The database could not be reached, or has not been set up yet.

    Raised instead of letting a raw ``pymysql`` error reach the view, so the
    app can show a page explaining what to run rather than a stack trace.
    """

    def __init__(self, message: str, hint: str = "") -> None:
        super().__init__(message)
        self.hint = hint


def _connection_settings() -> dict[str, Any]:
    return {
        "host": current_app.config["MYSQL_HOST"],
        "port": int(current_app.config["MYSQL_PORT"]),
        "user": current_app.config["MYSQL_USER"],
        "password": current_app.config["MYSQL_PASSWORD"],
        "database": current_app.config["MYSQL_DB"],
        "cursorclass": DictCursor,
        "charset": "utf8mb4",
        # Without this, a dropped connection surfaces as a confusing
        # "Lost connection" much later, on an unrelated query.
        "connect_timeout": 5,
        "autocommit": False,
    }


def open_connection() -> pymysql.connections.Connection:
    """Open a connection, translating connection failures into a clear error."""
    try:
        return pymysql.connect(**_connection_settings())
    except pymysql.err.OperationalError as exc:
        code = exc.args[0] if exc.args else 0
        settings = _connection_settings()

        if code == 1049:  # ER_BAD_DB_ERROR
            raise DatabaseUnavailable(
                f"The database {settings['database']!r} does not exist yet.",
                hint="Run:  python manage.py init-db",
            ) from exc
        if code in (1044, 1045):  # access denied
            raise DatabaseUnavailable(
                f"MySQL refused the login for user {settings['user']!r}.",
                hint="Check MYSQL_USER and MYSQL_PASSWORD in your .env file.",
            ) from exc
        raise DatabaseUnavailable(
            f"Could not reach MySQL at {settings['host']}:{settings['port']}.",
            hint=(
                "Start the database with:  docker compose up -d\n"
                "or check that your local MySQL server is running."
            ),
        ) from exc


@contextlib.contextmanager
def get_cursor(commit: bool = False) -> Iterator[DictCursor]:
    """Yield a cursor, then always close it and its connection.

    The previous version closed connections inline at the end of each view,
    which meant any exception in between leaked the connection. MySQL's default
    connection limit is 151, so a handful of errors under load was enough to
    take the whole application down. A context manager cannot be skipped.

    Args:
        commit: commit on clean exit. Read-only views leave it False.
    """
    connection = open_connection()
    cursor = connection.cursor()
    try:
        yield cursor
        if commit:
            connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()
        connection.close()


def fetch_all(query: str, params: tuple[Any, ...] | list[Any] = ()) -> list[dict]:
    """Run a SELECT and return every row."""
    with get_cursor() as cursor:
        cursor.execute(query, params)
        return cursor.fetchall()


def fetch_one(query: str, params: tuple[Any, ...] | list[Any] = ()) -> dict | None:
    """Run a SELECT and return the first row, or None."""
    with get_cursor() as cursor:
        cursor.execute(query, params)
        return cursor.fetchone()


def execute(query: str, params: tuple[Any, ...] | list[Any] = ()) -> int:
    """Run an INSERT, UPDATE or DELETE and return the new row id.

    The id is only meaningful after an INSERT into a table with an
    AUTO_INCREMENT column; callers of UPDATE and DELETE ignore it.
    """
    with get_cursor(commit=True) as cursor:
        cursor.execute(query, params)
        return cursor.lastrowid


def check_connection() -> tuple[bool, str]:
    """Probe the database for the health check and the setup doctor.

    Returns:
        (ok, message). The message is written for a person to read.
    """
    try:
        with get_cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
            cursor.execute(
                """
                SELECT COUNT(*) AS present
                FROM information_schema.tables
                WHERE table_schema = %s
                  AND table_name IN ('users', 'categories', 'subscriptions', 'payments')
                """,
                (current_app.config["MYSQL_DB"],),
            )
            present = cursor.fetchone()["present"]

        if present < 4:
            return False, (
                f"Connected, but only {present} of the 4 required tables exist. "
                "Run:  python manage.py init-db"
            )
        return True, "Connected, and all tables are present."
    except DatabaseUnavailable as exc:
        return False, f"{exc} {exc.hint}".strip()
