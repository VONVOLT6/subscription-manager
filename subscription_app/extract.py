"""Reading subscription details out of OCR text.

This module is deliberately pure: text in, detected fields out, no OCR engine
and no database. That is what makes it testable — every case in
``tests/test_extract.py`` is a real string of the kind Tesseract produces from
a billing screenshot, and none of them need Tesseract to run.

Nothing here is ever trusted enough to save on its own. Each field carries a
confidence and the snippet of text it came from, and the review screen shows
both, so the person can see what was read and what was guessed. OCR misreads
digits often enough that silently writing a wrong amount or date into
somebody's spending record would be worse than not having the feature.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

#: Services worth recognising by name. The name is filled in only when one of
#: these is named in the picture. An unrecognised service is left for the
#: person to type, rather than guessing which line of the screenshot is the
#: name — an earlier version did guess, and offered "Your plan" as a service.
#:
#: There is deliberately no category here. A screenshot never states one, so
#: mapping Netflix to "Entertainment" would be filling a field the picture did
#: not contain.
#:
#: Each entry is (canonical name, aliases). Aliases exist because a
#: screenshot rarely says the tidy name: Hotstar has been renamed twice, and
#: Tesseract turns "YouTube" into "YouTuhe" often enough to matter.
SERVICE_CATALOGUE: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Netflix", ("netflix", "netflex", "netfix")),
    ("Amazon Prime", ("amazon prime", "prime video", "prime membership")),
    ("JioHotstar", ("jiohotstar", "disney+ hotstar", "disney plus hotstar", "hotstar")),
    ("Disney+", ("disney+", "disney plus")),
    ("SonyLIV", ("sonyliv", "sony liv")),
    ("ZEE5", ("zee5", "zee 5")),
    ("JioCinema", ("jiocinema", "jio cinema")),
    ("YouTube Premium", ("youtube premium", "youtuhe premium", "yt premium")),
    ("Spotify", ("spotify", "spotifv")),
    ("Apple Music", ("apple music",)),
    ("YouTube Music", ("youtube music", "yt music")),
    ("JioSaavn", ("jiosaavn", "jio saavn", "saavn")),
    ("Wynk Music", ("wynk",)),
    ("Gaana", ("gaana",)),
    ("Xbox Game Pass", ("xbox game pass", "game pass", "xbox gamepass")),
    ("PlayStation Plus", ("playstation plus", "ps plus")),
    ("Nintendo Switch Online", ("nintendo switch online", "switch online")),
    ("Google One", ("google one", "google storage")),
    ("iCloud+", ("icloud+", "icloud plus", "icloud storage", "icloud")),
    ("Microsoft 365", ("microsoft 365", "office 365", "ms 365")),
    ("Adobe Creative Cloud", ("creative cloud", "adobe cc", "adobe")),
    ("Notion", ("notion",)),
    ("ChatGPT Plus", ("chatgpt plus", "chatgpt", "openai")),
    ("Claude Pro", ("claude pro", "claude.ai", "anthropic")),
    ("GitHub Copilot", ("github copilot", "copilot")),
    ("Dropbox", ("dropbox",)),
    ("Canva", ("canva",)),
    ("Zoom", ("zoom workplace", "zoom pro", "zoom")),
    ("LinkedIn Premium", ("linkedin premium", "linkedin")),
    ("Coursera", ("coursera",)),
    ("Udemy", ("udemy",)),
    ("Unacademy", ("unacademy",)),
    ("Duolingo", ("duolingo", "super duolingo")),
    ("Skillshare", ("skillshare",)),
)

#: The currency the application stores. ``monthly_cost`` is a bare DECIMAL
#: with no currency column, and every template prints "Rs.", so an amount in
#: any other currency has to be flagged rather than quietly recorded as rupees.
APP_CURRENCY = "INR"

_CURRENCY_SYMBOLS: dict[str, str] = {
    "₹": "INR",  # the rupee sign
    "rs": "INR",
    "inr": "INR",
    "₨": "INR",  # the older Rs ligature
    "$": "USD",
    "usd": "USD",
    "us$": "USD",
    "€": "EUR",
    "eur": "EUR",
    "£": "GBP",
    "gbp": "GBP",
    "¥": "JPY",
    "aed": "AED",
}

#: How each period reads in a sentence. Without this the warning came out as
#: "1,499 per yearly", which is the kind of wording that makes a person trust
#: the number less than they should.
_PERIOD_NOUNS: dict[str, str] = {
    "monthly": "month",
    "yearly": "year",
    "quarterly": "quarter",
    "half-yearly": "six months",
    "weekly": "week",
}

#: How many months one billing period covers. The subscriptions table stores a
#: monthly cost, so an annual price has to be divided before it is comparable
#: with everything else on the dashboard.
_PERIOD_MONTHS: dict[str, Decimal] = {
    "monthly": Decimal(1),
    "yearly": Decimal(12),
    "quarterly": Decimal(3),
    "half-yearly": Decimal(6),
    "weekly": Decimal("0.230137"),  # 7 / 30.4375 days
}

_PERIOD_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "yearly",
        re.compile(
            r"(?:/\s*|per\s+|a\s+|every\s+)(?:year|yr|annum)\b|\byearly\b"
            r"|\bannual(?:ly)?\b|\bp\.\s?a\.|\b12\s*months?\b",
            re.I,
        ),
    ),
    (
        "half-yearly",
        re.compile(
            r"\bhalf[-\s]?year(?:ly)?\b|\bevery\s+6\s+months?\b|\b6\s*months?\b"
            r"|\bsemi[-\s]?annual(?:ly)?\b",
            re.I,
        ),
    ),
    (
        "quarterly",
        re.compile(r"\bquarter(?:ly)?\b|\bevery\s+3\s+months?\b|\b3\s*months?\b", re.I),
    ),
    ("weekly", re.compile(r"(?:/\s*|per\s+|a\s+|every\s+)week\b|\bweekly\b|/\s*wk\b", re.I)),
    ("monthly", re.compile(r"(?:/\s*|per\s+|a\s+|every\s+)(?:month|mo|mth)\b|\bmonthly\b", re.I)),
)

#: Phrases meaning "this date is the next charge". Scored up, because a
#: billing page usually shows the last payment too, and picking that one would
#: put a renewal date in the past on every import.
_FUTURE_DATE_KEYWORDS = (
    "next billing", "next bill", "next payment", "next charge", "next invoice",
    "next renewal", "renews on", "renews", "renewal date", "renewal on",
    "auto-renews", "auto renews", "will be charged", "due on", "due date",
    "expires on", "expires", "expiry", "valid till", "valid until",
    "membership ends", "plan ends", "ends on",
    "will be debited", "will renew", "next due",
)

#: Phrases meaning "this date is in the past". Scored down hard.
_PAST_DATE_KEYWORDS = (
    "last payment", "last billed", "last charged", "paid on", "payment date",
    "purchased on", "purchase date", "started on", "start date", "member since",
    "subscribed on", "ordered on", "invoice date", "billed on", "joined",
    "transaction date", "debited", "date of payment", "charged on",
    "was charged", "has been charged", "payment received", "receipt date",
)

_STATUS_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "Cancelled",
        re.compile(
            r"\bcancell?ed\b|\bcancel(?:lation)?\s+(?:confirmed|complete)"
            r"|\bwill\s+not\s+renew\b|\bauto[-\s]?renew\s+(?:is\s+)?off\b",
            re.I,
        ),
    ),
    (
        "Expired",
        re.compile(
            r"\bexpired\b|\blapsed\b|\bno\s+longer\s+active\b"
            r"|\bpayment\s+failed\b|\bended\b",
            re.I,
        ),
    ),
    (
        "Active",
        re.compile(
            r"\bactive\b|\bcurrent\s+plan\b|\bauto[-\s]?renew\s+(?:is\s+)?on\b", re.I
        ),
    ),
)

_MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "febuary": 2,
    "mar": 3, "march": 3, "apr": 4, "april": 4, "may": 5,
    "jun": 6, "june": 6, "jul": 7, "july": 7, "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9, "oct": 10, "october": 10,
    "nov": 11, "november": 11, "dec": 12, "december": 12,
}

_MONTH_NAMES = "|".join(sorted(_MONTHS, key=len, reverse=True))

#: 15 December 2026, 15th Dec, 2026, 3 Dec 26
_DATE_DMY_TEXT = re.compile(
    rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+({_MONTH_NAMES})\.?,?\s+(\d{{2,4}})\b", re.I
)
#: December 15, 2026, Dec 4 2026
_DATE_MDY_TEXT = re.compile(
    rf"\b({_MONTH_NAMES})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{2,4}})\b", re.I
)
#: 2026-12-15
_DATE_ISO = re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b")
#: 15/12/2026, 15-12-26, 15.12.2026
_DATE_NUMERIC = re.compile(r"\b(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2,4})\b")

#: A money amount written symbol-first, as nearly all of them are.
_AMOUNT_BEFORE = re.compile(
    r"(₹|₨|\$|€|£|¥|Rs\.?|INR|USD|US\$|EUR|GBP|AED)\s*"
    r"([0-9OolI][0-9OolI,. ]{0,12}[0-9OolI]|[0-9OolI])",
    re.I,
)
#: ...and code-last, as bank messages sometimes write it.
_AMOUNT_AFTER = re.compile(
    r"([0-9OolI][0-9OolI,.]{0,12}[0-9OolI]|[0-9OolI])\s*"
    r"(₹|₨|\$|€|£|¥|Rs\.?|INR|USD|EUR|GBP|AED)\b",
    re.I,
)
#: A number written with its billing period but no readable currency:
#: "~119/month", where Tesseract has misread the rupee sign. The period makes
#: it a price; the missing symbol is why it scores "likely", not "certain".
_AMOUNT_PER_PERIOD = re.compile(
    r"(?<![0-9.,])([0-9][0-9,.]{0,12}[0-9]|[0-9])\s*"
    r"(?:/\s*|per\s+|a\s+)(?:month|mo|mth|year|yr|annum|week|wk)\b",
    re.I,
)
#: A bare number sitting next to a word that means "this is the price". Used
#: only when no currency was found at all, and scored low accordingly.
_AMOUNT_LABELLED = re.compile(
    r"\b(?:amount|total|price|cost|charged|payable|debited|paid|plan|bill)\b"
    r"[^0-9\n]{0,20}([0-9][0-9,.]{0,12}[0-9]|[0-9])",
    re.I,
)


@dataclass(frozen=True)
class Field:
    """One detected value, with how much it should be trusted.

    ``confidence`` is a rule-based score, not a probability: it records which
    rule matched, so the review screen can sort solid readings from shaky
    ones. A dictionary hit on a known service name scores high; a number
    picked up only because it sat next to the word "total" scores low.
    """

    value: object | None = None
    confidence: int = 0
    evidence: str = ""

    @property
    def found(self) -> bool:
        return self.value is not None

    @property
    def level(self) -> str:
        """A word for the confidence, for the template to style."""
        if not self.found:
            return "none"
        if self.confidence >= 80:
            return "high"
        if self.confidence >= 55:
            return "medium"
        return "low"


@dataclass
class ScanResult:
    """Everything read from one screenshot."""

    service_name: Field = field(default_factory=Field)
    monthly_cost: Field = field(default_factory=Field)
    currency: Field = field(default_factory=Field)
    period: Field = field(default_factory=Field)
    renewal_date: Field = field(default_factory=Field)
    #: Reported separately from ``fields``: a status is only rarely printed
    #: (a cancellation notice, a failed payment), so counting it would make
    #: every ordinary scan look as though it had missed something.
    payment_status: Field = field(default_factory=Field)
    #: Things the person must check before saving, in plain language.
    warnings: list[str] = field(default_factory=list)
    text: str = ""

    @property
    def fields(self) -> dict[str, Field]:
        return {
            "service_name": self.service_name,
            "monthly_cost": self.monthly_cost,
            "renewal_date": self.renewal_date,
        }

    @property
    def found_count(self) -> int:
        return sum(1 for value in self.fields.values() if value.found)

    @property
    def found_anything(self) -> bool:
        return self.found_count > 0

    @property
    def needs_attention(self) -> bool:
        """True when something was read, but not confidently."""
        return bool(self.warnings) or any(
            value.found and value.confidence < 80 for value in self.fields.values()
        )


def extract(text: str, today: date | None = None) -> ScanResult:
    """Read subscription details out of OCR text.

    Args:
        text: whatever the OCR engine produced, newlines and all.
        today: overridable so "is this date in the past" can be tested on a
            fixed day rather than only on the day the test happens to run.

    Returns:
        A :class:`ScanResult`. Fields that could not be read are left empty
        rather than filled with a guess.
    """
    today = today or date.today()
    cleaned = _normalise(text)
    result = ScanResult(text=cleaned.strip())

    if not cleaned.strip():
        result.warnings.append(
            "No text could be read from that image. A sharper or larger "
            "screenshot usually works better."
        )
        return result

    result.service_name = _find_service(cleaned)
    amount, currency, period = _find_money(cleaned)
    result.currency = currency
    result.period = period
    result.renewal_date = _find_renewal_date(cleaned, result.warnings)
    result.payment_status = _find_status(cleaned)
    result.monthly_cost = _to_monthly(amount, period, result.warnings)

    _add_warnings(result, today)
    return result


# ------------------------------------------------------------------- text


def _normalise(text: str) -> str:
    """Tidy OCR output without changing what it says.

    Compatibility normalisation folds the full-width and ligature characters
    Tesseract sometimes emits; the rest collapses runs of spaces so the
    keyword searches below do not have to allow for them. Newlines are kept,
    because which line a date sits on is evidence about what it means.
    """
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("–", "-").replace("—", "-").replace("−", "-")
    text = re.sub(r"[ \t ]+", " ", text)
    return "\n".join(line.strip() for line in text.splitlines())


def _repair_digits(token: str) -> str:
    """Repair letters that OCR substitutes for digits inside a number.

    Only applied to a token already believed to be a number, and only for the
    unambiguous confusions. A broader table would start "correcting" real text.
    """
    for wrong, right in (("O", "0"), ("o", "0"), ("l", "1"), ("I", "1"), ("|", "1")):
        token = token.replace(wrong, right)
    return token


# ---------------------------------------------------------------- service


def _find_service(text: str) -> Field:
    """Return the service named in the text, if it is one this app knows.

    An unknown service comes back empty, never as a guess. Picking "the line
    that looks most like a name" sounds harmless, but on a real billing page
    it picked headings such as "Your plan" — a confident-looking wrong value
    is worse than an empty field the person can see they need to fill.
    """
    lowered = text.lower()
    best: tuple[int, str, str] | None = None

    for canonical, aliases in SERVICE_CATALOGUE:
        for alias in aliases:
            if alias not in lowered:
                continue
            # A longer alias is the more specific match, so "disney+ hotstar"
            # wins over "hotstar" and "youtube music" over "youtube".
            if best is None or len(alias) > best[0]:
                best = (len(alias), canonical, alias)
            break

    if best is None:
        return Field()
    _, canonical, alias = best
    return Field(canonical, 92, f"found {alias!r} in the text")


# ------------------------------------------------------------------ money


def _find_money(text: str) -> tuple[Field, Field, Field]:
    """Find the price, its currency and its billing period.

    The amount is returned as printed, not converted. Converting to a monthly
    figure happens in :func:`_to_monthly`, so the warning about it can quote
    both numbers.
    """
    candidates: list[tuple[int, Decimal, str, str, str]] = []

    for pattern, symbol_first in ((_AMOUNT_BEFORE, True), (_AMOUNT_AFTER, False)):
        for match in pattern.finditer(text):
            symbol = match.group(1 if symbol_first else 2)
            amount = _parse_amount(match.group(2 if symbol_first else 1))
            if amount is None:
                continue
            currency = _CURRENCY_SYMBOLS.get(symbol.lower().rstrip("."), "")
            if not currency:
                continue
            line = _line_containing(text, match.start())
            # A price stated with its period ("₹649/month") is almost
            # certainly the subscription price, rather than a total paid or a
            # tax line that happens to sit nearby.
            score = 88 if _period_in(line) else 80
            candidates.append((score, amount, currency, line, match.group(0)))

    # Without a currency, a number is only a price if nothing says it is part
    # of a date. "Your plan renews on 3 January" once produced a price of 3.
    dates = _date_spans(text)

    if not candidates:
        for match in _AMOUNT_PER_PERIOD.finditer(text):
            amount = _parse_amount(match.group(1))
            if amount is not None and not _inside(match.span(1), dates):
                line = _line_containing(text, match.start())
                candidates.append((65, amount, "", line, match.group(0)))

    if not candidates:
        for match in _AMOUNT_LABELLED.finditer(text):
            amount = _parse_amount(match.group(1))
            if amount is not None and not _inside(match.span(1), dates):
                line = _line_containing(text, match.start())
                candidates.append((55, amount, "", line, match.group(0)))

    if not candidates:
        return Field(), Field(), _find_period(text, "")

    score, amount, currency, line, evidence = max(candidates, key=lambda item: item[0])
    return (
        Field(amount, score, evidence.strip()),
        Field(currency or None, score if currency else 0, evidence.strip()),
        _find_period(text, line),
    )


def _parse_amount(raw: str) -> Decimal | None:
    """Turn a printed amount into a Decimal, or None if it is not one.

    Decimal throughout, matching ``validators._money``: the column is
    DECIMAL(10,2) and binary floats cannot hold 0.1 exactly, so a total summed
    from floats drifts away from the one MySQL reports.
    """
    token = _repair_digits(raw).replace(" ", "")
    if not any(character.isdigit() for character in token):
        return None

    # Both Indian and Western grouping use commas, and no billing page writes
    # "1,50" for one and a half, so a comma is always a separator here.
    token = token.replace(",", "")
    if token.count(".") > 1:
        # "1.499.00" — the last dot is the decimal point.
        head, _, tail = token.rpartition(".")
        token = head.replace(".", "") + "." + tail

    try:
        amount = Decimal(token)
    except (InvalidOperation, ValueError):
        return None

    if not amount.is_finite() or amount <= 0 or amount > Decimal("1000000"):
        return None
    # More than two decimal places is a misread, not a price.
    if amount.as_tuple().exponent < -2:
        return None
    return amount


def _find_period(text: str, price_line: str) -> Field:
    """Work out the billing period, preferring the price's own line."""
    for source, score in ((price_line, 88), (text, 78)):
        name = _period_in(source)
        if name:
            return Field(name, score, _snippet(source))
    # Not shown, so not reported. Assuming "monthly" here used to make an
    # annual price look like a monthly one with nothing to say so.
    return Field()


