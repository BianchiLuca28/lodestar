"""PDFs read like photos (issue #157, ADR 0029): a digital PDF's own text is used as it is, a
scanned one goes page by page to the OCR model; a photo stays one page."""

import io
from pathlib import Path

from PIL import Image

from lodestar.adapters.documents import MAX_PAGES, is_pdf, pdf_preview, read_document

SAMPLES = Path(__file__).parents[3] / "evals" / "datasets" / "receipts"


def scan(pages: int) -> bytes:
    images = [Image.new("RGB", (620, 877), (255, 255, 255)) for _ in range(pages)]
    out = io.BytesIO()
    images[0].save(out, "PDF", save_all=True, append_images=images[1:])
    return out.getvalue()


def test_a_digital_pdf_is_read_from_its_own_text_without_the_ocr_model() -> None:
    document = read_document((SAMPLES / "bill-electricity-pdf.pdf").read_bytes())
    assert document is not None
    assert document.text is not None
    assert "TOTALE DA PAGARE" in document.text
    assert "Dettaglio consumi" in document.text  # the second page too
    assert document.pages == ()


def test_a_scanned_pdf_becomes_one_image_per_page_up_to_the_limit() -> None:
    document = read_document(scan(MAX_PAGES + 2))
    assert document is not None
    assert document.text is None
    assert len(document.pages) == MAX_PAGES
    page = Image.open(io.BytesIO(document.pages[0].data))
    assert (page.format, max(page.size)) == ("JPEG", 1600)  # what the OCR model reads whole
    assert document.pages[0].mime == "image/jpeg"


def test_a_photo_is_a_one_page_document() -> None:
    data = (SAMPLES / "bar-cash.jpg").read_bytes()
    document = read_document(data)
    assert document is not None
    assert [p.data for p in document.pages] == [data]
    assert document.text is None


def test_bytes_that_are_no_pdf_or_image_are_nothing_to_read() -> None:
    assert read_document(b"%PDF-1.4 broken") is None
    assert read_document(b"hello") is None
    assert is_pdf(b"%PDF-1.7\n...") and not is_pdf(b"\xff\xd8")


def test_a_pdf_is_shown_by_its_first_page() -> None:
    preview = pdf_preview(scan(2))
    assert preview is not None
    assert Image.open(io.BytesIO(preview)).format == "JPEG"
    assert pdf_preview(b"%PDF-1.4 broken") is None


def test_backups_copy_kept_pdfs_with_the_photos(tmp_path: Path) -> None:
    from lodestar.adapters.receipt_store import ReceiptStore, copy_missing

    store = ReceiptStore(tmp_path / "receipts")
    assert store.save("1", scan(1)) == "1.pdf"
    assert store.save("2", (SAMPLES / "bar-cash.jpg").read_bytes()) == "2.jpg"
    assert store.save("3", b"%PDF-1.4 broken") is None
    assert copy_missing(store.folder, tmp_path / "backup") == 2
    assert sorted(p.name for p in (tmp_path / "backup").iterdir()) == ["1.pdf", "2.jpg"]
