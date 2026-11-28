"""The first-run tour: when it opens, and how finishing it is recorded.

The tour itself is browser code. What is tested here is the server's side of
the contract: a new account's dashboard asks for the tour, a returning one
does not, an older database without the column does not break the dashboard,
and recording completion needs a signed-in user and a CSRF token.
"""

from __future__ import annotations

from datetime import datetime

import pymysql

from subscription_app import routes
from tests.conftest import csrf_token_for

TOUR_MARK = "data-tour-auto"


def dashboard_results(tour_row):
    """The dashboard's queries in order, ending with the tour lookup."""
    return [
        [{"total_active": 0}],
        [{"monthly_spending": 0}],
        [],
        [],
        [{"category_name": "Entertainment", "total": 0}],
        [],
        [],
        tour_row,
    ]


class TestWhenTheTourOpens:
    def test_a_new_account_gets_it_on_the_dashboard(self, auth_client, fake_db):
        fake_db.queue(*dashboard_results([{"tour_completed_at": None}]))
        page = auth_client.get("/dashboard").get_data(as_text=True)
        assert TOUR_MARK in page

    def test_an_account_that_finished_it_does_not(self, auth_client, fake_db):
        fake_db.queue(*dashboard_results([{"tour_completed_at": datetime(2026, 11, 27, 10, 0)}]))
        page = auth_client.get("/dashboard").get_data(as_text=True)
        assert TOUR_MARK not in page

    def test_a_database_without_the_column_counts_as_seen(self, app, monkeypatch):
        # Made before migration 002: MySQL answers "unknown column", which
        # must not turn the dashboard into an error page.
        def unknown_column(*_args, **_kwargs):
            raise pymysql.err.OperationalError(1054, "Unknown column 'tour_completed_at'")

        monkeypatch.setattr(routes, "fetch_one", unknown_column)
        with app.app_context():
            assert routes._tour_pending(1) is False

    def test_only_the_dashboard_opens_it(self, auth_client, fake_db):
        fake_db.queue([], [])
        page = auth_client.get("/subscriptions").get_data(as_text=True)
        assert TOUR_MARK not in page

    def test_help_links_to_a_replay(self, client):
        page = client.get("/help").get_data(as_text=True)
        assert "/dashboard?tour=1" in page


class TestTheGreeting:
    """A first sign-in is not a return, so it is not "Welcome back"."""

    def sign_in(self, client, fake_db, tour_completed_at):
        from werkzeug.security import generate_password_hash

        fake_db.queue(
            [{"user_id": 1, "username": "newbie", "password_hash": generate_password_hash("correct-horse")}],
            [{"tour_completed_at": tour_completed_at}],
        )
        token = csrf_token_for(client)
        client.post("/login", data={"csrf_token": token, "email": "n@example.com", "password": "correct-horse"})
        with client.session_transaction() as session:
            return [message for _, message in session.get("_flashes", [])]

    def test_a_first_sign_in_says_welcome(self, client, fake_db):
        assert self.sign_in(client, fake_db, None) == ["Welcome, newbie."]

    def test_a_returning_sign_in_says_welcome_back(self, client, fake_db):
        assert self.sign_in(client, fake_db, datetime(2026, 11, 1)) == ["Welcome back, newbie."]


class TestRecordingIt:
    def test_finishing_it_is_recorded_once_for_this_user(self, auth_client, fake_db):
        token = csrf_token_for(auth_client)
        response = auth_client.post("/tour/complete", headers={"X-CSRF-Token": token})
        assert response.status_code == 204
        [(query, params)] = fake_db.queries_containing("UPDATE users SET tour_completed_at")
        assert "tour_completed_at IS NULL" in query  # a replay never moves the date
        assert params == (1,)

    def test_it_needs_a_csrf_token(self, auth_client, fake_db):
        response = auth_client.post("/tour/complete")
        assert response.status_code == 400
        assert fake_db.queries_containing("UPDATE users") == []

    def test_it_needs_a_signed_in_user(self, client, fake_db):
        token = csrf_token_for(client)
        response = client.post("/tour/complete", headers={"X-CSRF-Token": token})
        assert response.status_code == 302
        assert fake_db.queries_containing("UPDATE users") == []

    def test_an_old_database_is_not_an_error(self, auth_client, monkeypatch):
        def unknown_column(*_args, **_kwargs):
            raise pymysql.err.OperationalError(1054, "Unknown column 'tour_completed_at'")

        monkeypatch.setattr(routes, "execute", unknown_column)
        token = csrf_token_for(auth_client)
        assert auth_client.post("/tour/complete", headers={"X-CSRF-Token": token}).status_code == 204