def _period_in(source: str) -> str | None:
    for name, pattern in _PERIOD_PATTERNS:
        if pattern.search(source):
            return name
    return None


def _to_monthly(amount: Field, period: Field, warnings: list[str]) -> Field:
    """Convert a price for any period into the monthly cost the table stores."""
    if not amount.found:
        return Field()

    printed: Decimal = amount.value  # type: ignore[assignment]

    if not period.found:
        # The price is in the picture, so it is entered — exactly as printed,
        # with no conversion, because the period that would justify one is
        # not. It is marked less certain, since nothing confirms it is a
        # monthly figure, and _add_warnings says so.
        return Field(printed, min(amount.confidence, 70), amount.evidence)

    months = _PERIOD_MONTHS.get(str(period.value), Decimal(1))
    if months == 1:
        return Field(printed, amount.confidence, amount.evidence)

    monthly = (printed / months).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    noun = _PERIOD_NOUNS.get(str(period.value), str(period.value))
    warnings.append(
        f"The price reads as {printed:,} per {noun}, so the monthly cost is "
        f"{monthly:,}. Change it if that is wrong."
    )
    # Converted, so one step further removed from what was printed.
    return Field(monthly, max(amount.confidence - 10, 10), amount.evidence)


# ------------------------------------------------------------------- date


