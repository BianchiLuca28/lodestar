"""Review notes as codes (#209): stored as JSON, old English text still readable, and the
parser's feedback to the model unchanged word for word."""

import pytest

from lodestar.domain.review_notes import ReviewNote, combine, decode, encode, english, note


def test_notes_round_trip_through_their_stored_form() -> None:
    notes = [note("receipt_lines_total", drafted="12.00", total="15.50"), note("model_down")]
    assert decode(encode(notes)) == notes
    assert encode([]) is None and decode(None) == [] and decode("") == []


def test_a_note_written_before_codes_reads_back_as_text_one_per_line() -> None:
    old = "line 1: unknown category 'Pizza'\nline 2: date 2027-01-01 is in the future"
    assert decode(old) == [
        ReviewNote("text", {"text": "line 1: unknown category 'Pizza'"}),
        ReviewNote("text", {"text": "line 2: date 2027-01-01 is in the future"}),
    ]


def test_combine_keeps_every_note_in_order_old_and_new() -> None:
    new = encode([note("receipt_lines_day", date="2026-10-01")])
    combined = decode(combine("an old note", None, new))
    assert [n.code for n in combined] == ["text", "receipt_lines_day"]
    assert combine(None, None) is None


def test_unknown_codes_are_refused() -> None:
    with pytest.raises(ValueError, match="unknown review note"):
        note("nope")


@pytest.mark.parametrize(
    ("n", "text"),
    [
        (note("no_lines"), "no lines: the message must produce at least one line"),
        (
            note("amount_not_written", line=2, amount="12.50"),
            "line 2: amount 12.50 is not written in the message;"
            " use only the amounts the message gives",
        ),
        (
            note("future_date", line=1, date="2026-12-20", today="2026-12-11"),
            "line 1: date 2026-12-20 is in the future (today is 2026-12-11)",
        ),
        (
            note("invalid_line", line=1, error="error.unknownCategory",
                 detail="unknown category 'Pizza'"),
            "line 1: unknown category 'Pizza'",
        ),
        (
            note("unreadable_date", line=1, words="l'altro ieri sera", date="2026-12-11"),
            'line 1: could not read the date "l\'altro ieri sera"; set to 2026-12-11, check it',
        ),
    ],
)  # fmt: skip
def test_the_parser_feedback_reads_as_it_did_before_codes(n: ReviewNote, text: str) -> None:
    assert english(n) == text
