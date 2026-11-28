"""Scanning several screenshots at once.

Someone setting the app up for the first time has every subscription to
enter, so the scan page accepts a handful of images in one go and shows them
on one review page, one card per screenshot.

The rules are the single scan's rules, applied per card:

* Only what is in the picture is filled in. Category and status are left on
  "Choose", exactly as for one image.
* Nothing is saved until the person saves, and then every ticked card is
  saved together or not at all. Saving half a batch would turn "fix the one
  bad card and press save again" into duplicates of all the good ones.
* The images and the OCR text are never stored.

That last rule is why each card carries a *review payload*: what the scan
found, how sure it was and where it saw it, as a small JSON hidden field. If
saving fails validation the page is shown again, and the only place that
information still exists is the form that was just posted. It is display
only: the values that get saved always come from the editable inputs, so a
tampered payload can change what its own page shows and nothing else.

This module is pure (no Flask, no database) so all of it is unit-tested.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from .extract import ScanResult

#: The most images one upload may carry. Twenty covers everything most people
#: pay for in one pass; reading them takes a few seconds, four at a time.
MAX_BATCH = 20

#: The total size of one batch upload. Each image is still held to the single
#: upload limit; this caps the request as a whole. Twenty screenshots are
#: rarely 20 MB together, but phone photos of a screen run to several MB each.
MAX_BATCH_BYTES = 50 * 1024 * 1024

#: The fields a card edits, as named in the single add form.
FORM_FIELDS = ("service_name", "category_id", "monthly_cost", "renewal_date", "payment_status", "notes")

_LEVEL_WORDS = {"high": "certain", "medium": "likely", "low": "a guess"}
_LABELS = {
    "service_name": "Service name",
    "monthly_cost": "Monthly cost",
    "renewal_date": "Renewal date",
    "payment_status": "Payment status",
}


@dataclass
class Card:
    """One screenshot on the review page."""

    index: int
    filename: str
    scan_id: int | None = None
    #: Why this image could not be used at all, if it could not.
    rejected: str | None = None
    #: What the review panel shows; see ``review_of``.
    review: dict = field(default_factory=dict)
    #: The editable values, keyed like the add form.
    values: dict = field(default_factory=dict)
    include: bool = True
    errors: list[str] = field(default_factory=list)
    #: Raw OCR text, only on the first render, for a card that found nothing.
    text: str = ""
    #: True when the card came back in a posted review form. Such a card is
    #: always shown as a card again, whatever its review payload says: the
    #: payload is display-only, and a lost payload must not make a card (and
    #: the error on it) disappear.
    posted: bool = False

    @property
    def usable(self) -> bool:
        """Whether this card has fields to review and save."""
        if self.rejected is not None:
            return False
        return self.posted or bool(self.review.get("found_count"))

    def field_name(self, name: str) -> str:
        return field_name(self.index, name)


def field_name(index: int, name: str) -> str:
    """The form input name for one field of one card."""
    return f"item-{index}-{name}"


def display_name(filename: str | None, index: int) -> str:
    """A file name fit to show: the base name only, and not too long.

    The browser chooses this string, so it is treated as untrusted text. The
    template escapes it; this just stops a 300-character name or a full
    client-side path from swamping the card.
    """
    name = (filename or "").replace("\\", "/").rsplit("/", 1)[-1].strip()
    if not name:
        return f"Image {index + 1}"
    return name if len(name) <= 60 else name[:57] + "..."


def review_of(result: ScanResult) -> dict:
    """What the review panel shows for one scan, as plain data.

    The same shape whether it is built from a fresh ``ScanResult`` or read
    back from a posted payload, so one template renders both.
    """
    rows = []
    for name, found in result.fields.items():
        rows.append(_row(name, found.value if found.found else None, found.level, found.evidence))
    status = result.payment_status
    if status.found:
        # Shown only when the picture says so; silence is not "Active".
        rows.append(_row("payment_status", status.value, status.level, status.evidence))
    return {
        "rows": rows,
        "found_count": result.found_count,
        "total": len(result.fields),
        "needs_attention": result.needs_attention,
        "warnings": list(result.warnings),
    }


def _row(name: str, value: Any, level: str, evidence: str) -> dict:
    if value is None:
        shown = None
    elif hasattr(value, "strftime"):
        shown = value.strftime("%d %b %Y")
    else:
        shown = str(value)
    return {
        "label": _LABELS.get(name, name),
        "value": shown,
        "level": level if value is not None else "none",
        "level_word": _LEVEL_WORDS.get(level, ""),
        "evidence": evidence or "",
    }


def form_values(result: ScanResult) -> dict:
    """The editable fields for a fresh card: only what the picture held."""
    return {
        "service_name": result.service_name.value or "",
        "category_id": None,
        "monthly_cost": result.monthly_cost.value or "",
        "renewal_date": result.renewal_date.value.isoformat() if result.renewal_date.found else "",
        "payment_status": result.payment_status.value or "",
        "notes": "",
    }


def encode_review(review: dict) -> str:
    return json.dumps(review, separators=(",", ":"), ensure_ascii=False)


def decode_review(raw: str | None) -> dict:
    """Read a posted review payload, tolerating anything.

    A payload that is missing, malformed or the wrong shape gives an empty
    review rather than an error: it only ever affects what is displayed.
    """
    try:
        data = json.loads(raw or "")
    except (TypeError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    rows = [
        {
            "label": str(row.get("label", ""))[:40],
            "value": None if row.get("value") is None else str(row.get("value"))[:100],
            "level": row.get("level") if row.get("level") in ("high", "medium", "low", "none") else "none",
            "level_word": str(row.get("level_word", ""))[:20],
            "evidence": str(row.get("evidence", ""))[:200],
        }
        for row in data.get("rows", [])[:6]
        if isinstance(row, dict)
    ]
    warnings = [str(w)[:400] for w in data.get("warnings", [])[:10]]
    found = data.get("found_count")
    total = data.get("total")
    return {
        "rows": rows,
        "found_count": found if isinstance(found, int) else 0,
        "total": total if isinstance(total, int) else 0,
        "needs_attention": bool(data.get("needs_attention")),
        "warnings": warnings,
    }


def card_form(form: Mapping[str, Any], index: int) -> dict:
    """One card's fields, renamed to what ``validate_subscription`` expects."""
    return {name: form.get(field_name(index, name), "") for name in FORM_FIELDS}


def posted_indices(form: Any) -> list[int]:
    """Every card index the review page posted, in order, without repeats.

    Reads the ``cards`` list rather than trusting the page to number cards
    contiguously, and drops anything that is not a small non-negative number.
    """
    seen: list[int] = []
    for raw in form.getlist("cards"):
        text = str(raw).strip()
        if text.isdigit():
            index = int(text)
            if index < MAX_BATCH and index not in seen:
                seen.append(index)
    return seen


def scan_id_of(form: Mapping[str, Any], index: int) -> int | None:
    raw = str(form.get(field_name(index, "scan_id"), "")).strip()
    return int(raw) if raw.isdigit() else None