def _find_renewal_date(text: str, warnings: list[str]) -> Field:
    """Find the renewal date, but only where the picture says which it is.

    A billing page usually shows several dates — when you joined, when you
    last paid, when you next pay. Only a date the picture itself labels as
    the next charge ("next billing date", "renews on", "due on", "expires")
    is filled in.

    A past payment date is never offered as a renewal date, and neither is an
    unlabelled one: filling either in would be guessing what the date means.
    Both are named in a warning instead, so the person can see the date and
    decide for themselves.
    """
    labelled: list[tuple[bool, date, str]] = []
    past: list[date] = []
    unlabelled: list[date] = []

    for parsed, position, evidence, ambiguous in _date_candidates(text):
        line = _line_containing(text, position).lower()
        before = text[max(0, position - 70) : position].lower()
        context = f"{before} {line}"

        # Future phrases are checked first: "you will be charged on" is a
        # next-payment phrase that also contains the past phrase "charged on".
        if any(keyword in context for keyword in _FUTURE_DATE_KEYWORDS):
            labelled.append((ambiguous, parsed, evidence))
        elif any(keyword in context for keyword in _PAST_DATE_KEYWORDS):
            past.append(parsed)
        else:
            unlabelled.append(parsed)

    if labelled:
        # An unambiguous reading beats an ambiguous one; between equals, the
        # later date, which of two "next" dates is the one still to come.
        ambiguous, parsed, evidence = max(labelled, key=lambda item: (not item[0], item[1]))
        if ambiguous:
            warnings.append(
                f"{evidence} could be read day-first or month-first. It was read "
                f"day-first, as {parsed:%d %B %Y}; change it if that is wrong."
            )
            return Field(parsed, 67, evidence)
        return Field(parsed, 92, evidence)

    if unlabelled:
        warnings.append(
            f"The picture shows {_list_dates(unlabelled)}, but nothing says it is "
            "the renewal date, so the renewal date was left empty. Enter it if it is."
        )
    elif past:
        warnings.append(
            f"The only date in the picture is a past payment "
            f"({_list_dates(past)}), not the next renewal, so the renewal date "
            "was left empty."
        )
    else:
        warnings.append("No renewal date is shown in the picture, so please pick one.")
    return Field()


