"""Knowledge documents split into sections and chunks, in code (#185)."""

from lodestar.domain.knowledge import (
    Page,
    chunk_markdown,
    chunk_pages,
    estimate_tokens,
    is_heading,
)


def _words(n: int, word: str = "risparmio") -> str:
    return " ".join(f"{word}{i}" for i in range(n))


def test_headings_are_numbered_or_all_capitals_not_wrapped_lines() -> None:
    assert is_heading("3.2 Il piano di accumulo")
    assert is_heading("4. Obbligazioni")
    assert is_heading("CAPITOLO 2 - IL FONDO EMERGENZA")
    assert not is_heading("il rendimento netto si ottiene togliendo le tasse")  # a wrapped line
    assert not is_heading("2027")  # a year, not a section
    assert not is_heading("1.500 euro al mese sono una buona base di partenza per chi inizia")
    # A wrapped line of body text that happens to start with a number: long, or ends a sentence.
    assert not is_heading(
        "30 anni di versamenti costanti producono un capitale molto più grande di"
    )
    assert not is_heading("12 mesi.")
    assert not is_heading("6 mesi di spese:")


def test_pdf_pages_become_sections_that_may_span_pages() -> None:
    pages = [
        Page(1, "1. Il fondo emergenza\nServono sei mesi di spese.\n\nTienilo liquido."),
        Page(2, "Continua dal capitolo uno.\n2. Le obbligazioni\nUn BTP paga cedole."),
    ]
    chunks = chunk_pages(pages)

    assert [(c.section, c.page_from, c.page_to) for c in chunks] == [
        ("1. Il fondo emergenza", 1, 2),
        ("2. Le obbligazioni", 2, 2),
    ]
    assert "Tienilo liquido." in chunks[0].text and "Continua dal capitolo uno." in chunks[0].text
    assert chunks[1].text == "Un BTP paga cedole."
    assert [c.ordinal for c in chunks] == [0, 1]


def test_text_before_the_first_heading_has_no_section() -> None:
    [chunk] = chunk_pages([Page(1, "Introduzione senza titolo.")])
    assert chunk.section is None and chunk.page_from == 1


def test_long_sections_are_cut_near_the_size_with_overlap_never_inside_a_word() -> None:
    paragraphs = "\n\n".join(_words(60, f"p{n}w") + "." for n in range(20))  # ~20 × 60 words
    chunks = chunk_pages([Page(1, "1. Lungo\n" + paragraphs)], max_tokens=500, overlap=0.15)

    assert len(chunks) > 2
    for chunk in chunks:
        assert estimate_tokens(chunk.text) <= 500
        assert not chunk.text.startswith(" ") and chunk.section == "1. Lungo"
    for before, after in zip(chunks, chunks[1:], strict=False):
        tail = before.text.split()[-5:]
        assert " ".join(tail) in after.text  # the next chunk repeats the end of the one before
    every = {w for c in chunks for w in c.text.split()}
    assert {"p0w0", "p19w59."} <= every  # nothing lost


def test_a_paragraph_longer_than_a_chunk_is_split_by_sentences_then_words() -> None:
    giant = _words(900) + "."  # one sentence of ~900 words, no paragraph breaks
    chunks = chunk_pages([Page(3, giant)], max_tokens=500, overlap=0.15)
    assert len(chunks) >= 3 and all(estimate_tokens(c.text) <= 500 for c in chunks)
    assert all(c.page_from == 3 for c in chunks)


def test_markdown_sections_keep_their_heading_path() -> None:
    text = (
        "Intro.\n\n# Obbligazioni\n\nI BTP.\n\n## Cedole\n\nPagate ogni sei mesi.\n\n"
        "# ETF\n\nUn ETF replica un indice.\n"
    )
    chunks = chunk_markdown(text)
    assert [(c.section, c.text) for c in chunks] == [
        (None, "Intro."),
        ("Obbligazioni", "I BTP."),
        ("Obbligazioni › Cedole", "Pagate ogni sei mesi."),
        ("ETF", "Un ETF replica un indice."),
    ]
    assert all(c.page_from is None for c in chunks)


def test_empty_pages_and_sections_make_no_chunks() -> None:
    assert chunk_pages([Page(1, "   "), Page(2, "")]) == []
    assert chunk_markdown("# Solo titolo\n") == []
