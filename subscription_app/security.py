"""CSRF protection.

Every state-changing form in the app carries a token that a third-party site
cannot read. Without it, a page on another domain can make a logged-in user's
browser POST to ``/subscriptions/1/delete`` simply by submitting a hidden form
at them, and the session cookie rides along.

Flask-WTF does this and more, but pulling in a dependency for one token is more
than this application needs — the whole mechanism is forty lines.
"""

from __future__ import annotations

import hmac
import secrets
from collections.abc import Callable
from functools import wraps

from flask import abort, current_app, request, session

SESSION_KEY = "_csrf_token"

#: Requests that cannot change state do not need a token.
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})


def generate_token() -> str:
    """Return this session's CSRF token, creating one on first use.

    The token is per-session rather than per-form: a new token on every render
    breaks the back button and multiple tabs, for no meaningful gain against
    the attack this defends against.
    """
    token = session.get(SESSION_KEY)
    if not token:
        token = secrets.token_urlsafe(32)
        session[SESSION_KEY] = token
    return token


def is_valid(submitted: str | None) -> bool:
    """Check a submitted token against the session's.

    Uses :func:`hmac.compare_digest` rather than ``==`` so the comparison takes
    the same time whatever the input, which keeps the check from leaking the
    token one character at a time.
    """
    expected = session.get(SESSION_KEY)
    if not expected or not submitted:
        return False
    return hmac.compare_digest(expected, submitted)


def csrf_protect() -> None:
    """Reject unsafe requests without a valid token.

    Registered as a ``before_request`` hook so protection is on by default and
    a new form cannot forget it — the opposite of opting each route in.
    """
    if request.method in SAFE_METHODS:
        return

    view = current_app.view_functions.get(request.endpoint or "")
    if view is not None and getattr(view, "_csrf_exempt", False):
        return

    submitted = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token")
    if not is_valid(submitted):
        abort(400, description="The form has expired. Go back and try again.")


def exempt(view: Callable) -> Callable:
    """Mark a view as not needing a CSRF token.

    Only for endpoints that are genuinely stateless, such as a health probe
    called by a monitoring system that holds no session.
    """

    @wraps(view)
    def wrapped(*args, **kwargs):
        return view(*args, **kwargs)

    wrapped._csrf_exempt = True  # noqa: SLF001 - read back by csrf_protect
    return wrapped
