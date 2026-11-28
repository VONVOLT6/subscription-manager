"""View behaviour: what each page renders, and what it does with a bad form."""

from __future__ import annotations

from datetime import date, timedelta

import pymysql
import pytest

from tests.conftest import csrf_token_for


def subscription_row(**overrides) -> dict:
    row = {
        "subscription_id": 1,
        "user_id": 1,
        "category_id": 1,
        "service_name": "Netflix",
        "monthly_cost": 649.00,
        "renewal_date": date.today() + timedelta(days=3),
        "payment_status": "Active",
        "notes": "Family plan",
        "category_name": "Entertainment",
        "created_at": date.today(),
    }
    row.update(overrides)
    return row


class TestPublicPages:
    def test_root_redirects_to_login_when_signed_out(self, client):
        response = client.get("/")
        assert response.status_code == 302
        assert "/login" in response.headers["Location"]

    def test_root_redirects_to_dashboard_when_signed_in(self, auth_client):
        response = auth_client.get("/")
        assert "/dashboard" in response.headers["Location"]

    def test_login_page_renders(self, client):
        assert b"SubTrack" in client.get("/login").data

    def test_help_page_explains_the_statuses(self, client):
        html = client.get("/help").get_data(as_text=True)
        assert "Cancelled" in html
        assert "Active" in html

    def test_an_unknown_url_returns_a_useful_404(self, client):
        response = client.get("/no-such-page")
        assert response.status_code == 404
        assert b"Page not found" in response.data


class TestRegistration:
    def test_a_valid_signup_redirects_to_login(self, client, fake_db):
        token = csrf_token_for(client)
        response = client.post(
            "/register",
            data={
                "username": "newuser",
                "email": "new@example.com",
                "password": "longenoughpassword",
                "csrf_token": token,
            },
        )
        assert response.status_code == 302
        assert "/login" in response.headers["Location"]

    def test_the_password_is_hashed_before_it_is_stored(self, client, fake_db):
        token = csrf_token_for(client)
        client.post(
            "/register",
            data={
                "username": "newuser",
                "email": "new@example.com",
                "password": "longenoughpassword",
                "csrf_token": token,
            },
        )
        inserts = fake_db.queries_containing("INSERT INTO users")
        assert inserts
        _, params = inserts[0]
        assert "longenoughpassword" not in params
        # Werkzeug picks the scheme (scrypt as of 3.0, pbkdf2 before it), so
        # the assertion is that a hash was stored, not which algorithm.
        assert any(
            isinstance(p, str) and p.startswith(("scrypt:", "pbkdf2:"))
            for p in params
        )

    def test_an_invalid_signup_re_renders_the_form(self, client, fake_db):
        token = csrf_token_for(client)
        response = client.post(
            "/register",
            data={
                "username": "x",
                "email": "bad",
                "password": "short",
                "csrf_token": token,
            },
        )
        assert response.status_code == 400
        assert not fake_db.queries_containing("INSERT INTO users")

    def test_a_duplicate_email_is_reported_as_such(self, client, fake_db):
        token = csrf_token_for(client)
        fake_db.raise_on_execute = pymysql.err.IntegrityError(1062, "Duplicate entry")
        response = client.post(
            "/register",
            data={
                "username": "newuser",
                "email": "taken@example.com",
                "password": "longenoughpassword",
                "csrf_token": token,
            },
        )
        assert response.status_code == 409
        assert b"already registered" in response.data


class TestDashboard:
    def test_it_renders_the_headline_numbers(self, auth_client, fake_db):
        fake_db.queue(
            [{"total_active": 5}],
            [{"monthly_spending": 2000}],
            [subscription_row()],
            [subscription_row()],
            [{"category_name": "Entertainment", "total": 1000}],
            [{"payment_status": "Active", "total": 5}],
            [{"year": 2026, "month": 12, "total": 2000}],
        )
        response = auth_client.get("/dashboard")
        assert response.status_code == 200
        assert b"Netflix" in response.data

    def test_it_survives_an_account_with_nothing_in_it(self, auth_client, fake_db):
        # A brand-new account hits every "no rows" path at once, which is
        # exactly where an unguarded fetchone()[...] raises.
        fake_db.queue([{"total_active": 0}], [{"monthly_spending": 0}])
        assert auth_client.get("/dashboard").status_code == 200


