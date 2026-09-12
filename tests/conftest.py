"""Shared test fixtures.

The suite runs with no MySQL server. The database module is the only thing
that talks to MySQL, so it is replaced with an in-memory fake — which means
the tests exercise the real views, the real validators, the real templates and
the real CSRF handling, and only the driver is stubbed.

The trade-off is deliberate: these tests verify application behaviour, not that
MySQL works. That the SQL itself is valid is checked by the `schema` job in CI,
which applies schema.sql and seed.sql to a real MySQL 8.4.
"""

from __future__ import annotations

import contextlib
from typing import Any

import pytest

from subscription_app import create_app


class FakeCursor:
    """Records queries and returns whatever the test queued up."""

    def __init__(self, store: FakeDatabase) -> None:
        self._store = store
        self._result: list[dict] = []
        self.lastrowid = 1

    def execute(self, query: str, params: Any = ()) -> None:
        self._store.executed.append((" ".join(query.split()), tuple(params or ())))
        self._result = self._store.next_result()

    def fetchall(self) -> list[dict]:
        return list(self._result)

    def fetchone(self) -> dict | None:
        return self._result[0] if self._result else None

    def close(self) -> None:
        pass


class FakeDatabase:
    """Stands in for MySQL.

    Tests queue result sets with `queue()`; each `execute` pops the next one.
    Anything not queued comes back as an empty result, which is the right
    default: a view that mishandles "no rows" should fail here rather than in
    front of a user.
    """

    def __init__(self) -> None:
        self.executed: list[tuple[str, tuple]] = []
        self._results: list[list[dict]] = []
        self.raise_on_execute: Exception | None = None

    def queue(self, *result_sets: list[dict]) -> None:
        self._results.extend(result_sets)

    def next_result(self) -> list[dict]:
        if self.raise_on_execute is not None:
            raise self.raise_on_execute
        return self._results.pop(0) if self._results else []

    def queries_containing(self, fragment: str) -> list[tuple[str, tuple]]:
        return [q for q in self.executed if fragment in q[0]]


@pytest.fixture
def fake_db(monkeypatch) -> FakeDatabase:
    """Replace the database module's entry points with the fake."""
    store = FakeDatabase()

    @contextlib.contextmanager
    def fake_get_cursor(commit: bool = False):
        yield FakeCursor(store)

    def fake_fetch_all(query: str, params: Any = ()) -> list[dict]:
        with fake_get_cursor() as cursor:
            cursor.execute(query, params)
            return cursor.fetchall()

    def fake_fetch_one(query: str, params: Any = ()) -> dict | None:
        with fake_get_cursor() as cursor:
            cursor.execute(query, params)
            return cursor.fetchone()

    def fake_execute(query: str, params: Any = ()) -> int:
        with fake_get_cursor(commit=True) as cursor:
            cursor.execute(query, params)
            return cursor.lastrowid

    # Patched where they are used, not where they are defined: routes.py
    # imported the names directly, so patching subscription_app.db would leave
    # the view functions still pointing at the originals.
    for module in ("subscription_app.routes",):
        monkeypatch.setattr(f"{module}.get_cursor", fake_get_cursor)
        monkeypatch.setattr(f"{module}.fetch_all", fake_fetch_all)
        monkeypatch.setattr(f"{module}.fetch_one", fake_fetch_one)
        monkeypatch.setattr(f"{module}.execute", fake_execute)

    return store


@pytest.fixture
def app(fake_db):
    application = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-key-not-a-real-secret",
            "WTF_CSRF_ENABLED": True,
        }
    )
    return application


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def auth_client(client):
    """A client with a signed-in session, for testing pages behind login."""
    with client.session_transaction() as session:
        session["user_id"] = 1
        session["username"] = "student"
    return client


def csrf_token_for(client) -> str:
    """Mint a CSRF token bound to this client's session.

    Writing it into the session directly is the same thing the app does on
    first render, and it saves every test having to scrape a form first.
    """
    with client.session_transaction() as session:
        session["_csrf_token"] = "test-csrf-token"
    return "test-csrf-token"
