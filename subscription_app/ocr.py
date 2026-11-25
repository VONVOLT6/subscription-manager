"""Turning an uploaded image into text with Tesseract.

Everything that knows about the OCR engine lives here, so the parsing in
``extract.py`` stays pure and the views never import Tesseract at all. Swapping
engines later means replacing this one module.

Tesseract is a separate program, not a Python package, so it can be missing on
a machine where ``pip install`` has succeeded. That case raises
:class:`OcrUnavailable`, carrying the command to run — the same approach
``db.DatabaseUnavailable`` takes, and for the same reason: a first-time user
needs the fix, not a stack trace.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from PIL import Image, ImageOps

#: Each OCR call is a short-lived subprocess; Tesseract's own threads only add
#: contention when the web server is already handling requests in parallel.
os.environ.setdefault("OMP_THREAD_LIMIT", "1")

#: Below this mean brightness the image is treated as dark mode and inverted.
#: This matters more than any other preprocessing step here: Netflix, Spotify
#: and most phone apps are dark-themed, and Tesseract is trained on dark text
#: on a light page. Light text on black scores far worse, or returns nothing.
_DARK_THRESHOLD = 110

#: Tesseract works best around 300 DPI. Phone screenshots are nearer 150, and
#: a crop of one can be smaller still, so small images are enlarged first.
_MIN_WIDTH = 1000
_MAX_SCALE = 3

#: Page segmentation modes, tried in order.
#:   3 - automatic, the right default for a full screenshot with mixed layout
#:   6 - assume one uniform block, which rescues tight crops where the
#:       automatic layout analysis finds no structure and returns nothing
_PSM_SEQUENCE = (3, 6)

#: Shorter than this and the first pass is treated as a failure worth retrying.
_RETRY_BELOW_CHARS = 25


class OcrUnavailable(RuntimeError):
    """Tesseract is not installed, or cannot be run.

    Carries a ``hint`` with the command to fix it, which the view shows to
    the user instead of an error page.
    """

    def __init__(self, message: str, hint: str = "") -> None:
        super().__init__(message)
        self.hint = hint


INSTALL_HINT = (
    "Install Tesseract, then restart the app:\n"
    "  Windows:  winget install UB-Mannheim.TesseractOCR\n"
    "  macOS:    brew install tesseract\n"
    "  Linux:    sudo apt install tesseract-ocr\n"
    "If it is installed somewhere unusual, set TESSERACT_CMD in your .env to "
    "the full path of tesseract.exe."
)

#: Where Tesseract usually ends up on each platform. Checked in order, after
#: the explicit setting and the PATH. The Windows installer does not add
#: itself to PATH by default, which is why these are worth probing.
_KNOWN_LOCATIONS = (
    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
    r"%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe",
    "/opt/homebrew/bin/tesseract",
    "/usr/local/bin/tesseract",
    "/usr/bin/tesseract",
)


def find_tesseract(configured: str = "") -> str | None:
    """Locate the Tesseract binary, or return None.

    Args:
        configured: the value of ``TESSERACT_CMD``, which wins over everything
            else so an unusual install can always be pointed at directly.
    """
    candidates = [configured, shutil.which("tesseract") or ""]
    candidates += [os.path.expandvars(path) for path in _KNOWN_LOCATIONS]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return candidate
    return None


def engine_status(configured: str = "") -> tuple[bool, str]:
    """Report whether OCR will work, in words meant for a person.

    Used by ``/healthz``, by ``manage.py doctor`` and by the scan page, so all
    three agree instead of each testing it differently.
    """
    command = find_tesseract(configured)
    if not command:
        return False, "Tesseract is not installed, so screenshot scanning is off."

    try:
        import pytesseract

        pytesseract.pytesseract.tesseract_cmd = command
        version = str(pytesseract.get_tesseract_version()).split()[0]
    except ImportError:
        return False, "The pytesseract package is missing. Run: pip install -r requirements.txt"
    except Exception as exc:  # pragma: no cover - depends on a broken install
        return False, f"Tesseract is at {command} but would not run: {exc}"

    return True, f"Tesseract {version} at {command}"


def image_to_text(image: Image.Image, configured: str = "", language: str = "eng") -> str:
    """Read the text in an image.

    Args:
        image: an already-validated image, from ``uploads.load_image``.
        configured: the ``TESSERACT_CMD`` setting, if any.
        language: Tesseract language data to use.

    Returns:
        The text, with the original line breaks kept — ``extract`` uses which
        line a value sits on as evidence about what it means.

    Raises:
        OcrUnavailable: Tesseract is missing or will not run.
    """
    command = find_tesseract(configured)
    if not command:
        raise OcrUnavailable(
            "Tesseract is not installed on this machine.", hint=INSTALL_HINT
        )

    try:
        import pytesseract
    except ImportError as exc:
        raise OcrUnavailable(
            "The pytesseract package is not installed.",
            hint="Run:  pip install -r requirements.txt",
        ) from exc

    pytesseract.pytesseract.tesseract_cmd = command
    prepared = prepare(image)

    text = ""
    for psm in _PSM_SEQUENCE:
        try:
            text = pytesseract.image_to_string(
                prepared, lang=language, config=f"--oem 3 --psm {psm}"
            )
        except pytesseract.TesseractNotFoundError as exc:
            raise OcrUnavailable(
                f"Tesseract could not be run from {command}.", hint=INSTALL_HINT
            ) from exc
        except pytesseract.TesseractError as exc:
            # A missing language pack is the usual cause, and it is worth
            # naming rather than reporting as a generic failure.
            raise OcrUnavailable(
                f"Tesseract failed to read the image: {exc}",
                hint=(
                    f"Check that the {language!r} language data is installed "
                    "next to tesseract.exe, in its tessdata folder."
                ),
            ) from exc

        if len(text.strip()) >= _RETRY_BELOW_CHARS:
            break

    return text


def prepare(image: Image.Image) -> Image.Image:
    """Make an image easier for Tesseract to read.

    Four steps, each earning its place on real screenshots:

    1. Apply the EXIF orientation. A photo taken on a phone is often stored
       rotated, with a tag saying which way up it goes. Tesseract ignores the
       tag, so without this a sideways photo reads as nothing at all.
    2. Flatten to greyscale. Colour carries no information for OCR, and
       dropping it makes the brightness test below meaningful.
    3. Invert dark mode. See :data:`_DARK_THRESHOLD`.
    4. Enlarge small images, and stretch the contrast.

    Deliberately no binarisation or de-skewing. Both help with photographs of
    paper and hurt on screenshots, which are already crisp, and screenshots
    are what this feature is mostly given.
    """
    image = ImageOps.exif_transpose(image)
    grey = image.convert("L")

    if _mean_brightness(grey) < _DARK_THRESHOLD:
        grey = ImageOps.invert(grey)

    if grey.width < _MIN_WIDTH:
        scale = min(_MAX_SCALE, max(2, round(_MIN_WIDTH / max(grey.width, 1))))
        grey = grey.resize(
            (grey.width * scale, grey.height * scale), Image.LANCZOS
        )

    return ImageOps.autocontrast(grey)


def _mean_brightness(grey: Image.Image) -> float:
    histogram = grey.histogram()
    total = sum(histogram)
    if not total:
        return 255.0
    return sum(value * count for value, count in enumerate(histogram)) / total
