"""Photos and PDFs turned into what the reader reads (issue #157, ADR 0029).

A digital PDF (a utility's bill, an insurer's receipt) carries its own text: it is used as it
is, exact and instant, instead of through the OCR model. A scanned PDF has none: its first pages
are rendered to images for the OCR model, like photos. The total of an invoice or a bill is on
its first page or two; the pages after that are consumption details and terms.
"""

import io
import re

import pypdfium2 as pdfium
from PIL import Image, UnidentifiedImageError

from lodestar.adapters.images import MAX_SIDE
from lodestar.domain.receipts import Document, ReceiptImage

MAX_PAGES = 3
MIN_LETTERS = 40  # fewer letters in a PDF's text layer: a scan, read by the OCR model
_LETTER = re.compile(r"[^\W\d_]")
MIMES = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}


def is_pdf(data: bytes) -> bool:
    return data.lstrip()[:5] == b"%PDF-"


def _jpeg(image: Image.Image) -> bytes:
    out = io.BytesIO()
    image.convert("RGB").save(out, "JPEG", quality=90)
    return out.getvalue()


def render_page(page: pdfium.PdfPage) -> bytes:
    """A page as a JPEG, its longest side MAX_SIDE: what the OCR model reads."""
    width, height = page.get_size()
    return _jpeg(page.render(scale=MAX_SIDE / max(width, height)).to_pil())


def _read_pdf(data: bytes) -> Document | None:
    try:
        pdf = pdfium.PdfDocument(data)
    except pdfium.PdfiumError:
        return None
    try:
        pages = [pdf[i] for i in range(min(len(pdf), MAX_PAGES))]
        if not pages:
            return None
        text = "\n\n".join(p.get_textpage().get_text_bounded().replace("\r\n", "\n") for p in pages)
        if len(_LETTER.findall(text)) >= MIN_LETTERS:
            return Document((), text.strip())
        return Document(tuple(ReceiptImage(render_page(p), "image/jpeg") for p in pages))
    finally:
        pdf.close()


def read_document(data: bytes) -> Document | None:
    """A photo as one page, a PDF as its text or its first pages; None when it is neither."""
    if is_pdf(data):
        return _read_pdf(data)
    try:
        with Image.open(io.BytesIO(data)) as opened:
            kind = opened.format or ""
    except (UnidentifiedImageError, OSError):
        return None
    return Document((ReceiptImage(data, MIMES.get(kind, "image/jpeg")),))


def pdf_preview(data: bytes) -> bytes | None:
    """The first page as a JPEG, to show the PDF in the Inbox; None when it can't be opened."""
    try:
        pdf = pdfium.PdfDocument(data)
    except pdfium.PdfiumError:
        return None
    try:
        return render_page(pdf[0]) if len(pdf) else None
    finally:
        pdf.close()
