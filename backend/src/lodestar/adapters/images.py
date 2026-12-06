"""Photos prepared for the OCR model (#140): upright and no larger than it reads whole.

GLM-OCR read only the first lines of a 3024×4032 phone photo, and the whole receipt once
shrunk to 1600 px on its longest side (6 December 2026), faster too.
"""

import io

from PIL import Image, ImageOps, UnidentifiedImageError

from lodestar.domain.receipts import ReceiptImage

MAX_SIDE = 1600  # px, the longest side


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
