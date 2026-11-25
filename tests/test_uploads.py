"""Tests for upload validation.

A file upload is the largest new attack surface in the application, so these
tests are about what gets refused rather than what gets through: a file that
only claims to be an image, an image too large to decode, a truncated one.
Every image here is built in memory by Pillow, so the suite still needs
nothing on disk.
"""

from __future__ import annotations

import hashlib
from io import BytesIO

import pytest
from PIL import Image
from werkzeug.datastructures import FileStorage

from subscription_app.uploads import (
    MAX_UPLOAD_BYTES,
    UploadRejected,
    load_image,
)


def make_image(
    width: int = 400, height: int = 300, fmt: str = "PNG", colour: str = "white"
) -> bytes:
    buffer = BytesIO()
    Image.new("RGB", (width, height), colour).save(buffer, format=fmt)
    return buffer.getvalue()


def upload(data: bytes, filename: str = "screenshot.png") -> FileStorage:
    return FileStorage(stream=BytesIO(data), filename=filename)


class TestAccepted:
    @pytest.mark.parametrize(
        "fmt, filename",
        [("PNG", "a.png"), ("JPEG", "a.jpg"), ("WEBP", "a.webp"), ("BMP", "a.bmp")],
    )
    def test_accepts_the_formats_a_phone_or_browser_produces(self, fmt, filename):
        image, digest = load_image(upload(make_image(fmt=fmt), filename))
        with image:
            assert image.size == (400, 300)
        assert len(digest) == 64

    def test_returns_the_hash_of_the_bytes_as_uploaded(self):
        # Used to recognise the same screenshot being imported twice, so it
        # has to be the hash of the upload, not of anything derived from it.
        data = make_image()
        _, digest = load_image(upload(data))
        assert digest == hashlib.sha256(data).hexdigest()

    def test_the_file_name_does_not_decide_anything(self):
        # A name is attacker-controlled text. A real PNG called ".exe" is
        # still a real PNG, and is read on its content.
        image, _ = load_image(upload(make_image(), "payload.exe"))
        with image:
            assert image.format == "PNG"


class TestRejected:
    def test_no_file_chosen(self):
        with pytest.raises(UploadRejected, match="Choose an image"):
            load_image(None)

    def test_empty_filename(self):
        with pytest.raises(UploadRejected, match="Choose an image"):
            load_image(upload(make_image(), ""))

    def test_empty_file(self):
        with pytest.raises(UploadRejected, match="empty"):
            load_image(upload(b""))

    def test_a_file_that_only_claims_to_be_an_image(self):
        # The whole point of checking content rather than the extension.
        with pytest.raises(UploadRejected, match="not an image"):
            load_image(upload(b"#!/bin/sh\nrm -rf /\n", "screenshot.png"))

    def test_html_disguised_as_a_png(self):
        with pytest.raises(UploadRejected, match="not an image"):
            load_image(upload(b"<html><script>alert(1)</script></html>", "x.png"))

    def test_a_truncated_image(self):
        data = make_image()
        with pytest.raises(UploadRejected):
            load_image(upload(data[: len(data) // 2]))

    def test_an_oversized_upload(self):
        # Reading one byte past the limit is enough to know it is too big,
        # without pulling the whole body into memory first.
        with pytest.raises(UploadRejected, match="larger than"):
            load_image(upload(b"\x89PNG" + b"\x00" * MAX_UPLOAD_BYTES))

    def test_an_image_with_too_many_pixels(self):
        # A decompression bomb: a tiny file that declares an enormous canvas.
        # Refused on the declared size, before the pixels are allocated.
        with pytest.raises(UploadRejected, match="too large to process"):
            load_image(upload(make_image(9000, 9000, colour="black")))

    def test_an_image_too_small_to_hold_text(self):
        with pytest.raises(UploadRejected, match="too small"):
            load_image(upload(make_image(20, 20)))


class TestPillowBombGuard:
    def test_a_declared_bomb_is_refused_without_decoding(self, monkeypatch):
        """The size check must happen before the decode.

        Pillow only allocates when the image is loaded, so checking the
        declared dimensions first is what makes the guard cheap. This pins
        that ordering: load() is replaced with something that fails loudly,
        and a bomb must still be refused without reaching it.
        """
        # Built before the patch: encoding an image calls load() too, so
        # patching first would break the fixture rather than test the guard.
        data = make_image(9000, 9000, colour="black")

        def explode(self):  # pragma: no cover - must never run
            raise AssertionError("the image was decoded before its size was checked")

        monkeypatch.setattr(Image.Image, "load", explode)
        with pytest.raises(UploadRejected, match="too large to process"):
            load_image(upload(data))
