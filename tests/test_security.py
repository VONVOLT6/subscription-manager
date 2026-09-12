"""Security behaviour.

These are the tests worth having: each one corresponds to a way the previous
version could be abused.
"""

from __future__ import annotations

import pytest

from tests.conftest import csrf_token_for


class TestCsrf:
    def test_a_post_without_a_token_is_rejected(self, client):
        # Without this, any site can make a logged-in user's browser submit
        # this form just by rendering a hidden form at them.
        response = client.post("/login", data={"email": "a@b.com", "password": "x"})
        assert response.status_code == 400

    def test_a_post_with_a_wrong_token_is_rejected(self, client):
        csrf_token_for(client)
        response = client.post(
            "/login",
            data={"email": "a@b.com", "password": "x", "csrf_token": "wrong"},
        )
        assert response.status_code == 400

    def test_a_post_with_the_right_token_is_allowed_through(self, client, fake_db):
        token = csrf_token_for(client)
        fake_db.queue([])  # no such user; the point is it reaches the view
        response = client.post(
            "/login",
            data={"email": "a@b.com", "password": "x", "csrf_token": token},
        )
        assert response.status_code != 400

    def test_get_requests_need_no_token(self, client):
        assert client.get("/login").status_code == 200

    def test_delete_is_protected(self, auth_client):
        response = auth_client.post("/subscriptions/1/delete")
        assert response.status_code == 400

    def test_the_token_reaches_the_rendered_form(self, client):
        html = client.get("/login").get_data(as_text=True)
        assert 'name="csrf_token"' in html

    def test_healthz_is_exempt(self, client, fake_db):
        # A monitoring probe holds no session and so can have no token.
        response = client.get("/healthz")
        assert response.status_code in (200, 503)


class TestAuthentication:
    def test_dashboard_redirects_when_signed_out(self, client):
        response = client.get("/dashboard")
        assert response.status_code == 302
        assert "/login" in response.headers["Location"]

    @pytest.mark.parametrize(
        "path",
        ["/dashboard", "/subscriptions", "/analytics", "/subscriptions/add"],
    )
    def test_every_private_page_requires_sign_in(self, client, path):
        assert client.get(path).status_code == 302

    def test_help_is_public(self, client):
        # Someone who cannot sign in still needs to be able to read the help.
        assert client.get("/help").status_code == 200

    def test_logout_rejects_get(self, auth_client):
        # A GET logout can be fired by any <img src> pointing at the URL.
        assert auth_client.get("/logout").status_code == 405

    def test_logout_clears_the_session(self, auth_client):
        token = csrf_token_for(auth_client)
        auth_client.post("/logout", data={"csrf_token": token})
        with auth_client.session_transaction() as session:
            assert "user_id" not in session

    def test_a_failed_login_does_not_reveal_whether_the_email_exists(
        self, client, fake_db
    ):
        token = csrf_token_for(client)
        fake_db.queue([])
        no_such_user = client.post(
            "/login",
            data={"email": "nobody@b.com", "password": "x", "csrf_token": token},
        ).get_data(as_text=True)

        token = csrf_token_for(client)
        fake_db.queue(
            [{"user_id": 1, "username": "student", "password_hash": "pbkdf2:sha256:1$a$b"}]
        )
        wrong_password = client.post(
            "/login",
            data={"email": "a@b.com", "password": "wrong", "csrf_token": token},
        ).get_data(as_text=True)

        assert "Incorrect email or password." in no_such_user
        assert "Incorrect email or password." in wrong_password

    def test_login_rotates_the_session(self, client, fake_db):
        from werkzeug.security import generate_password_hash

        with client.session_transaction() as session:
            session["stale"] = "value-from-before-sign-in"

        token = csrf_token_for(client)
        fake_db.queue(
            [
                {
                    "user_id": 7,
                    "username": "student",
                    "password_hash": generate_password_hash("correct-horse"),
                }
            ]
        )
        client.post(
            "/login",
            data={
                "email": "a@b.com",
                "password": "correct-horse",
                "csrf_token": token,
            },
        )

        with client.session_transaction() as session:
            assert session.get("user_id") == 7
            assert "stale" not in session


class TestOwnership:
    def test_editing_another_users_subscription_finds_nothing(
        self, auth_client, fake_db
    ):
        # The fake returns no row, which is what the real query does when the
        # subscription belongs to somebody else.
        fake_db.queue([])
        response = auth_client.get("/subscriptions/999/edit", follow_redirects=False)
        assert response.status_code == 302

    def test_every_subscription_query_is_scoped_to_the_user(
        self, auth_client, fake_db
    ):
        fake_db.queue([])
        auth_client.get("/subscriptions")
        for query, params in fake_db.queries_containing("FROM subscriptions"):
            assert "user_id = %s" in query, query
            assert 1 in params


class TestHeaders:
    def test_security_headers_are_set(self, client):
        response = client.get("/login")
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        assert response.headers["X-Frame-Options"] == "DENY"
        assert response.headers["Referrer-Policy"] == "same-origin"

    def test_the_session_cookie_is_http_only(self, app):
        assert app.config["SESSION_COOKIE_HTTPONLY"] is True
        assert app.config["SESSION_COOKIE_SAMESITE"] == "Lax"


class TestSqlInjection:
    def test_search_text_is_bound_not_interpolated(self, auth_client, fake_db):
        fake_db.queue([], [])
        auth_client.get("/subscriptions?search=%27%3B+DROP+TABLE+users%3B+--")

        for query, _params in fake_db.executed:
            assert "DROP TABLE" not in query
        # The payload travels as a parameter, where it is data and not SQL.
        assert any(
            any("DROP TABLE" in str(p) for p in params)
            for _, params in fake_db.executed
        )

    def test_like_wildcards_in_a_search_are_escaped(self, auth_client, fake_db):
        # Searching for "100%" must not behave as "everything starting 100".
        fake_db.queue([], [])
        auth_client.get("/subscriptions?search=100%25")

        like_params = [
            p
            for _, params in fake_db.executed
            for p in params
            if isinstance(p, str) and p.startswith("%") and p.endswith("%")
        ]
        assert any("\\%" in p for p in like_params)

    def test_a_non_numeric_category_filter_is_ignored(self, auth_client, fake_db):
        fake_db.queue([], [])
        auth_client.get("/subscriptions?category_id=1+OR+1%3D1")
        for query, _ in fake_db.executed:
            assert "OR 1=1" not in query
