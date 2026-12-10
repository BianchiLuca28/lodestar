"""A PDF with a text layer, written by hand (a few PDF objects): no PDF library needed (#186).

Used by the knowledge eval to turn the synthetic course into a real PDF, so retrieval is measured
through the same path as the user's course (text layer, headings, pages), and by the tests.
Each string is a line of Helvetica; a longer one is wrapped. A page with no lines is blank, which
is a scan as far as the text layer goes.
"""

import textwrap

WRAP = 95  # characters per line at 10 pt on A4
TOP, LEADING, BOTTOM = 790, 14, 40  # points
MAX_LINES = (TOP - BOTTOM) // LEADING


def _pdf_string(value: str) -> bytes:
    raw = value.encode("cp1252")
    return raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def _lines(strings: list[str]) -> list[str]:
    out: list[str] = []
    for s in strings:
        out += textwrap.wrap(s, WRAP) or [""]
    return out


def text_pdf(pages: list[list[str]]) -> bytes:
    """The pages as a PDF; raises ValueError when a page does not fit on one A4 sheet."""
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b"",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica"
               b" /Encoding /WinAnsiEncoding >>"]  # fmt: skip
    kids = []
    for number, strings in enumerate(pages, start=1):
        lines = _lines(strings)
        if len(lines) > MAX_LINES:
            raise ValueError(f"page {number} has {len(lines)} lines, at most {MAX_LINES} fit")
        stream = b"".join(
            b"BT /F1 10 Tf 50 %d Td (%s) Tj ET\n" % (TOP - LEADING * i, _pdf_string(line))
            for i, line in enumerate(lines)
            if line
        )
        objects.append(b"<< /Length %d >>\nstream\n%sendstream" % (len(stream), stream))
        objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents %d 0 R"
                       b" /Resources << /Font << /F1 3 0 R >> >> >>" % len(objects))  # fmt: skip
        kids.append(len(objects))
    refs = b" ".join(b"%d 0 R" % k for k in kids)
    objects[1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (refs, len(kids))
    out, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1, xref)  # fmt: skip
    return out
