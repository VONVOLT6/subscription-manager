"""Validation rules.

These need no app, no request and no database, which is the point of having
them in their own module.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from subscription_app.validators import validate_registration, validate_subscription


def subscription_form(**overrides) -> dict:
    """A valid form, with fields overridden per test."""
    form = {
        "service_name": "Netflix",
        "category_id": "1",
        "monthly_cost": "649.00",
        "renewal_date": "2026-12-01",
        "payment_status": "Active",
        "notes": "Family plan",
    }
    form.update(overrides)
    return form


class TestRegistration:
    def test_accepts_a_valid_signup(self):
        cleaned, errors = validate_registration("student", "a@b.com", "longenough")
        assert errors == []
        assert cleaned == {"username": "student", "email": "a@b.com"}

    def test_lowercases_and_trims_the_email(self):
        cleaned, _ = validate_registration("student", "  A@B.COM  ", "longenough")
        assert cleaned["email"] == "a@b.com"

    @pytest.mark.parametrize(
        "username",
        ["ab", "has space", "sym!bol", "", "x" * 51],
    )
    def test_rejects_a_bad_username(self, username):
        _, errors = validate_registration(username, "a@b.com", "longenough")
        assert any("Username" in e for e in errors)

    @pytest.mark.parametrize(
        "email",
        ["notanemail", "no@domain", "@nolocal.com", "two@@at.com", ""],
    )
    def test_rejects_a_bad_email(self, email):
        _, errors = validate_registration("student", email, "longenough")
        assert any("email" in e for e in errors)

    def test_rejects_a_short_password(self):
        _, errors = validate_registration("student", "a@b.com", "short")
        assert any("Password" in e for e in errors)

    def test_reports_every_problem_at_once(self):
        # One error at a time means three round trips to fix three mistakes.
        _, errors = validate_registration("a", "bad", "x")
        assert len(errors) == 3


class TestSubscription:
    def test_accepts_a_valid_form(self):
        cleaned, errors = validate_subscription(subscription_form())
        assert errors == []
        assert cleaned["service_name"] == "Netflix"
        assert cleaned["category_id"] == 1
        assert cleaned["monthly_cost"] == Decimal("649.00")
        assert cleaned["renewal_date"] == date(2026, 12, 1)

    def test_parses_cost_as_decimal_not_float(self):
        # Costs are summed by MySQL as DECIMAL. Parsing to float here would
        # reintroduce the rounding the column type exists to avoid.
        cleaned, _ = validate_subscription(subscription_form(monthly_cost="0.10"))
        assert cleaned["monthly_cost"] == Decimal("0.10")
        assert isinstance(cleaned["monthly_cost"], Decimal)

    def test_rejects_an_empty_service_name(self):
        _, errors = validate_subscription(subscription_form(service_name="  "))
        assert any("service name" in e.lower() for e in errors)

    def test_rejects_an_overlong_service_name(self):
        _, errors = validate_subscription(subscription_form(service_name="x" * 101))
        assert any("100 characters" in e for e in errors)

    def test_rejects_a_negative_cost(self):
        # The column has CHECK (monthly_cost >= 0); catching it here turns a
        # database error into a message beside the field.
        _, errors = validate_subscription(subscription_form(monthly_cost="-5"))
        assert any("negative" in e for e in errors)

    @pytest.mark.parametrize("cost", ["abc", "", "1,000", "nan", "inf"])
    def test_rejects_a_non_numeric_cost(self, cost):
        _, errors = validate_subscription(subscription_form(monthly_cost=cost))
        assert errors

    def test_rejects_more_than_two_decimal_places(self):
        _, errors = validate_subscription(subscription_form(monthly_cost="1.239"))
        assert any("2 decimal places" in e for e in errors)

    def test_rejects_an_absurd_cost(self):
        _, errors = validate_subscription(subscription_form(monthly_cost="99999999"))
        assert errors

    @pytest.mark.parametrize("value", ["not-a-date", "2026-13-01", "", "01/12/2026"])
    def test_rejects_a_bad_date(self, value):
        _, errors = validate_subscription(subscription_form(renewal_date=value))
        assert any("date" in e.lower() for e in errors)

    def test_rejects_a_status_outside_the_enum(self):
        # 'Paused' would be rejected by MySQL as a 1265 data-truncation error,
        # which reaches the user as a 500.
        _, errors = validate_subscription(subscription_form(payment_status="Paused"))
        assert any("Status" in e for e in errors)

    @pytest.mark.parametrize("status", ["Active", "Expired", "Cancelled"])
    def test_accepts_every_enum_value(self, status):
        _, errors = validate_subscription(subscription_form(payment_status=status))
        assert errors == []

    def test_rejects_a_non_numeric_category(self):
        _, errors = validate_subscription(subscription_form(category_id="abc"))
        assert any("category" in e.lower() for e in errors)

    def test_rejects_overlong_notes(self):
        _, errors = validate_subscription(subscription_form(notes="x" * 256))
        assert any("255" in e for e in errors)

    def test_trims_whitespace(self):
        cleaned, _ = validate_subscription(
            subscription_form(service_name="  Netflix  ", notes="  note  ")
        )
        assert cleaned["service_name"] == "Netflix"
        assert cleaned["notes"] == "note"
