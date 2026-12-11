"""Every review note has its Italian text in the Inbox and in the bot (#209)."""

import json
import re
from pathlib import Path

from lodestar.domain.review_notes import CODES, note
from lodestar.jobs.telegram_notes import LINE_ERRORS, TEXTS, italian

ROOT = Path(__file__).resolve().parents[3]


def _i18n(language: str) -> dict[str, str]:
    data = json.loads((ROOT / "frontend" / "src" / "i18n" / f"{language}.json").read_text("utf-8"))
    review: dict[str, str] = data["inbox"]["review"]
    return review


def test_every_code_has_a_bot_text_and_an_inbox_text_with_the_same_values() -> None:
    assert set(TEXTS) == set(CODES)
    for language in ("it", "en"):
        texts = _i18n(language)
        assert sorted(set(CODES) - set(texts)) == []
        for code, values in CODES.items():
            assert set(re.findall(r"\{\{(\w+)\}\}", texts[code])) == set(values), (language, code)
    for code, values in CODES.items():
        assert set(re.findall(r"\{(\w+)\}", TEXTS[code])) == set(values), code


def test_the_bot_and_the_inbox_say_the_same_in_italian() -> None:
    inbox = _i18n("it")
    for code, text in TEXTS.items():
        assert inbox[code] == re.sub(r"\{(\w+)\}", r"{{\1}}", text), code


def test_every_ledger_check_a_parsed_line_can_fail_has_its_text() -> None:
    ledger = (ROOT / "backend" / "src" / "lodestar" / "domain" / "ledger.py").read_text("utf-8")
    keys = set(re.findall(r'FieldError\(\s*"(error\.\w+)"', ledger))
    assert keys and keys <= set(LINE_ERRORS)


def test_values_read_in_italian() -> None:
    assert italian(note("receipt_lines_total", drafted="1234.5", total="15")) == (
        "Le righe sommano 1.234,50 €, il documento dice 15,00 €."
    )
    assert italian(note("future_date", line=1, date="2026-12-20", today="2026-12-11")) == (
        "Riga 1: la data 20/12/2026 è nel futuro."
    )
    assert italian(note("invalid_line", line=2, error="error.unknownCategory", detail="x")) == (
        "Riga 2: categoria sconosciuta."
    )
    assert italian(note("text", text="line 1: old note")) == "line 1: old note"
