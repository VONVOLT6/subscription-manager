"""Tests for the screenshot scanning views.

The OCR engine is stubbed throughout. What these tests are about is the path
around it: that a bad upload is refused, that a missing Tesseract produces an
explanation rather than a traceback, that the detected values reach the form
as editable fields, and — the one that matters most — that nothing is written
to the subscriptions table until the person presses save.

``tests/test_ocr.py`` covers the engine itself against a real image.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from io import BytesIO

import pytest
from PIL import Image

from subscription_app import ocr
from tests.conftest import csrf_token_for

CATEGORIES = [
    {"category_id": 1, "category_name": "Entertainment"},
    {"category_id": 2, "category_name": "Music"},
    {"category_id": 3, "category_name": "Productivity"},
]

NETFLIX_TEXT = (
    "Netflix\n"
    "Premium  4 screens  ₹649/month\n"
    "Next billing date: 15 December 2026\n"
)


def png(width: int = 600, height: int = 400) -> bytes:
    buffer = BytesIO()
    Image.new("RGB", (width, height), "white").save(buffer, format="PNG")
    return buffer.getvalue()


@pytest.fixture
def ocr_ready(monkeypatch):
    """Pretend Tesseract is installed and reads a Netflix billing page."""
    monkeypatch.setattr(ocr, "engine_status", lambda _="": (True, "Tesseract 5.4 (test)"))
    monkeypatch.setattr(ocr, "image_to_text", lambda *a, **k: NETFLIX_TEXT)


@pytest.fixture
def ocr_missing(monkeypatch):
    monkeypatch.setattr(
        ocr, "engine_status", lambda _="": (False, "Tesseract is not installed, so screenshot scanning is off.")
    )


def post_image(client, data: bytes = None, filename: str = "shot.png", **extra):
    token = csrf_token_for(client)
    payload = {"csrf_token": token, **extra}
    if data is not None:
        payload["screenshot"] = (BytesIO(data), filename)
    return client.post(
        "/subscriptions/scan", data=payload, content_type="multipart/form-data"
    )


class TestAccess:
    def test_requires_a_signed_in_user(self, client):
        response = client.get("/subscriptions/scan")
        assert response.status_code == 302
        assert "/login" in response.headers["Location"]

    def test_upload_without_a_csrf_token_is_refused(self, auth_client, ocr_ready):
        response = auth_client.post(
            "/subscriptions/scan",
            data={"screenshot": (BytesIO(png()), "shot.png")},
            content_type="multipart/form-data",
        )
        assert response.status_code == 400


class TestUploadPage:
    def test_shows_the_form_when_ocr_is_available(self, auth_client, ocr_ready):
        page = auth_client.get("/subscriptions/scan").get_data(as_text=True)
        assert 'type="file"' in page
        # The tips panel was removed on request; "what happens next" lives in
        # the info button beside the title instead.
        assert "What works best" not in page
        assert 'class="info-btn"' in page
        assert "What happens next" in page
        # The privacy promise is part of the feature, so it is pinned here.
        assert "never saved" in page  # the privacy promise, wrapped in the HTML

    def test_explains_how_to_fix_a_missing_tesseract(self, auth_client, ocr_missing):
        page = auth_client.get("/subscriptions/scan").get_data(as_text=True)
        assert "not set up" in page
        assert "winget install" in page
        # ...and points at the path that still works.
        assert "/subscriptions/add" in page

    def test_uploading_while_tesseract_is_missing_is_a_503(self, auth_client, ocr_missing):
        response = post_image(auth_client, png())
        assert response.status_code == 503


class TestBadUploads:
    def test_no_file_chosen(self, auth_client, ocr_ready):
        response = post_image(auth_client)
        assert response.status_code == 400
        assert "Choose an image" in response.get_data(as_text=True)

    def test_a_file_that_is_not_an_image(self, auth_client, ocr_ready):
        response = post_image(auth_client, b"not an image at all", "shot.png")
        assert response.status_code == 400
        assert "not an image" in response.get_data(as_text=True)

    def test_nothing_is_written_when_the_upload_is_refused(
        self, auth_client, ocr_ready, fake_db
    ):
        post_image(auth_client, b"still not an image")
        assert fake_db.queries_containing("INSERT INTO scan_imports") == []


class TestReviewStep:
    def test_renders_the_form_with_the_detected_values(
        self, auth_client, ocr_ready, fake_db
    ):
        fake_db.queue([], [], CATEGORIES)  # the insert, no earlier import, categories
        page = post_image(auth_client, png()).get_data(as_text=True)

        assert 'value="Netflix"' in page
        assert 'value="649"' in page
        assert 'value="2026-12-15"' in page

    def test_selects_nothing_the_picture_did_not_say(
        self, auth_client, ocr_ready, fake_db
    ):
        """Category and status are not in the sample picture, so neither may
        arrive pre-selected — only the empty "Choose" placeholders.

        (This replaces an earlier assertion that a category *was* selected,
        written with an `or` that meant it could never fail.)
        """
        fake_db.queue([], [], CATEGORIES)
        page = post_image(auth_client, png()).get_data(as_text=True)

        selected = re.findall(r'<option value="([^"]*)"\s*(?:disabled\s+)?selected', page)
        assert selected == ["", ""], f"pre-selected options: {selected}"
        assert "Choose a category" in page
        assert "Choose a status" in page

    def test_selects_a_status_the_picture_does_state(
        self, auth_client, monkeypatch, fake_db
    ):
        monkeypatch.setattr(ocr, "engine_status", lambda _="": (True, "Tesseract (test)"))
        monkeypatch.setattr(
            ocr,
            "image_to_text",
            lambda *a, **k: "Your Netflix membership is cancelled.\n₹649/month",
        )
        fake_db.queue([], [], CATEGORIES)
        page = post_image(auth_client, png()).get_data(as_text=True)

        selected = re.findall(r'<option value="([^"]*)"\s*(?:disabled\s+)?selected', page)
        assert "Cancelled" in selected
        assert "Choose a status" not in page

    def test_a_manual_add_keeps_its_ordinary_defaults(self, auth_client, fake_db):
        # The placeholders are for scans. A blank add form is the person's own
        # input from the start, so it is left exactly as it was.
        fake_db.queue(CATEGORIES)
        page = auth_client.get("/subscriptions/add").get_data(as_text=True)
        assert "Choose a category" not in page
        assert "Choose a status" not in page

    def test_posts_into_the_ordinary_add_route(self, auth_client, ocr_ready, fake_db):
        """The review form must not post back to /scan.

        Posting to itself would re-render the upload page, because the second
        request carries no image — the bug this assertion exists to catch.
        """
        fake_db.queue([], [], CATEGORIES)
        page = post_image(auth_client, png()).get_data(as_text=True)
        assert 'action="/subscriptions/add"' in page

    def test_carries_the_scan_id_as_a_hidden_field(self, auth_client, ocr_ready, fake_db):
        fake_db.queue([], [], CATEGORIES)
        page = post_image(auth_client, png()).get_data(as_text=True)
        assert 'name="scan_id"' in page

    def test_shows_the_confidence_and_the_evidence(self, auth_client, ocr_ready, fake_db):
        fake_db.queue([], [], CATEGORIES)
        page = post_image(auth_client, png()).get_data(as_text=True)
        assert "What the scan found" in page
        assert "certain" in page
        assert "Show the text read from the image" in page

    def test_saves_nothing_to_subscriptions_yet(self, auth_client, ocr_ready, fake_db):
        """The core safety property of the whole feature.

        OCR gets a digit wrong often enough that an automatic insert would
        quietly corrupt someone's spending record. Scanning may only ever
        produce a filled-in form.
        """
        fake_db.queue([], [], CATEGORIES)
        post_image(auth_client, png())
        assert fake_db.queries_containing("INSERT INTO subscriptions") == []
        assert fake_db.queries_containing("INSERT INTO payments") == []

    def test_records_what_was_detected(self, auth_client, ocr_ready, fake_db):
        fake_db.queue([], [], CATEGORIES)
        post_image(auth_client, png())

        inserts = fake_db.queries_containing("INSERT INTO scan_imports")
        assert len(inserts) == 1
        _, params = inserts[0]
        assert params[0] == 1  # the signed-in user
        assert len(params[1]) == 64  # the sha256 of the image
        assert params[3] == "Netflix"
        assert params[7] == date(2026, 12, 15)

    def test_warns_when_the_same_image_was_imported_before(
        self, auth_client, ocr_ready, fake_db
    ):
        fake_db.queue(
            [],
            [{"service_name": "Netflix", "created_at": datetime(2026, 11, 1, 9, 0)}],
            CATEGORIES,
        )
        page = post_image(auth_client, png()).get_data(as_text=True)
        assert "scanned this same image before" in page


class TestNothingFound:
    def test_shows_the_raw_text_so_the_cause_is_visible(
        self, auth_client, monkeypatch, fake_db
    ):
        monkeypatch.setattr(ocr, "engine_status", lambda _="": (True, "Tesseract (test)"))
        monkeypatch.setattr(ocr, "image_to_text", lambda *a, **k: "~~ |,.' noise ''")
        fake_db.queue([])

        page = post_image(auth_client, png()).get_data(as_text=True)
        assert "Nothing recognisable was found" in page
        assert "noise" in page
        assert "Add it by hand" in page

    def test_the_attempt_is_still_recorded(self, auth_client, monkeypatch, fake_db):
        # A failed detection is the most useful kind to count, so the row is
        # written before the user has confirmed anything.
        monkeypatch.setattr(ocr, "engine_status", lambda _="": (True, "Tesseract (test)"))
        monkeypatch.setattr(ocr, "image_to_text", lambda *a, **k: "~~ noise ~~")
        fake_db.queue([])

        post_image(auth_client, png())
        assert len(fake_db.queries_containing("INSERT INTO scan_imports")) == 1


class TestLinkingOnSave:
    def _save(self, client, fake_db, **extra):
        token = csrf_token_for(client)
        return client.post(
            "/subscriptions/add",
            data={
                "csrf_token": token,
                "service_name": "Netflix",
                "category_id": "1",
                "monthly_cost": "649",
                "renewal_date": "2026-12-15",
                "payment_status": "Active",
                "notes": "",
                **extra,
            },
        )

    def test_saving_a_scanned_form_links_the_scan(self, auth_client, fake_db):
        response = self._save(auth_client, fake_db, scan_id="7")
        assert response.status_code == 302

        updates = fake_db.queries_containing("UPDATE scan_imports")
        assert len(updates) == 1
        _, params = updates[0]
        # (subscription_id, scan_id, user_id) - the user id is what stops a
        # forged scan_id relabelling somebody else's scan.
        assert params[1] == 7
        assert params[2] == 1

    def test_saving_by_hand_touches_no_scan(self, auth_client, fake_db):
        self._save(auth_client, fake_db)
        assert fake_db.queries_containing("UPDATE scan_imports") == []

    def test_a_junk_scan_id_is_ignored(self, auth_client, fake_db):
        self._save(auth_client, fake_db, scan_id="not-a-number")
        assert fake_db.queries_containing("UPDATE scan_imports") == []

    def test_the_scan_id_survives_a_validation_error(self, auth_client, fake_db):
        # Otherwise a corrected save would lose the link to its scan, and the
        # accuracy figures would only ever count first-time-perfect reads.
        response = self._save(auth_client, fake_db, scan_id="7", monthly_cost="-5")
        assert response.status_code == 400
        assert 'name="scan_id"' in response.get_data(as_text=True)
        assert 'value="7"' in response.get_data(as_text=True)


class TestBodySizeLimit:
    def test_an_ordinary_form_cannot_send_a_huge_body(self, auth_client):
        """Raising the global limit for uploads must not raise it everywhere.

        MAX_CONTENT_LENGTH is app-wide, so without the before_request guard
        every form in the application would accept a ten-megabyte POST.
        """
        token = csrf_token_for(auth_client)
        response = auth_client.post(
            "/subscriptions/add",
            data={"csrf_token": token, "notes": "x" * (2 * 1024 * 1024)},
        )
        assert response.status_code == 413

    def test_the_scan_route_may_send_a_large_body(self, auth_client, ocr_ready, fake_db):
        fake_db.queue([], [], CATEGORIES)
        response = post_image(auth_client, png(1400, 1400))
        assert response.status_code == 200


class TestHealthCheck:
    def test_reports_ocr_without_failing_the_check(self, client, fake_db, ocr_missing):
        """A missing Tesseract is not an outage.

        One optional feature is unavailable; the application still works, and
        a monitor should not page anyone over it.
        """
        fake_db.queue([{"present": 4}], [{"present": 4}])
        response = client.get("/healthz")
        body = response.get_json()
        assert body["ocr"] == "unavailable"
        assert "ocr_detail" in body
