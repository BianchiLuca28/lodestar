"""A phone photo is shrunk and turned upright before the OCR model sees it (#140 follow-up):
GLM-OCR read only the first lines of a 3024×4032 photo, all of it at 1600 px."""

import io

from PIL import Image

from lodestar.adapters.images import MAX_SIDE, for_ocr
from lodestar.domain.receipts import ReceiptImage


def jpeg(width: int, height: int, orientation: int | None = None) -> bytes:
    image = Image.new("RGB", (width, height), "white")
    exif = Image.Exif()
    if orientation is not None:
        exif[0x0112] = orientation
    out = io.BytesIO()
    image.save(out, "JPEG", exif=exif)
    return out.getvalue()


def size_of(data: bytes) -> tuple[int, int]:
    with Image.open(io.BytesIO(data)) as image:
        return image.size


def test_a_large_photo_is_shrunk_to_the_longest_side_the_ocr_reads_whole() -> None:
    shrunk = for_ocr(ReceiptImage(jpeg(3024, 4032), "image/jpeg"))
    assert size_of(shrunk.data) == (1200, MAX_SIDE)
    assert shrunk.mime == "image/jpeg"


def test_a_photo_taken_sideways_is_turned_upright() -> None:
    sideways = jpeg(4032, 3024, orientation=6)  # the phone says: rotate 90° to view
    assert size_of(for_ocr(ReceiptImage(sideways, "image/jpeg")).data) == (1200, MAX_SIDE)


def test_a_small_photo_is_left_as_it_is() -> None:
    small = ReceiptImage(jpeg(460, 700), "image/jpeg")
    assert for_ocr(small) == small


def test_something_that_is_not_an_image_is_passed_on_unchanged() -> None:
    broken = ReceiptImage(b"not an image", "image/jpeg")
    assert for_ocr(broken) == broken  # the OCR model then reads no text: a review note
