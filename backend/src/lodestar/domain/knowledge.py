"""Knowledge documents split into sections and chunks for retrieval (design §6.4, #185).

PDF pages carry no structure, so a section starts at a line shaped like a heading: numbered
("3.2 Il piano di accumulo") or all in capitals. Markdown sections are its `#` headings, kept as a
path ("Obbligazioni › Cedole"). A section is cut into chunks of about `max_tokens`, at paragraph,
then sentence, then word boundaries; each chunk repeats the end of the one before (`overlap`), so
a passage cut in two is still found whole. Tokens are estimated (about 4 characters each): the
embedding model accepts far more than a chunk, so the estimate only needs to be roughly right.
"""

import math
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

CHUNKING_VERSION = "2"  # bump when the chunks would come out different: files are re-read
MAX_TOKENS = 500
OVERLAP = 0.15
CHARS_PER_TOKEN = 4

_NUMBERED = re.compile(r"^\d{1,2}(?:\.\d{1,2})*[.)]?\s+[^\W\d_]")
_LETTER = re.compile(r"[^\W\d_]")
_MD_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_SENTENCE_END = re.compile(r"(?<=[.!?…])\s+")
MAX_HEADING = 80  # characters
MAX_NUMBERED = 70  # a numbered line longer than this is wrapped body text


@dataclass(frozen=True)
class Page:
    number: int  # 1-based
    text: str


@dataclass(frozen=True)
class Chunk:
    ordinal: int  # its place in the document
    section: str | None  # None: before the first heading
    page_from: int | None  # None: Markdown
    page_to: int | None
    text: str


@dataclass(frozen=True)
class Passage:
    """A chunk found by a search, with where it comes from (#186)."""

    file: str  # relative to knowledge/
    page_from: int | None  # None: Markdown
    page_to: int | None
    section: str | None
    text: str


@dataclass(frozen=True)
class _Unit:
    page: int | None
    text: str


def estimate_tokens(text: str) -> int:
    return math.ceil(len(text) / CHARS_PER_TOKEN)


def is_heading(line: str) -> bool:
    """A line that starts a section: numbered and short, or all in capitals."""
    s = line.strip()
    if not s or len(s) > MAX_HEADING or s.endswith((",", ";")):
        return False
    if _NUMBERED.match(s):
        return len(s) <= MAX_NUMBERED and not s.endswith((".", ":", "!", "?"))
    letters = _LETTER.findall(s)
    return len(letters) >= 4 and all(ch.isupper() for ch in letters)


def _paragraphs(lines: Iterable[str]) -> list[str]:
    """Lines joined into paragraphs; a blank line ends one."""
    out: list[str] = []
    current: list[str] = []
    for line in lines:
        if line.strip():
            current.append(line.strip())
        elif current:
            out.append(" ".join(current))
            current = []
    if current:
        out.append(" ".join(current))
    return out


def _pieces(text: str, size: int) -> list[str]:
    """Text no longer than `size` tokens per piece: by sentences, then by words."""
    if estimate_tokens(text) <= size:
        return [text]
    out: list[str] = []
    for sentence in _SENTENCE_END.split(text):
        if estimate_tokens(sentence) <= size:
            out.append(sentence)
            continue
        words: list[str] = []
        for word in sentence.split():
            if words and estimate_tokens(" ".join([*words, word])) > size:
                out.append(" ".join(words))
                words = []
            words.append(word)
        if words:
            out.append(" ".join(words))
    # Sentences back together while they fit, so a chunk is not a list of short lines.
    merged: list[str] = []
    for piece in out:
        if merged and estimate_tokens(f"{merged[-1]} {piece}") <= size:
            merged[-1] = f"{merged[-1]} {piece}"
        else:
            merged.append(piece)
    return merged


def _tail(text: str, tokens: int) -> str:
    """The last words of `text`, about `tokens` long."""
    words: list[str] = []
    for word in reversed(text.split()):
        if estimate_tokens(" ".join([word, *words])) > tokens:
            break
        words.insert(0, word)
    return " ".join(words)


def _chunks(
    section: str | None, units: Sequence[_Unit], max_tokens: int, overlap: float, first: int
) -> list[Chunk]:
    keep = int(max_tokens * overlap)
    units = [_Unit(u.page, piece) for u in units for piece in _pieces(u.text, max_tokens - keep)]
    out: list[Chunk] = []
    current: list[_Unit] = []

    def text_of(parts: Sequence[_Unit]) -> str:
        return "\n\n".join(p.text for p in parts)

    def emit() -> None:
        pages = [u.page for u in current if u.page is not None]
        out.append(Chunk(first + len(out), section, min(pages, default=None),
                         max(pages, default=None), text_of(current)))  # fmt: skip

    for unit in units:
        if current and estimate_tokens(text_of([*current, unit])) > max_tokens:
            emit()
            previous = current[-1]
            room = min(keep, max_tokens - estimate_tokens(unit.text) - 1)
            tail = _tail(text_of(current), room) if room > 0 else ""
            current = [_Unit(previous.page, tail)] if tail else []
        current.append(unit)
    if current:
        emit()
    return out


def _sections_to_chunks(
    sections: Sequence[tuple[str | None, list[_Unit]]], max_tokens: int, overlap: float
) -> list[Chunk]:
    out: list[Chunk] = []
    for title, units in sections:
        if units:
            out += _chunks(title, units, max_tokens, overlap, len(out))
    return out


def chunk_pages(
    pages: Sequence[Page], max_tokens: int = MAX_TOKENS, overlap: float = OVERLAP
) -> list[Chunk]:
    """A PDF's pages, as chunks by section, each with the pages it covers."""
    sections: list[tuple[str | None, list[_Unit]]] = [(None, [])]
    for page in pages:
        lines: list[str] = []
        for line in [*page.text.replace("\r\n", "\n").split("\n"), None]:
            if line is None or is_heading(line):  # a heading, or the page's end, ends a paragraph
                sections[-1][1].extend(_Unit(page.number, p) for p in _paragraphs(lines))
                lines = []
                if line is not None:
                    sections.append((line.strip(), []))
            else:
                lines.append(line)
    return _sections_to_chunks(sections, max_tokens, overlap)


def chunk_markdown(
    text: str, max_tokens: int = MAX_TOKENS, overlap: float = OVERLAP
) -> list[Chunk]:
    """A Markdown file, as chunks by heading, each with its heading path."""
    sections: list[tuple[str | None, list[_Unit]]] = [(None, [])]
    path: list[str] = []
    lines: list[str] = []

    def flush() -> None:
        sections[-1][1].extend(_Unit(None, p) for p in _paragraphs(lines))
        lines.clear()

    for line in text.replace("\r\n", "\n").split("\n"):
        match = _MD_HEADING.match(line)
        if match is None:
            lines.append(line)
            continue
        flush()
        level = len(match.group(1))
        path[level - 1 :] = [match.group(2)]
        sections.append((" › ".join(path), []))
    flush()
    return _sections_to_chunks(sections, max_tokens, overlap)
