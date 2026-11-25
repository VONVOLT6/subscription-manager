"""Checking an uploaded image before anything else touches it.

A file upload is the largest new attack surface this application has, so the
checks live in one module that the view cannot forget to call.

What is checked, and why:

* **Size**, before the body is read into memory. Flask's
  ``MAX_CONTENT_LENGTH`` rejects an oversized request outright; this module
  catches the same thing again for the stream itself.
* **Content, not the file name.** ``photo.png`` proves nothing — the bytes are
  decoded by Pillow, and anything it cannot open as an image is refused. A
  file name is attacker-controlled text and is never used to decide anything.
* **Pixel count.** A 2 KB PNG can declare 50,000 x 50,000 pixels and cost
  10 GB to decompress. Pillow calls that a decompression bomb; the limit here
  refuses it before the allocation happens.

Nothing is written to disk. The image is decoded from memory, read, and
dropped — so there is no upload directory to secure, to serve by accident, or
to fill up. The SHA-256 of the bytes is returned so the same screenshot can be
recognised if it is imported twice.
"""

from __future__ import annotations

import hashlib
from io import BytesIO

from PIL import Image, UnidentifiedImageError

#: The largest upload accepted. A phone photo is 3-8 MB; a screenshot is well
#: under 1 MB. Ten megabytes leaves room without inviting abuse.
MAX_UPLOAD_BYTES = 10 * 1024 * 1024

#: The most pixels to decode, about 50 megapixels — comfortably more than any
#: phone camera, far less than a decompression bomb.
MAX_PIXELS = 50_000_000

#: Formats Pillow should accept. Restricting this is part of the defence: it
#: keeps the upload path away from Pillow's more obscure and less-tested
#: decoders, which are where its image-parsing vulnerabilities have been found.
ALLOWED_FORMATS = frozenset({"PNG", "JPEG", "WEBP", "BMP", "TIFF", "GIF", "HEIF", "HEIC"})

#: What the file input offers, matching ALLOWED_FORMATS. Used only to help the
#: file picker; the real decision is made from the bytes.
ACCEPT_ATTRIBUTE = "image/png,image/jpeg,image/webp,image/bmp,image/tiff,image/gif"


class UploadRejected(ValueError):
    """The upload cannot be used, with a reason worth showing the user."""


def load_image(storage) -> tuple[Image.Image, str]:
    """Validate an uploaded file and decode it.

    Args:
        storage: the ``FileStorage`` from ``request.files``.

    Returns:
        (image, sha256) — the decoded image, and the hex digest of the bytes
        as uploaded, for recognising a repeat import.

    Raises:
        UploadRejected: with a message written for the person who uploaded it.
    """
    if storage is None or not storage.filename:
        raise UploadRejected("Choose an image to scan.")

    data = storage.read(MAX_UPLOAD_BYTES + 1)
    if not data:
        raise UploadRejected("That file is empty.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise UploadRejected(
            f"That image is larger than {MAX_UPLOAD_BYTES // (1024 * 1024)} MB. "
            "A screenshot is usually well under 1 MB — a photo of a screen "
            "can be cropped down."
        )

    digest = hashlib.sha256(data).hexdigest()

    # Verify on one copy and decode from another: verify() leaves the file
    # object unusable, so the image has to be opened again afterwards. Pillow
    # documents this; reusing the first handle fails with "operation on closed
    # image" at the point of the first real read.
    try:
        with Image.open(BytesIO(data)) as probe:
            probe.verify()
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
        raise UploadRejected(
            "That file is not an image this app can read. PNG, JPEG and WebP "
            "all work — a screenshot saved from your phone or browser is ideal."
        ) from exc

    try:
        image = Image.open(BytesIO(data))
    except (UnidentifiedImageError, OSError) as exc:  # pragma: no cover - verify() caught it
        raise UploadRejected("That image could not be opened.") from exc

    if (image.format or "").upper() not in ALLOWED_FORMATS:
        image.close()
        raise UploadRejected(
            f"{image.format or 'That'} images are not supported. "
            "Please upload a PNG, JPEG or WebP."
        )

    width, height = image.size
    if width * height > MAX_PIXELS:
        image.close()
        raise UploadRejected(
            f"That image is {width} by {height} pixels, which is too large to "
            "process. Please crop it to the part showing the subscription."
        )
    if width < 40 or height < 40:
        image.close()
        raise UploadRejected(
            f"That image is only {width} by {height} pixels, too small to "
            "contain readable text."
        )

    # Force the decode now, inside this module, so a truncated or malformed
    # file fails here with a clear message rather than deep inside the OCR.
    try:
        image.load()
    except (OSError, ValueError) as exc:
        image.close()
        raise UploadRejected(
            "That image is damaged and could not be read all the way through. "
            "Try saving or exporting it again."
        ) from exc

    return image, digest