def _list_dates(dates: list[date]) -> str:
    return ", ".join(f"{value:%d %b %Y}" for value in sorted(set(dates)))


def _date_candidates(text: str):
    """Yield every date in the text as (date, position, evidence, ambiguous)."""
    for match in _DATE_ISO.finditer(text):
        year, month, day = (int(group) for group in match.groups())
        parsed = _safe_date(year, month, day)
        if parsed:
            yield parsed, match.start(), match.group(0), False

    for match in _DATE_DMY_TEXT.finditer(text):
        day, month_name, year = match.groups()
        parsed = _safe_date(_expand_year(year), _MONTHS[month_name.lower()], int(day))
        if parsed:
            yield parsed, match.start(), match.group(0), False

    for match in _DATE_MDY_TEXT.finditer(text):
        month_name, day, year = match.groups()
        parsed = _safe_date(_expand_year(year), _MONTHS[month_name.lower()], int(day))
        if parsed:
            yield parsed, match.start(), match.group(0), False

    for match in _DATE_NUMERIC.finditer(text):
        first, second = int(match.group(1)), int(match.group(2))
        year = _expand_year(match.group(3))
        # Day first, which is how dates are written in India and on most
        # non-US billing pages. When both numbers could be a month, the
        # reading is genuinely ambiguous and is flagged as such.
        ambiguous = first <= 12 and second <= 12 and first != second
        parsed = _safe_date(year, second, first)
        if parsed is None:
            parsed = _safe_date(year, first, second)  # month first
            ambiguous = False
        if parsed:
            yield parsed, match.start(), match.group(0), ambiguous


