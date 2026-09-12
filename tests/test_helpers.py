"""Date arithmetic behind the renewal badges."""

from __future__ import annotations

from datetime import date, datetime

from subscription_app.helpers import days_until


class TestDaysUntil:
    def test_a_future_date_is_positive(self):
        assert days_until(date(2026, 1, 10), today=date(2026, 1, 1)) == 9

    def test_today_is_zero(self):
        assert days_until(date(2026, 1, 1), today=date(2026, 1, 1)) == 0

    def test_a_past_date_is_negative(self):
        # Negative is what drives the "overdue" badge, so the sign matters.
        assert days_until(date(2025, 12, 30), today=date(2026, 1, 1)) == -2

    def test_a_datetime_is_reduced_to_its_date(self):
        assert days_until(datetime(2026, 1, 10, 23, 59), today=date(2026, 1, 1)) == 9

    def test_none_stays_none(self):
        # Distinguishes "no renewal date set" from "renews today", which a
        # plain 0 would not.
        assert days_until(None) is None

    def test_it_crosses_a_month_boundary(self):
        assert days_until(date(2026, 2, 1), today=date(2026, 1, 28)) == 4

    def test_it_handles_a_leap_day(self):
        assert days_until(date(2028, 3, 1), today=date(2028, 2, 28)) == 2
