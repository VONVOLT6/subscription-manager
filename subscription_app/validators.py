"""Form validation.

Kept out of the view functions so the rules can be tested without a request
context or a database, and so the same rule is not written twice in the add and
edit paths.

Each validator returns ``(value, errors)``. A caller that gets a non-empty
error list re-renders the form with the values the user typed still in place,
rather than discarding their work.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

#: Anything the ``payment_status`` ENUM accepts. A value outside this list
#: would be rejected by MySQL as a 500 rather than a form error.
PAYMENT_STATUSES = ("Active", "Expired", "Cancelled")

MAX_SERVICE_NAME = 100
MAX_NOTES = 255
MAX_MONTHLY_COST = Decimal("1000000")
MIN_PASSWORD_LENGTH = 8

_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[a-zA-Z]{2,}$")
_USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9._-]{3,50}$")


def validate_registration(username: str, email: str, password: str) -> tuple[dict, list[str]]:
    """Check the sign-up form."""
    username = (username or "").strip()
    email = (email or "").strip().lower()
    errors: list[str] = []

    if not _USERNAME_PATTERN.match(username):
        errors.append(
            "Username must be 3 to 50 characters, using only letters, numbers, "
            "dot, dash and underscore."
        )
    if not _EMAIL_PATTERN.match(email):
        errors.append("Enter a valid email address.")
    if len(password or "") < MIN_PASSWORD_LENGTH:
        errors.append(f"Password must be at least {MIN_PASSWORD_LENGTH} characters.")

    return {"username": username, "email": email}, errors


def validate_subscription(form: Any) -> tuple[dict, list[str]]:
    """Check the add and edit subscription form.

    Every field the database constrains is checked here first, so a bad value
    produces a message next to the field instead of an integrity error the user
    cannot act on.
    """
    errors: list[str] = []

    service_name = (form.get("service_name") or "").strip()
    if not service_name:
        errors.append("Enter the service name.")
    elif len(service_name) > MAX_SERVICE_NAME:
        errors.append(f"Service name must be {MAX_SERVICE_NAME} characters or fewer.")

    category_id, category_error = _positive_int(form.get("category_id"), "category")
    if category_error:
        errors.append(category_error)

    monthly_cost, cost_error = _money(form.get("monthly_cost"))
    if cost_error:
        errors.append(cost_error)

    renewal_date, date_error = _date(form.get("renewal_date"))
    if date_error:
        errors.append(date_error)

    payment_status = form.get("payment_status") or ""
    if payment_status not in PAYMENT_STATUSES:
        errors.append(f"Status must be one of: {', '.join(PAYMENT_STATUSES)}.")

    notes = (form.get("notes") or "").strip()
    if len(notes) > MAX_NOTES:
        errors.append(f"Notes must be {MAX_NOTES} characters or fewer.")

    cleaned = {
        "service_name": service_name,
        "category_id": category_id,
        "monthly_cost": monthly_cost,
        "renewal_date": renewal_date,
        "payment_status": payment_status,
        "notes": notes,
    }
    return cleaned, errors


def _positive_int(raw: Any, field: str) -> tuple[int | None, str | None]:
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return None, f"Choose a {field}."
    if value <= 0:
        return None, f"Choose a valid {field}."
    return value, None


def _money(raw: Any) -> tuple[Decimal | None, str | None]:
    """Parse a monetary amount.

    ``Decimal`` rather than ``float``: the column is DECIMAL(10,2), and binary
    floating point cannot represent 0.1 exactly, so costs accumulated with
    floats drift from the total the database reports.
    """
    if raw in (None, ""):
        return None, "Enter the monthly cost."
    try:
        value = Decimal(str(raw).strip())
    except (InvalidOperation, ValueError):
        return None, "Monthly cost must be a number."

    if value.is_nan() or value.is_infinite():
        return None, "Monthly cost must be a number."
    if value < 0:
        return None, "Monthly cost cannot be negative."
    if value > MAX_MONTHLY_COST:
        return None, f"Monthly cost must be {MAX_MONTHLY_COST:,} or less."
    if value.as_tuple().exponent < -2:
        return None, "Monthly cost can have at most 2 decimal places."

    return value, None


def _date(raw: Any) -> tuple[date | None, str | None]:
    if not raw:
        return None, "Choose a renewal date."
    try:
        return datetime.strptime(str(raw), "%Y-%m-%d").date(), None
    except ValueError:
        return None, "Renewal date must be a valid date."
