"""Photos prepared for the OCR model (#140): upright and no larger than it reads whole.

GLM-OCR read only the first lines of a 3024×4032 phone photo, and the whole receipt once
shrunk to 1600 px on its longest side (6 December 2026), faster too.
"""

import io
from datetime import datetime
from zoneinfo import ZoneInfo

from PIL import Image, ImageOps, UnidentifiedImageError
from pillow_heif import register_heif_opener

from lodestar.domain.receipts import ReceiptImage

MAX_SIDE = 1600  # px, the longest side
ROME = ZoneInfo("Europe/Rome")  # a phone writes its capture time without a zone
EXIF_IFD, DATE_TAKEN, DATE_CHANGED = 0x8769, 0x9003, 0x0132

register_heif_opener()  # iPhone photos (HEIC) open like any other (#142)


def for_ocr(image: ReceiptImage) -> ReceiptImage:
    """The photo turned upright (the phone's EXIF orientation) and shrunk to MAX_SIDE, as JPEG;
    a photo already small and upright, or bytes that are no image, are passed on unchanged."""
    try:
        with Image.open(io.BytesIO(image.data)) as opened:
            turn = opened.getexif().get(0x0112, 1) not in (None, 1)
            if max(opened.size) <= MAX_SIDE and not turn:
                return image
            upright = ImageOps.exif_transpose(opened).convert("RGB")
    except (UnidentifiedImageError, OSError):
        return image
    upright.thumbnail((MAX_SIDE, MAX_SIDE))
    out = io.BytesIO()
    upright.save(out, "JPEG", quality=90)
    return ReceiptImage(out.getvalue(), "image/jpeg")


def as_jpeg(data: bytes) -> bytes | None:
    """Any image the phone sends (JPEG, PNG, WebP, HEIF where Pillow reads it) as the upright,
    shrunk JPEG the OCR model reads; None when the bytes are no image Pillow can open."""
    try:
        with Image.open(io.BytesIO(data)) as opened:
            upright = ImageOps.exif_transpose(opened).convert("RGB")
    except (UnidentifiedImageError, OSError):
        return None
    upright.thumbnail((MAX_SIDE, MAX_SIDE))
    out = io.BytesIO()
    upright.save(out, "JPEG", quality=90)
    return out.getvalue()


def taken_at(data: bytes) -> datetime | None:
    """When the photo was taken, from its EXIF data (#142); None when it doesn't say."""
    try:
        with Image.open(io.BytesIO(data)) as opened:
            exif = opened.getexif()
            raw = exif.get_ifd(EXIF_IFD).get(DATE_TAKEN) or exif.get(DATE_CHANGED)
    except (UnidentifiedImageError, OSError):
        return None
    try:
        return datetime.strptime(str(raw).strip(chr(0) + " "), "%Y:%m:%d %H:%M:%S").replace(
            tzinfo=ROME
        )
    except ValueError:
        return None