def _date_spans(text: str) -> list[tuple[int, int]]:
    """Where every date-shaped piece of text is, valid or not."""
    patterns = (_DATE_ISO, _DATE_DMY_TEXT, _DATE_MDY_TEXT, _DATE_NUMERIC)
    return [match.span() for pattern in patterns for match in pattern.finditer(text)]


def _inside(span: tuple[int, int], spans: list[tuple[int, int]]) -> bool:
    start, end = span
    return any(start < other_end and other_start < end for other_start, other_end in spans)


def _expand_year(raw: str) -> int:
    """Expand a two-digit year. 26 means 2026, not 1926."""
    value = int(raw)
    return 2000 + value if value < 100 else value


def _safe_date(year: int, month: int, day: int) -> date | None:
    if not 2000 <= year <= 2100:
        return None
    try:
        return date(year, month, day)
    except ValueError:
        return None


# ----------------------------------------------------------------- status


def _find_status(text: str) -> Field:
    """Read the subscription's state, if the screenshot says it.

    Order matters: a cancellation notice usually contains the word "active"
    as well ("active until 3 Dec"), so cancelled is tested first.
    """
    for status, pattern in _STATUS_PATTERNS:
        match = pattern.search(text)
        if match:
            return Field(status, 82 if status != "Active" else 70, match.group(0))
    # Not found, rather than assumed Active. The form still defaults to
    # Active; counting an assumption as a detection would overstate how much
    # the scan actually read, and did hide the "nothing found" case entirely.
    return Field()


