"""Tests for reading subscription details out of OCR text.

Every sample below is the kind of text Tesseract actually returns from a
billing screenshot: the real wording of these pages, with the line breaks the
engine produces and, in a few cases, the specific characters it gets wrong.
None of them need Tesseract to run, which is the point of keeping ``extract``
free of the engine.

The date tests matter most. A billing page nearly always shows more than one
date, and picking the wrong one would put a renewal in the past on every
import without ever looking like a failure.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from subscription_app.extract import extract

TODAY = date(2026, 11, 25)


def read(text: str):
    return extract(text, today=TODAY)


# ---------------------------------------------------------------- services


class TestServiceName:
    def test_recognises_a_known_service(self):
        result = read("Netflix\nPremium plan\n₹649/month")
        assert result.service_name.value == "Netflix"
        assert result.service_name.level == "high"

    def test_never_fills_a_category(self):
        # A screenshot never states a category. Mapping Netflix to
        # "Entertainment" would be filling a field the picture did not hold,
        # so the result has no category at all.
        result = read("Netflix\nPremium plan\n₹649/month")
        assert not hasattr(result, "category_name")
        assert "category_name" not in result.fields

    def test_prefers_the_longer_more_specific_alias(self):
        # "hotstar" alone is also in the catalogue; the longer alias must win.
        assert read("Disney+ Hotstar Super").service_name.value == "JioHotstar"
        assert read("YouTube Music Premium").service_name.value == "YouTube Music"

    def test_tolerates_a_common_ocr_misread_of_the_name(self):
        assert read("Netflex\n₹649 per month").service_name.value == "Netflix"

    def test_leaves_an_unrecognised_service_empty_rather_than_guessing(self):
        # The old fallback picked "the line that looks like a name", which on
        # a real page picked headings like "Your plan". An empty field the
        # person can see beats a confident-looking wrong one.
        result = read("Zorblat Cloud\nSubscription renews 3 Dec 2026\n₹199/month")
        assert not result.service_name.found
        assert any("left for you to type" in w for w in result.warnings)
        # The rest of the picture is still read.
        assert result.monthly_cost.value == Decimal("199")
        assert result.renewal_date.value == date(2026, 12, 3)

    def test_a_heading_is_never_taken_for_the_name(self):
        result = read("Your plan\nPremium Individual\n₹119.00 / month")
        assert not result.service_name.found

    def test_leaves_the_name_empty_when_there_is_no_candidate(self):
        result = read("₹199/month\nnext billing date 03/12/2026")
        assert not result.service_name.found


# ------------------------------------------------------------------ money


class TestAmount:
    @pytest.mark.parametrize(
        "text, expected",
        [
            ("₹649/month", Decimal("649")),
            ("Rs. 499 per month", Decimal("499")),
            ("Rs.1,499.00 monthly", Decimal("1499.00")),
            ("INR 119.00 a month", Decimal("119.00")),
            ("Total 299 INR monthly", Decimal("299")),
            ("₹ 1 299 / month", Decimal("1299")),
        ],
    )
    def test_reads_rupee_amounts(self, text, expected):
        assert read(text).monthly_cost.value == expected

    def test_repairs_letters_ocr_puts_inside_a_number(self):
        # Tesseract reads 0 as O and 1 as l often enough to be worth fixing,
        # but only inside something already matched as a number.
        assert read("₹6O9 per month").monthly_cost.value == Decimal("609")
        assert read("Rs. l99/month").monthly_cost.value == Decimal("199")

    def test_prefers_the_price_that_carries_a_period(self):
        text = (
            "Invoice total ₹2,796.00\n"
            "Plan: Premium ₹233 per month\n"
        )
        assert read(text).monthly_cost.value == Decimal("233")

    def test_falls_back_to_a_labelled_bare_number(self):
        result = read("Netflix\nAmount 649\nNext billing date 15 Dec 2026")
        assert result.monthly_cost.value == Decimal("649")
        # No currency symbol, so this is a weaker reading and says so.
        assert result.monthly_cost.level == "medium"

    def test_ignores_things_that_are_not_prices(self):
        assert not read("Netflix\nCard ending 1234\nactive").monthly_cost.found

    def test_a_misread_rupee_sign_still_gives_the_price_and_says_to_check(self):
        # Tesseract's actual reading of a light-mode Spotify plan page: the
        # rupee sign came out as "~". The day in "renews on 3 January" was
        # once taken for the price instead.
        result = read(
            "Spotify\n\nYour plan\n\nPremium Individual\n~119/month\n\n"
            "Your plan renews on 3 January 2027.\n\nCard ending 4321\n"
        )
        assert result.monthly_cost.value == Decimal("119")
        assert result.monthly_cost.level == "medium"
        assert not result.currency.found
        assert any("currency symbol" in w for w in result.warnings)
        assert result.renewal_date.value == date(2027, 1, 3)

    @pytest.mark.parametrize(
        "text",
        [
            "Your plan renews on 3 January 2027",
            "Plan renews December 4, 2026",
            "Total due 14/03/2027",
            "Bill date 2026-12-15",
        ],
    )
    def test_a_number_inside_a_date_is_never_the_price(self, text):
        assert not read(text).monthly_cost.found

    def test_rejects_an_implausible_amount(self):
        # Four decimal places is a misread, not a price.
        assert not read("₹123.4567 per month").monthly_cost.found


class TestCurrency:
    def test_warns_when_the_amount_is_not_in_rupees(self):
        # monthly_cost has no currency column and every template prints "Rs.",
        # so a dollar amount saved as-is would quietly corrupt the totals.
        result = read("Google One\n$2.99/month\nRenews on 4 Dec 2026")
        assert result.currency.value == "USD"
        assert result.monthly_cost.value == Decimal("2.99")
        assert any("USD" in w and "rupees" in w for w in result.warnings)

    def test_does_not_warn_about_rupees(self):
        result = read("Netflix ₹649/month renews 15 Dec 2026")
        assert result.currency.value == "INR"
        assert not any("rupees" in w for w in result.warnings)


class TestBillingPeriod:
    @pytest.mark.parametrize(
        "text, period",
        [
            ("₹649/month", "monthly"),
            ("₹649 per month", "monthly"),
            ("₹1499/year", "yearly"),
            ("₹1499 annually", "yearly"),
            ("₹1499 p.a.", "yearly"),
            ("₹299 quarterly", "quarterly"),
            ("₹899 every 6 months", "half-yearly"),
            ("₹49 per week", "weekly"),
        ],
    )
    def test_reads_the_period(self, text, period):
        assert read(text).period.value == period

    def test_converts_an_annual_price_to_a_monthly_one(self):
        # The column stores a monthly cost, so an annual price has to be
        # divided or the dashboard total is twelve times too high.
        result = read("Amazon Prime\n₹1499/year\nRenews 20 Jan 2027")
        assert result.monthly_cost.value == Decimal("124.92")
        assert any("1,499" in w and "124.92" in w for w in result.warnings)

    def test_the_conversion_warning_reads_as_a_sentence(self):
        # It used to say "per yearly", which reads like a bug and makes the
        # number look less trustworthy than it is.
        result = read("Amazon Prime Rs. 1499 / year renews 20 Jan 2027")
        assert any("per year, so the monthly cost is 124.92" in w for w in result.warnings)

    def test_converts_a_quarterly_price(self):
        result = read("SonyLIV\nRs. 699 quarterly\nrenews 1 Feb 2027")
        assert result.monthly_cost.value == Decimal("233.00")

    def test_does_not_assume_a_period_that_is_not_shown(self):
        # The price is in the picture, so it is entered — exactly as printed.
        # The period is not, so it is not reported, nothing is converted, and
        # the person is told the price may not be monthly.
        result = read("Netflix\n₹649\nNext billing date 15 Dec 2026")
        assert not result.period.found
        assert result.monthly_cost.value == Decimal("649")
        assert result.monthly_cost.level != "high"
        assert any("does not say how often" in w for w in result.warnings)


# ------------------------------------------------------------------- dates


class TestRenewalDate:
    @pytest.mark.parametrize(
        "text, expected",
        [
            ("Next billing date: 15 December 2026", date(2026, 12, 15)),
            ("Next billing date: 15th Dec, 2026", date(2026, 12, 15)),
            ("Your next bill is on 3 Dec 26", date(2026, 12, 3)),
            ("Renews on December 4, 2026", date(2026, 12, 4)),
            ("Renews on Dec 4 2026", date(2026, 12, 4)),
            ("Next payment 2026-12-15", date(2026, 12, 15)),
            ("Next charge 20/01/2027", date(2027, 1, 20)),
            ("Due on 15-12-2026", date(2026, 12, 15)),
            ("Expires 15.12.2026", date(2026, 12, 15)),
        ],
    )
    def test_reads_every_format_these_pages_use(self, text, expected):
        assert read(text).renewal_date.value == expected

    def test_picks_the_next_charge_over_the_last_payment(self):
        # The single most important case. Netflix, Spotify and most banks show
        # both dates; choosing by position would pick the wrong one.
        text = (
            "Netflix\n"
            "Last payment 15 November 2026  ₹649\n"
            "Next billing date 15 December 2026\n"
        )
        result = read(text)
        assert result.renewal_date.value == date(2026, 12, 15)
        assert result.renewal_date.level == "high"

    def test_picks_the_next_charge_when_the_past_date_comes_second(self):
        text = (
            "Your next bill is on 3 Dec 2026\n"
            "You joined on 3 Jan 2024\n"
        )
        assert read(text).renewal_date.value == date(2026, 12, 3)

    def test_reads_a_day_first_numeric_date(self):
        # India, and most non-US billing pages, write the day first.
        assert read("Renewal date: 25/12/2026").renewal_date.value == date(2026, 12, 25)

    def test_flags_a_genuinely_ambiguous_numeric_date(self):
        # 03/04/2026 is 3 April day-first and 4 March month-first. Read it
        # day-first, but drop the confidence so the review screen says so
        # rather than presenting a coin flip as a fact.
        result = read("Netflix\n₹649/month\nNext billing date 03/04/2026")
        assert result.renewal_date.value == date(2026, 4, 3)
        assert result.renewal_date.level != "high"

    def test_is_not_confused_by_an_impossible_day_first_reading(self):
        # 12/25/2026 cannot be day-first, so it has to be month-first.
        assert read("Renews 12/25/2026").renewal_date.value == date(2026, 12, 25)

    def test_warns_about_a_date_that_has_already_passed(self):
        result = read("Netflix\n₹649/month\nNext billing date 15 October 2026")
        assert result.renewal_date.value == date(2026, 10, 15)
        assert any("already passed" in w for w in result.warnings)

    def test_warns_when_no_date_was_found(self):
        result = read("Netflix Premium\n₹649/month")
        assert not result.renewal_date.found
        assert any("No renewal date" in w for w in result.warnings)

    def test_ignores_a_nonsense_date(self):
        assert not read("Renews on 45/99/2026").renewal_date.found

    def test_never_offers_a_past_payment_date_as_the_renewal(self):
        # Only the last payment is shown. Filling it in would put a renewal
        # date in the past and call it a reading; it is named instead.
        result = read("Spotify\n₹119/month\nLast payment 3 November 2026")
        assert not result.renewal_date.found
        assert any("past payment (03 Nov 2026)" in w for w in result.warnings)

    def test_leaves_an_unlabelled_date_for_the_person(self):
        # The date is in the picture, but nothing says what it is — it could
        # just as easily be the date of a charge already made.
        result = read("Netflix\n₹649/month\n15 December 2026")
        assert not result.renewal_date.found
        assert any(
            "15 Dec 2026" in w and "nothing says it is the renewal date" in w
            for w in result.warnings
        )

    def test_an_upcoming_debit_counts_as_the_renewal(self):
        # "debited" marks a past charge, but "will be debited" is a future one,
        # and has to be recognised as such before the past check runs.
        result = read("Netflix ₹649/month\nWill be debited on 15 Dec 2026")
        assert result.renewal_date.value == date(2026, 12, 15)

    def test_says_how_an_ambiguous_date_was_read(self):
        result = read("Netflix\n₹649/month\nNext billing date 03/04/2026")
        assert any("day-first" in w and "03 April 2026" in w for w in result.warnings)


# ------------------------------------------------------------------ status


class TestStatus:
    def test_reads_a_cancellation_over_the_word_active(self):
        # A cancellation notice usually says "active until ...", so the order
        # of these checks is what makes this come out right.
        text = "Your Netflix membership is cancelled.\nStill active until 15 Dec 2026"
        assert read(text).payment_status.value == "Cancelled"

    def test_reads_an_expiry(self):
        assert read("Spotify Premium expired\nPayment failed").payment_status.value == "Expired"

    def test_reports_nothing_when_the_screenshot_does_not_say(self):
        # Silence is not evidence of "Active". The form still defaults to
        # it, but the scan does not claim to have read it - otherwise
        # every import would look like it found one more field than it did.
        result = read("Netflix\n₹649/month\nnext bill 15 Dec 2026")
        assert not result.payment_status.found


# ------------------------------------------------- whole, realistic inputs


class TestRealScreenshots:
    def test_netflix_billing_page(self):
        text = (
            "Membership & Billing\n"
            "\n"
            "DVD queue\n"
            "Netflix\n"
            "Premium  4 screens  ₹649/month\n"
            "Next billing date: 15 December 2026\n"
            "Payment method  Visa ending in 4242\n"
        )
        result = read(text)
        assert result.service_name.value == "Netflix"
        assert result.monthly_cost.value == Decimal("649")
        assert result.renewal_date.value == date(2026, 12, 15)
        # The page states no status, so none is claimed; three of three fields
        # a picture can hold were read.
        assert not result.payment_status.found
        assert result.found_count == 3

    def test_spotify_plan_page(self):
        text = (
            "Spotify\n"
            "Your plan\n"
            "Premium Individual\n"
            "₹119.00 / month\n"
            "Your next bill is on 3 December 2026.\n"
            "Change plan   Cancel plan\n"
        )
        result = read(text)
        assert result.service_name.value == "Spotify"
        assert result.monthly_cost.value == Decimal("119.00")
        assert result.renewal_date.value == date(2026, 12, 3)
        # "Cancel plan" is a button, not a cancellation.
        assert not result.payment_status.found

    def test_amazon_prime_annual_receipt(self):
        text = (
            "Prime Membership\n"
            "Rs. 1,499 / year\n"
            "Your membership renews on 20/01/2027\n"
        )
        result = read(text)
        assert result.service_name.value == "Amazon Prime"
        assert result.monthly_cost.value == Decimal("124.92")
        assert result.renewal_date.value == date(2027, 1, 20)

    def test_bank_debit_message(self):
        # A bank message dates the charge that already happened. That is not
        # the renewal date, so it is not filled in — but it is named, so the
        # person can see it and work the renewal out themselves.
        text = (
            "INR 649.00 debited from A/c XX4242 on 15-11-2026 to NETFLIX.\n"
            "Not you? Call 1800123456\n"
        )
        result = read(text)
        assert result.service_name.value == "Netflix"
        assert result.monthly_cost.value == Decimal("649.00")
        assert not result.renewal_date.found
        assert any("past payment (15 Nov 2026)" in w for w in result.warnings)

    def test_dark_mode_google_one_in_dollars(self):
        text = (
            "Google One\n"
            "200 GB plan\n"
            "$2.99 per month\n"
            "Next payment Dec 4, 2026\n"
        )
        result = read(text)
        assert result.service_name.value == "Google One"
        assert result.renewal_date.value == date(2026, 12, 4)
        assert any("USD" in w for w in result.warnings)
        assert result.needs_attention


# ------------------------------------------------------------ degenerate


class TestNothingUseful:
    def test_empty_text(self):
        result = read("")
        assert not result.found_anything
        assert any("No text could be read" in w for w in result.warnings)

    def test_whitespace_only(self):
        assert not read("   \n\n  \t ").found_anything

    def test_ocr_noise_finds_nothing_confidently(self):
        result = read("|,.~~ ' ·· ,,\n~~~~\n'' ''")
        assert not result.monthly_cost.found
        assert not result.renewal_date.found

    def test_a_photo_of_something_unrelated(self):
        result = read("GOOD MORNING\nHave a nice day")
        assert not result.monthly_cost.found
        assert not result.renewal_date.found
        assert result.needs_attention

    def test_normalises_unicode_without_changing_meaning(self):
        # Tesseract emits full-width digits from some fonts.
        result = read("Netflix\n－９４９ is not a price\n₹649/month")
        assert result.monthly_cost.value == Decimal("649")
