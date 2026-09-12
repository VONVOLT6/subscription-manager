"""Small shared pieces used by views and templates."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime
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
