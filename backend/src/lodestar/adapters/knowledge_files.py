"""A knowledge file read into chunks (#185): a PDF page by page, a Markdown file by headings.

A PDF page with a text layer is used as it is. A page without one is a scan: it is rendered to
a JPEG and read by the OCR model when there is one, or counted as unread when there is none, so
the file is read again once an OCR model is configured.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import pypdfium2 as pdfium

from lodestar.adapters.documents import render_page
from lodestar.domain.knowledge import Chunk, Page, chunk_markdown, chunk_pages

Ocr = Callable[[bytes], str]  # a page as a JPEG → its text


class PageCache(Protocol):
    """Scanned pages already read (#260): a scan cut short resumes from where it stopped."""

    def get(self, page: int) -> str | None: ...

    def put(self, page: int, text: str) -> None: ...


SUFFIXES = {".pdf", ".md"}
MIN_LETTERS = 20  # fewer letters in a page's text layer: a scan
_LETTER = re.compile(r"[^\W\d_]")


class UnreadableFile(Exception):
    """A file that gives no text. Its message is a key the UI translates."""


@dataclass(frozen=True)
class Reading:
    chunks: list[Chunk]
    pages: int | None  # None: Markdown
    unread_pages: int  # scanned pages left unread: no OCR model


def _pdf_pages(path: Path, ocr: Ocr | None, cache: PageCache | None) -> tuple[list[Page], int]:
    try:
        pdf = pdfium.PdfDocument(path)
    except pdfium.PdfiumError as error:
        raise UnreadableFile("unreadable") from error
    try:
        pages: list[Page] = []
        unread = 0
        for i in range(len(pdf)):
            page = pdf[i]
            text = page.get_textpage().get_text_bounded().replace("\r\n", "\n")
            if len(_LETTER.findall(text)) < MIN_LETTERS:
                cached = cache.get(i + 1) if cache is not None else None
                if cached is not None:
                    text = cached
                elif ocr is None:
                    unread += 1
                    continue
                else:
                    text = ocr(render_page(page))
                    if cache is not None:
                        cache.put(i + 1, text)  # kept even if a later page fails
            pages.append(Page(i + 1, text))
        return pages, unread
    finally:
        pdf.close()


def read_chunks(path: Path, ocr: Ocr | None = None, cache: PageCache | None = None) -> Reading:
    """The file's chunks; raises UnreadableFile when it gives no text at all."""
    if path.suffix.lower() == ".pdf":
        pages, unread = _pdf_pages(path, ocr, cache)
        reading = Reading(chunk_pages(pages), len(pages) + unread, unread)
    else:
        try:
            text = path.read_text(encoding="utf-8-sig")
        except (UnicodeDecodeError, OSError) as error:
            raise UnreadableFile("unreadable") from error
        reading = Reading(chunk_markdown(text), None, 0)
    if not reading.chunks:
        raise UnreadableFile("no_text")
    return reading