class TestSubscriptions:
    def test_the_list_renders(self, auth_client, fake_db):
        fake_db.queue([subscription_row()], [{"category_id": 1, "category_name": "Entertainment"}])
        response = auth_client.get("/subscriptions")
        assert response.status_code == 200
        assert b"Netflix" in response.data

    def test_an_empty_list_still_renders(self, auth_client, fake_db):
        fake_db.queue([], [])
        assert auth_client.get("/subscriptions").status_code == 200

    def test_filters_are_applied_as_parameters(self, auth_client, fake_db):
        fake_db.queue([], [])
        auth_client.get("/subscriptions?search=net&category_id=2&status=Active")

        main_query = fake_db.queries_containing("FROM subscriptions s")[0]
        query, params = main_query
        assert "s.service_name LIKE %s" in query
        assert "s.category_id = %s" in query
        assert "s.payment_status = %s" in query
        assert 2 in params
        assert "Active" in params

    def test_an_invalid_status_filter_is_ignored(self, auth_client, fake_db):
        fake_db.queue([], [])
        auth_client.get("/subscriptions?status=Paused")
        query, params = fake_db.queries_containing("FROM subscriptions s")[0]
        assert "payment_status = %s" not in query


class TestAddSubscription:
    def test_the_form_renders(self, auth_client, fake_db):
        fake_db.queue([{"category_id": 1, "category_name": "Entertainment"}])
        assert auth_client.get("/subscriptions/add").status_code == 200

    def test_a_valid_submission_writes_both_rows(self, auth_client, fake_db):
        token = csrf_token_for(auth_client)
        with auth_client.session_transaction() as session:
            session["user_id"] = 1
            session["username"] = "student"

        response = auth_client.post(
            "/subscriptions/add",
            data={
                "service_name": "Spotify",
                "category_id": "2",
                "monthly_cost": "119.00",
                "renewal_date": "2026-12-01",
                "payment_status": "Active",
                "notes": "",
                "csrf_token": token,
            },
        )
        assert response.status_code == 302
        # A subscription with no payment history is an inconsistent state, so
        # both inserts must happen.
        assert fake_db.queries_containing("INSERT INTO subscriptions")
        assert fake_db.queries_containing("INSERT INTO payments")

    def test_an_invalid_submission_writes_nothing(self, auth_client, fake_db):
        token = csrf_token_for(auth_client)
        with auth_client.session_transaction() as session:
            session["user_id"] = 1
            session["username"] = "student"
        fake_db.queue([{"category_id": 1, "category_name": "Entertainment"}])

        response = auth_client.post(
            "/subscriptions/add",
            data={
                "service_name": "",
                "category_id": "2",
                "monthly_cost": "-5",
                "renewal_date": "nope",
                "payment_status": "Paused",
                "csrf_token": token,
            },
        )
        assert response.status_code == 400
        assert not fake_db.queries_containing("INSERT INTO subscriptions")

    def test_a_rejected_form_keeps_what_the_user_typed(self, auth_client, fake_db):
        token = csrf_token_for(auth_client)
        with auth_client.session_transaction() as session:
            session["user_id"] = 1
            session["username"] = "student"
        fake_db.queue([{"category_id": 1, "category_name": "Entertainment"}])

        response = auth_client.post(
            "/subscriptions/add",
            data={
                "service_name": "Disney Plus",
                "category_id": "1",
                "monthly_cost": "-5",
                "renewal_date": "2026-12-01",
                "payment_status": "Active",
                "csrf_token": token,
            },
        )
        # Making them retype everything because one field was wrong is the
        # difference between a form that is usable and one that is not.
        assert b"Disney Plus" in response.data


class TestDeleteSubscription:
    def test_deleting_something_that_is_not_yours_deletes_nothing(
        self, auth_client, fake_db
    ):
        token = csrf_token_for(auth_client)
        with auth_client.session_transaction() as session:
            session["user_id"] = 1
            session["username"] = "student"
        fake_db.queue([])  # the ownership check finds no row

        response = auth_client.post(
            "/subscriptions/999/delete", data={"csrf_token": token}
        )
        assert response.status_code == 302
        assert not fake_db.queries_containing("DELETE FROM subscriptions")

    def test_deleting_your_own_subscription_works(self, auth_client, fake_db):
        token = csrf_token_for(auth_client)
        with auth_client.session_transaction() as session:
            session["user_id"] = 1
            session["username"] = "student"
        fake_db.queue([{"service_name": "Netflix"}])

        response = auth_client.post(
            "/subscriptions/1/delete", data={"csrf_token": token}
        )
        assert response.status_code == 302
        deletes = fake_db.queries_containing("DELETE FROM subscriptions")
        assert deletes
        assert "user_id = %s" in deletes[0][0]


class TestErrorPages:
    def test_a_database_outage_shows_the_setup_page(self, client, monkeypatch):
        from subscription_app.db import DatabaseUnavailable

        def explode(*_args, **_kwargs):
            raise DatabaseUnavailable(
                "Could not reach MySQL.", hint="docker compose up -d"
            )

        monkeypatch.setattr("subscription_app.routes.fetch_one", explode)

        token = csrf_token_for(client)
        response = client.post(
            "/login",
            data={"email": "a@b.com", "password": "x", "csrf_token": token},
        )
        assert response.status_code == 503
        # The point: a runnable command, not a stack trace.
        assert b"docker compose up -d" in response.data
