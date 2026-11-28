"""The template helpers: rupee formatting, badge colours, the renewal chart's
months, and the date arithmetic behind the renewal badges."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

import pytest

from subscription_app.helpers import days_until, inr, renewal_months, service_hue


class TestRupees:
    @pytest.mark.parametrize(
        "value, expected",
        [
            (649, "₹649"),
            (Decimal("124.92"), "₹124.92"),
            (7243, "₹7,243"),
            (86916, "₹86,916"),
            (123456, "₹1,23,456"),
            (1234567.5, "₹12,34,567.50"),
            (0, "₹0"),
            (None, "₹0"),
            (Decimal("-1500"), "-₹1,500"),
        ],
    )
    def test_indian_digit_grouping(self, value, expected):
        assert inr(value) == expected

    @pytest.mark.parametrize(
        "value, expected",
        [
            (Decimal("124.92"), "₹124.92"),
            (Decimal("124.49"), "₹124.49"),
            (Decimal("1675.60"), "₹1,675.60"),
            (Decimal("0.50"), "₹0.50"),
            (Decimal("200866.20"), "₹2,00,866.20"),
        ],
    )
    def test_paise_are_never_rounded_away(self, value, expected):
        # The user's rule: if there are paise, they stay exactly as they are.
        assert inr(value) == expected

    def test_a_worked_out_figure_is_given_to_the_paisa(self):
        # An average such as 16738.85 / 26 has more digits than money does;
        # it is shown to the paisa, never to the rupee.
        assert inr(Decimal("16738.85") / 26) == "₹643.80"
        assert inr(Decimal("0.004")) == "₹0"

    def test_rubbish_does_not_raise(self):
        assert inr("not money") == "₹0"


class TestRenewalMonths:
    def test_every_month_appears_with_quiet_ones_at_zero(self):
        rows = [{"year": 2026, "month": 12, "total": Decimal("3868.60")}, {"year": 2027, "month": 3, "total": 575}]
        months = renewal_months(rows, date(2026, 11, 27))
        assert months == [
            ("Nov", Decimal("0")), ("Dec", Decimal("3868.60")), ("Jan", Decimal("0")),
            ("Feb", Decimal("0")), ("Mar", Decimal("575")), ("Apr", Decimal("0")),
        ]

    def test_crosses_the_year_end(self):
        assert [label for label, _ in renewal_months([], date(2026, 9, 1))] == ["Sep", "Oct", "Nov", "Dec", "Jan", "Feb"]

    def test_a_row_outside_the_window_is_ignored(self):
        months = renewal_months([{"year": 2030, "month": 1, "total": 99}], date(2026, 11, 1))
        assert sum(value for _, value in months) == 0


class TestServiceHue:
    def test_is_stable_and_case_insensitive(self):
        assert service_hue("Netflix") == service_hue(" netflix ")

    def test_stays_in_range_and_varies(self):
        hues = {service_hue(name) for name in ("Netflix", "Spotify", "Amazon Prime", "Notion", "Zoom")}
        assert all(0 <= hue < 360 for hue in hues)
        assert len(hues) > 1

    def test_handles_nothing(self):
        assert 0 <= service_hue(None) < 360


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
