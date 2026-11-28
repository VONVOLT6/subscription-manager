"""Small shared pieces used by views and templates."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from functools import wraps

from flask import flash, redirect, session, url_for


def login_required(view: Callable) -> Callable:
    """Send anonymous visitors to the sign-in page."""

    @wraps(view)
    def wrapped_view(*args, **kwargs):
        if "user_id" not in session:
            flash("Please sign in first.", "warning")
            return redirect(url_for("main.login"))
        return view(*args, **kwargs)

    return wrapped_view


def inr(value) -> str:
    """Format an amount as Indian rupees, with Indian digit grouping.

    ``1234567.5`` becomes ``₹12,34,567.50``: the last three digits, then pairs,
    which is how a rupee amount is written in India (lakh and crore), unlike
    the Western 1,234,567.

    Nothing is rounded to the rupee. Paise are always shown when there are
    any (₹1,675.60 stays ₹1,675.60), and left off only when there are none, so
    ₹649 reads as ₹649 rather than ₹649.00. The only rounding is to the paisa,
    for a figure the app works out itself, such as an average.
    """
    try:
        amount = Decimal(str(value if value is not None else 0))
    except (InvalidOperation, ValueError):
        return "₹0"
    if not amount.is_finite():
        return "₹0"
    sign = "-" if amount < 0 else ""
    amount = abs(amount).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if amount == 0:
        sign = ""
    whole, _, paise = f"{amount:.2f}".partition(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        pairs = []
        while len(head) > 2:
            pairs.insert(0, head[-2:])
            head = head[:-2]
        if head:
            pairs.insert(0, head)
        whole = ",".join(pairs + [tail])
    return f"{sign}₹{whole}.{paise}" if paise != "00" else f"{sign}₹{whole}"


def service_hue(name: str | None) -> int:
    """A stable colour (a hue, 0-359) for a service's letter badge.

    The same name always gets the same colour, so Netflix looks like Netflix
    on every page, without storing anything or shipping logos.
    """
    text = (name or "").strip().lower()
    total = 0
    for character in text:
        total = (total * 31 + ord(character)) % 3607
    return (total * 47) % 360


def renewal_months(rows, today: date, count: int = 6) -> list[tuple[str, Decimal]]:
    """Every month in the renewal chart, with a total for each, zero included.

    The query only returns months that have renewals, so a quiet month would
    simply vanish and "the next six months" would show four columns. This
    lays out all ``count`` months from the current one and fills in totals.

    Args:
        rows: dicts with ``year``, ``month`` and ``total``.
        today: the month to start from.
    """
    totals: dict[tuple[int, int], Decimal] = {}
    for row in rows:
        year, month = row.get("year"), row.get("month")
        if year is not None and month is not None:
            totals[(int(year), int(month))] = Decimal(str(row.get("total") or 0))

    months = []
    year, month = today.year, today.month
    for _ in range(count):
        label = date(year, month, 1).strftime("%b")
        months.append((label, totals.get((year, month), Decimal("0"))))
        month += 1
        if month > 12:
            year, month = year + 1, 1
    return months


def days_until(value: date | datetime | None, today: date | None = None) -> int | None:
    """Days from today until a renewal date.

    Negative once the date has passed, which is what drives the "overdue"
    badge. Returns None for a missing date so a template can distinguish
    "no renewal set" from "renews today".

    Args:
        value: the renewal date.
        today: overridable so the behaviour can be tested on a fixed date
            rather than only on the day the test happens to run.
    """
    if value is None:
        return None
    if isinstance(value, datetime):
        value = value.date()
    return (value - (today or date.today())).days
