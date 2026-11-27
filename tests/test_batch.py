"""Tests for scanning several screenshots at once.

Two halves. The pure helpers in ``subscription_app.batch`` are tested
directly. The views are tested with the OCR engine stubbed and the fake
database, and the property that matters most is pinned from several angles:
a batch is saved all together or not at all, and nothing reaches the
subscriptions table before the person presses save.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from io import BytesIO

import pytest
from PIL import Image
from werkzeug.datastructures import MultiDict

from subscription_app import batch, ocr
from subscription_app.extract import extract
from tests.conftest import csrf_token_for

CATEGORIES = [
    {"category_id": 1, "category_name": "Entertainment"},
    {"category_id": 2, "category_name": "Music"},
]

NETFLIX_TEXT = "Netflix\nPremium  4 screens  ₹649/month\nNext billing date: 15 December 2026\n"
SPOTIFY_TEXT = "Spotify Premium Individual\n₹119/month\nYour plan renews on 3 January 2027\n"
NOTHING_TEXT = "lorem ipsum dolor\nsit amet\n"

#: The stub reads an image's width to decide what it "says", so each test
#: image can stand for a different screenshot.
TEXT_BY_WIDTH = {600: NETFLIX_TEXT, 601: SPOTIFY_TEXT, 602: NOTHING_TEXT}


def png(width: int = 600, height: int = 400) -> bytes:
    buffer = BytesIO()
    Image.new("RGB", (width, height), "white").save(buffer, format="PNG")
    return buffer.getvalue()


# ================================================================ helpers


class TestDisplayName:
    def test_keeps_only_the_base_name_of_a_client_path(self):
        assert batch.display_name("C:\\Users\\me\\Pictures\\netflix.png", 0) == "netflix.png"
        assert batch.display_name("/home/me/spotify.jpg", 0) == "spotify.jpg"

    def test_a_missing_name_becomes_image_n(self):
        assert batch.display_name("", 2) == "Image 3"
        assert batch.display_name(None, 0) == "Image 1"

    def test_a_very_long_name_is_shortened(self):
        name = batch.display_name("x" * 300 + ".png", 0)
        assert len(name) == 60
        assert name.endswith("...")


class TestReview:
    def test_rows_carry_value_confidence_and_evidence(self):
        review = batch.review_of(extract(NETFLIX_TEXT, today=date(2026, 11, 1)))
        by_label = {row["label"]: row for row in review["rows"]}
        assert by_label["Service name"]["value"] == "Netflix"
        assert by_label["Service name"]["level_word"] == "certain"
        assert by_label["Renewal date"]["value"] == "15 Dec 2026"
        assert "15 December 2026" in by_label["Renewal date"]["evidence"]
        assert review["found_count"] == 3
        assert review["total"] == 3

    def test_status_appears_only_when_the_picture_states_one(self):
        quiet = batch.review_of(extract(NETFLIX_TEXT, today=date(2026, 11, 1)))
        assert "Payment status" not in [row["label"] for row in quiet["rows"]]
        cancelled = batch.review_of(
            extract(NETFLIX_TEXT + "Your membership has been cancelled.\n", today=date(2026, 11, 1))
        )
        assert "Payment status" in [row["label"] for row in cancelled["rows"]]

    def test_a_missing_field_has_no_value_and_no_confidence(self):
        review = batch.review_of(extract("₹649/month\n", today=date(2026, 11, 1)))
        service = next(row for row in review["rows"] if row["label"] == "Service name")
        assert service["value"] is None
        assert service["level"] == "none"

    def test_the_payload_round_trips(self):
        review = batch.review_of(extract(NETFLIX_TEXT, today=date(2026, 11, 1)))
        assert batch.decode_review(batch.encode_review(review)) == review

    @pytest.mark.parametrize("raw", [None, "", "not json", "[1, 2]", '"text"', "{}", '{"rows": "x"}'])
    def test_a_broken_payload_gives_an_empty_review_not_an_error(self, raw):
        review = batch.decode_review(raw)
        assert review.get("rows", []) == [] or isinstance(review["rows"], list)
        assert isinstance(review.get("warnings", []), list)

    def test_a_tampered_payload_is_cut_down_to_size_and_known_levels(self):
        raw = json.dumps({
            "rows": [{"label": "L" * 500, "value": "V" * 500, "level": "<script>", "evidence": "E" * 999}] * 50,
            "warnings": ["W" * 2000] * 50,
            "found_count": "3",
        })
        review = batch.decode_review(raw)
        assert len(review["rows"]) == 6
        assert review["rows"][0]["level"] == "none"
        assert len(review["rows"][0]["evidence"]) == 200
        assert len(review["warnings"]) == 10
        assert review["found_count"] == 0


class TestFormHelpers:
    def test_fresh_values_hold_only_what_the_picture_held(self):
        values = batch.form_values(extract(NETFLIX_TEXT, today=date(2026, 11, 1)))
        assert values["service_name"] == "Netflix"
        assert values["renewal_date"] == "2026-12-15"
        assert values["category_id"] is None
        assert values["payment_status"] == ""

    def test_card_form_renames_one_cards_fields(self):
        form = {"item-3-service_name": "Spotify", "item-3-monthly_cost": "119", "item-1-service_name": "Other"}
        card = batch.card_form(form, 3)
        assert card["service_name"] == "Spotify"
        assert card["monthly_cost"] == "119"
        assert card["category_id"] == ""
        assert set(card) == set(batch.FORM_FIELDS)

    def test_posted_indices_drop_junk_and_repeats(self):
        form = MultiDict([("cards", "2"), ("cards", "0"), ("cards", "2"), ("cards", "x"),
                          ("cards", "-1"), ("cards", str(batch.MAX_BATCH)), ("cards", " 1 ")])
        assert batch.posted_indices(form) == [2, 0, 1]

    def test_scan_id_must_be_a_plain_number(self):
        assert batch.scan_id_of({"item-0-scan_id": "17"}, 0) == 17
        assert batch.scan_id_of({"item-0-scan_id": "17; DROP"}, 0) is None
        assert batch.scan_id_of({}, 0) is None


# ================================================================== views


@pytest.fixture
def ocr_ready(monkeypatch):
    """Tesseract "installed"; each test image says what its width maps to."""
    monkeypatch.setattr(ocr, "engine_status", lambda _="": (True, "Tesseract 5.4 (test)"))
    monkeypatch.setattr(ocr, "image_to_text", lambda image, *a, **k: TEXT_BY_WIDTH[image.size[0]])


def upload(client, *files):
    data = {"csrf_token": csrf_token_for(client), "screenshot": [(BytesIO(body), name) for name, body in files]}
    return client.post("/subscriptions/scan", data=data, content_type="multipart/form-data")


def card_fields(index, scan_id=None, **values):
    fields = {
        "service_name": "Netflix", "category_id": "1", "monthly_cost": "649",
        "renewal_date": "2026-12-15", "payment_status": "Active", "notes": "",
    }
    fields.update(values)
    posted = {f"item-{index}-{name}": value for name, value in fields.items()}
    posted[f"item-{index}-filename"] = f"shot{index}.png"
    posted[f"item-{index}-review"] = batch.encode_review(
        batch.review_of(extract(NETFLIX_TEXT, today=date(2026, 11, 1)))
    )
    if scan_id is not None:
        posted[f"item-{index}-scan_id"] = str(scan_id)
    return posted


def save(client, cards: dict[int, dict], ticked: list[int], token: bool = True):
    data = MultiDict()
    if token:
        data.add("csrf_token", csrf_token_for(client))
    for index, fields in cards.items():
        data.add("cards", str(index))
        for name, value in fields.items():
            data.add(name, value)
    for index in ticked:
        data.add("include", str(index))
    return client.post("/subscriptions/scan/batch", data=data)


class TestBatchUpload:
    def test_several_images_give_one_card_each_and_save_nothing(self, auth_client, fake_db, ocr_ready):
        fake_db.queue([], [], [], [], CATEGORIES)
        response = upload(auth_client, ("netflix.png", png(600)), ("spotify.png", png(601)))
        page = response.get_data(as_text=True)

        assert response.status_code == 200
        assert page.count('name="cards"') == 2
        assert "netflix.png" in page and "spotify.png" in page
        assert 'value="Netflix"' in page and 'value="Spotify"' in page
        assert len(fake_db.queries_containing("INSERT INTO scan_imports")) == 2
        assert fake_db.queries_containing("INSERT INTO subscriptions") == []

    def test_every_card_leaves_category_and_status_for_the_person(self, auth_client, fake_db, ocr_ready):
        fake_db.queue([], [], [], [], CATEGORIES)
        page = upload(auth_client, ("a.png", png(600)), ("b.png", png(601))).get_data(as_text=True)
        assert page.count('<option value="" selected>Choose a category</option>') == 2
        assert page.count('<option value="" selected>Choose a status</option>') == 2
        # Nothing else is preselected: a picture never names a category.
        assert page.count("selected>") == 4

    def test_a_bad_file_is_reported_and_the_others_carry_on(self, auth_client, fake_db, ocr_ready):
        fake_db.queue([], [], CATEGORIES)
        response = upload(auth_client, ("netflix.png", png(600)), ("notes.txt", b"not an image at all"))
        page = response.get_data(as_text=True)
        assert response.status_code == 200
        assert page.count('name="cards"') == 1
        assert "Not imported" in page and "notes.txt" in page
        assert len(fake_db.queries_containing("INSERT INTO scan_imports")) == 1

    def test_an_image_with_nothing_recognisable_is_listed_with_its_text(self, auth_client, fake_db, ocr_ready):
        fake_db.queue([], [], [], CATEGORIES)
        page = upload(auth_client, ("netflix.png", png(600)), ("blank.png", png(602))).get_data(as_text=True)
        assert page.count('name="cards"') == 1
        assert "Nothing recognisable was found in it." in page
        assert "lorem ipsum" in page
        # Still recorded, so the detection rate can be measured.
        assert len(fake_db.queries_containing("INSERT INTO scan_imports")) == 2

    def test_the_same_image_twice_starts_unticked_the_second_time(self, auth_client, fake_db, ocr_ready):
        fake_db.queue([], [], [], [], CATEGORIES)
        image = png(600)
        page = upload(auth_client, ("one.png", image), ("two.png", image)).get_data(as_text=True)
        assert "This is the same image as one.png" in page
        assert page.count("data-batch-include>") == 2
        assert page.count('value="0" checked') == 1
        assert 'value="1" checked' not in page

    def test_an_image_saved_before_is_flagged(self, auth_client, fake_db, ocr_ready):
        earlier = {"service_name": "Netflix", "created_at": datetime(2026, 11, 1)}
        fake_db.queue([], [earlier], [], [], CATEGORIES)
        page = upload(auth_client, ("a.png", png(600)), ("b.png", png(601))).get_data(as_text=True)
        assert "You have scanned this image before and saved it as Netflix" in page

    def test_too_many_images_are_refused_before_any_ocr(self, auth_client, fake_db, monkeypatch):
        monkeypatch.setattr(ocr, "engine_status", lambda _="": (True, "Tesseract 5.4 (test)"))

        def must_not_run(*_args, **_kwargs):
            raise AssertionError("OCR ran on an over-limit upload")

        monkeypatch.setattr(ocr, "image_to_text", must_not_run)
        files = [(f"{i}.png", png(600)) for i in range(batch.MAX_BATCH + 1)]
        response = upload(auth_client, *files)
        assert response.status_code == 400
        assert f"Choose up to {batch.MAX_BATCH}" in response.get_data(as_text=True)
        assert fake_db.queries_containing("INSERT") == []

    def test_ocr_breaking_mid_batch_explains_the_setup(self, auth_client, fake_db, monkeypatch):
        monkeypatch.setattr(ocr, "engine_status", lambda _="": (True, "Tesseract 5.4 (test)"))

        def broken(*_args, **_kwargs):
            raise ocr.OcrUnavailable("Tesseract could not be run.", hint="Install it")

        monkeypatch.setattr(ocr, "image_to_text", broken)
        response = upload(auth_client, ("a.png", png(600)), ("b.png", png(601)))
        assert response.status_code == 503
        assert "Tesseract could not be run." in response.get_data(as_text=True)
        assert fake_db.queries_containing("INSERT") == []

    def test_one_image_still_uses_the_single_review(self, auth_client, fake_db, ocr_ready):
        fake_db.queue([], [], CATEGORIES)
        page = upload(auth_client, ("netflix.png", png(600))).get_data(as_text=True)
        assert 'name="cards"' not in page
        assert "What the scan found" in page


class TestBatchSave:
    def test_ticked_cards_are_saved_together_and_linked(self, auth_client, fake_db):
        cards = {0: card_fields(0, scan_id=11), 1: card_fields(1, scan_id=12, service_name="Spotify")}
        response = save(auth_client, cards, ticked=[0, 1])

        assert response.status_code == 302
        assert response.headers["Location"].endswith("/subscriptions")
        assert len(fake_db.queries_containing("INSERT INTO subscriptions")) == 2
        assert len(fake_db.queries_containing("INSERT INTO payments")) == 2
        links = fake_db.queries_containing("UPDATE scan_imports")
        assert [params[1:] for _, params in links] == [(11, 1), (12, 1)]  # scan id, then this user

    def test_one_bad_card_means_nothing_is_saved(self, auth_client, fake_db):
        fake_db.queue(CATEGORIES)
        cards = {0: card_fields(0), 1: card_fields(1, category_id="", service_name="Spotify")}
        response = save(auth_client, cards, ticked=[0, 1])
        page = response.get_data(as_text=True)

        assert response.status_code == 400
        assert fake_db.queries_containing("INSERT INTO subscriptions") == []
        assert "Nothing has been saved yet: 1 card needs fixing first." in page
        assert "Choose a category." in page
        # What was typed survives, and so does the scan's evidence.
        assert 'value="Spotify"' in page
        assert "15 December 2026" in page

    def test_unticked_cards_are_left_out(self, auth_client, fake_db):
        cards = {0: card_fields(0), 1: card_fields(1, category_id="")}  # the bad one is unticked
        response = save(auth_client, cards, ticked=[0])
        assert response.status_code == 302
        assert len(fake_db.queries_containing("INSERT INTO subscriptions")) == 1

    def test_nothing_ticked_saves_nothing(self, auth_client, fake_db):
        fake_db.queue(CATEGORIES)
        response = save(auth_client, {0: card_fields(0)}, ticked=[])
        assert response.status_code == 400
        assert "Nothing was ticked" in response.get_data(as_text=True)
        assert fake_db.queries_containing("INSERT") == []

    def test_a_tampered_review_payload_only_changes_the_display(self, auth_client, fake_db):
        fake_db.queue(CATEGORIES)
        bad = card_fields(0, category_id="")
        bad["item-0-review"] = '{"rows": [{"label": "<script>alert(1)</script>"}]'
        response = save(auth_client, {0: bad}, ticked=[0])
        page = response.get_data(as_text=True)
        assert response.status_code == 400
        assert "<script>alert(1)</script>" not in page

    def test_a_card_with_a_lost_payload_still_comes_back_as_a_card(self, auth_client, fake_db):
        # The payload is display-only. If it is lost, the card the person
        # posted, with their values and the error on it, must still be there.
        fake_db.queue(CATEGORIES)
        bad = card_fields(0, category_id="", service_name="Spotify")
        bad["item-0-review"] = "&#34;not decoded&#34;"
        page = save(auth_client, {0: bad}, ticked=[0]).get_data(as_text=True)
        assert 'name="cards" value="0"' in page
        assert 'value="Spotify"' in page
        assert "Choose a category." in page
        assert "Not imported" not in page

    def test_saving_needs_a_csrf_token(self, auth_client, fake_db):
        response = save(auth_client, {0: card_fields(0)}, ticked=[0], token=False)
        assert response.status_code == 400
        assert fake_db.queries_containing("INSERT") == []

    def test_saving_needs_a_signed_in_user(self, client, fake_db):
        response = save(client, {0: card_fields(0)}, ticked=[0])
        assert response.status_code in (302, 400)
        assert fake_db.queries_containing("INSERT") == []

    def test_the_save_form_is_held_to_the_small_body_limit(self, auth_client, fake_db):
        cards = {0: card_fields(0, notes="x" * (2 * 1024 * 1024))}
        response = save(auth_client, cards, ticked=[0])
        assert response.status_code == 413
        assert fake_db.queries_containing("INSERT") == []
