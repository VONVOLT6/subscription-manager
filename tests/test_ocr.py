"""Tests for the OCR adapter.

Two kinds of test here. The preprocessing and the binary lookup are checked
without Tesseract, so they run everywhere including CI. The end-to-end test at
the bottom renders text into an image, reads it back and parses it — that one
needs Tesseract and skips itself when it is missing, since a machine without
it is a supported state, not a broken one.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont

from subscription_app import ocr
from subscription_app.extract import extract

#: A font with real glyph shapes. Pillow's built-in bitmap font renders far
#: too small for Tesseract to read, so without a TrueType font the
#: end-to-end test would be measuring the wrong thing.
_FONT_CANDIDATES = (
    r"C:\Windows\Fonts\arial.ttf",
    r"C:\Windows\Fonts\segoeui.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
)


def find_font() -> str | None:
    return next((path for path in _FONT_CANDIDATES if Path(path).is_file()), None)


def render(lines: list[str], dark_mode: bool = False, size: int = 34) -> Image.Image:
    """Draw text into an image, the way a screenshot would look."""
    font_path = find_font()
    assert font_path, "no TrueType font available"
    font = ImageFont.truetype(font_path, size)

    background, foreground = ("#101014", "#f2f2f4") if dark_mode else ("white", "#111111")
    image = Image.new("RGB", (900, 90 + size * 2 * len(lines)), background)
    draw = ImageDraw.Draw(image)
    for index, line in enumerate(lines):
        draw.text((40, 40 + index * size * 2), line, fill=foreground, font=font)
    return image


class TestFindTesseract:
    def test_an_explicit_setting_wins(self, tmp_path):
        fake = tmp_path / "tesseract.exe"
        fake.write_bytes(b"")
        assert ocr.find_tesseract(str(fake)) == str(fake)

    def test_a_setting_pointing_nowhere_is_ignored(self):
        # Falls through to PATH and the known locations rather than failing,
        # so a stale .env does not break a working install.
        found = ocr.find_tesseract("/nowhere/tesseract")
        assert found is None or Path(found).is_file()

    def test_reports_unavailable_when_nothing_is_found(self, monkeypatch):
        monkeypatch.setattr(ocr.shutil, "which", lambda _: None)
        monkeypatch.setattr(ocr, "_KNOWN_LOCATIONS", ())
        ready, message = ocr.engine_status()
        assert not ready
        assert "not installed" in message


class TestImageToText:
    def test_raises_a_helpful_error_when_tesseract_is_missing(self, monkeypatch):
        monkeypatch.setattr(ocr, "find_tesseract", lambda _="": None)
        with pytest.raises(ocr.OcrUnavailable) as caught:
            ocr.image_to_text(Image.new("RGB", (100, 100), "white"))
        # The hint is what the user is shown, so it has to carry a command.
        assert "winget install" in caught.value.hint


class TestPreprocessing:
    def test_inverts_a_dark_mode_screenshot(self):
        """The single most valuable step for this feature.

        Netflix, Spotify and most phone apps are dark-themed, and Tesseract is
        trained on dark text on a light page. Without inverting, those
        screenshots read as little or nothing.
        """
        dark = Image.new("RGB", (1200, 400), "#101014")
        prepared = ocr.prepare(dark)
        assert ocr._mean_brightness(prepared) > 200

    def test_leaves_a_light_screenshot_alone(self):
        light = Image.new("RGB", (1200, 400), "white")
        assert ocr._mean_brightness(ocr.prepare(light)) > 200

    def test_enlarges_a_small_image(self):
        # A crop of a phone screenshot is well under Tesseract's comfortable
        # resolution, and upscaling it measurably improves the read.
        prepared = ocr.prepare(Image.new("RGB", (300, 100), "white"))
        assert prepared.width >= 900

    def test_does_not_shrink_a_large_image(self):
        prepared = ocr.prepare(Image.new("RGB", (1600, 900), "white"))
        assert prepared.size == (1600, 900)

    def test_applies_the_exif_rotation(self):
        """A phone photo is often stored sideways with a tag saying so.

        Tesseract ignores the tag, so without this a rotated photo reads as
        nothing at all.
        """
        image = Image.new("RGB", (400, 200), "white")
        exif = image.getexif()
        exif[274] = 6  # rotate 90 degrees clockwise
        image.info["exif"] = exif.tobytes()

        # Round-trip through JPEG so the tag is read back the way Pillow
        # would read it from an upload.
        from io import BytesIO

        buffer = BytesIO()
        image.save(buffer, format="JPEG", exif=exif.tobytes())
        buffer.seek(0)
        prepared = ocr.prepare(Image.open(buffer))
        assert prepared.height > prepared.width

    def test_output_is_greyscale(self):
        assert ocr.prepare(Image.new("RGB", (1200, 400), "red")).mode == "L"


@pytest.mark.skipif(ocr.find_tesseract() is None, reason="Tesseract is not installed")
@pytest.mark.skipif(find_font() is None, reason="no TrueType font available")
class TestEndToEnd:
    """Rendered text, through Tesseract, through the parser.

    This is the only test that proves the three pieces fit together. The
    assertions are on the parsed fields rather than on the exact OCR output,
    because a character or two of noise is normal and the parser is meant to
    cope with it.
    """

    def test_reads_a_light_mode_billing_screenshot(self):
        image = render(
            [
                "Netflix",
                "Premium plan Rs. 649 / month",
                "Next billing date: 15 December 2026",
            ]
        )
        result = extract(ocr.image_to_text(image))
        assert result.service_name.value == "Netflix"
        assert str(result.monthly_cost.value) == "649"
        assert result.renewal_date.value.isoformat() == "2026-12-15"

    def test_reads_a_dark_mode_screenshot(self):
        image = render(
            [
                "Spotify Premium",
                "Rs. 119 per month",
                "Your next bill is on 3 December 2026",
            ],
            dark_mode=True,
        )
        result = extract(ocr.image_to_text(image))
        assert result.service_name.value == "Spotify"
        assert result.renewal_date.value.isoformat() == "2026-12-03"

    def test_reads_an_annual_price_and_converts_it(self):
        image = render(
            ["Amazon Prime", "Rs. 1499 / year", "Renews on 20 January 2027"]
        )
        result = extract(ocr.image_to_text(image))
        assert result.service_name.value == "Amazon Prime"
        assert str(result.monthly_cost.value) == "124.92"

    def test_a_blank_image_yields_nothing(self):
        result = extract(ocr.image_to_text(Image.new("RGB", (1200, 400), "white")))
        assert not result.found_anything