# --------------------------------------------------------------- warnings


def _add_warnings(result: ScanResult, today: date) -> None:
    """Spell out everything the person should check before saving."""
    currency = result.currency.value
    if currency and currency != APP_CURRENCY:
        result.warnings.append(
            f"The amount is in {currency}, but this app records costs in "
            "rupees. Convert it before saving, or the totals will be wrong."
        )

    if result.renewal_date.found:
        renewal: date = result.renewal_date.value  # type: ignore[assignment]
        if renewal < today:
            result.warnings.append(
                f"{renewal:%d %b %Y} has already passed, so it may be the "
                "last payment rather than the next one."
            )
        elif (renewal - today).days > 400:
            result.warnings.append(
                f"{renewal:%d %b %Y} is more than a year away, which is "
                "unusual for a renewal date."
            )

    if result.monthly_cost.found and not result.currency.found:
        result.warnings.append(
            "No currency symbol could be read beside the price (OCR often "
            "misreads ₹), so check that it is in rupees."
        )

    if not result.monthly_cost.found:
        result.warnings.append("No price is shown in the picture, so please type the monthly cost.")
    elif not result.period.found:
        result.warnings.append(
            "The picture does not say how often this price is charged, so it "
            "was entered exactly as printed. If it is not a monthly price, "
            "change it."
        )

    if not result.service_name.found:
        result.warnings.append(
            "No service this app recognises is named in the picture, so the "
            "service name was left for you to type."
        )


# ------------------------------------------------------------------ utils


def _line_containing(text: str, position: int) -> str:
    start = text.rfind("\n", 0, position) + 1
    end = text.find("\n", position)
    return text[start : end if end != -1 else len(text)]


def _snippet(source: str, limit: int = 60) -> str:
    collapsed = " ".join(source.split())
    return collapsed[:limit] + ("…" if len(collapsed) > limit else "")
