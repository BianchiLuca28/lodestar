from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel

from lodestar.adapters.embeddings import HashingEmbedder
from lodestar.config.loader import load_config
from lodestar.config.models import AppConfig
from lodestar.config.settings import Settings
from lodestar.main import create_app


class NoPrices:
    """Tests never reach Yahoo: the app's price provider answers nothing."""

    def daily_closes(self, symbol: str, start: date, end: date) -> list[tuple[date, Decimal]]:
        return []


class ModelOff(GenericFakeChatModel):
    """Tests never reach a model server: the chat model is off unless a test scripts one."""

    def invoke(self, input: Any, *args: Any, **kwargs: Any) -> Any:  # noqa: A002
        raise ConnectionError("no model server in tests")


EXAMPLE = Path(__file__).parents[2] / "config.example"
TEST_LLM_URL = "http://llm.test:11434"


@pytest.fixture
def example_config() -> AppConfig:
    return load_config(EXAMPLE)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """Settings pointing at a fresh temporary data dir, so each test gets its own SQLite file."""
    return Settings(
        llm_base_url=TEST_LLM_URL,
        data_dir=tmp_path / "data",
        knowledge_dir=tmp_path / "knowledge",  # never the real knowledge/
    )


@pytest.fixture
def app(example_config: AppConfig, settings: Settings) -> FastAPI:
    return create_app(
        example_config,
        settings,
        HashingEmbedder(),
        {"yfinance": NoPrices(), "borsa_italiana": NoPrices()},
        chat=ModelOff(messages=iter([])),
    )


def _pdf_string(value: str) -> bytes:
    raw = value.encode("cp1252")
    return raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def make_text_pdf(pages: list[list[str]]) -> bytes:
    """A PDF with a text layer, one line of Helvetica per string; a page with no lines is blank
    (a scan as far as the text layer goes). Written by hand, as scripts/gen_receipts.py does."""
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b"",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica"
               b" /Encoding /WinAnsiEncoding >>"]  # fmt: skip
    kids = []
    for lines in pages:
        stream = b"".join(b"BT /F1 11 Tf 60 %d Td (%s) Tj ET\n" % (780 - 16 * i, _pdf_string(t))
                          for i, t in enumerate(lines))  # fmt: skip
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


@pytest.fixture
def text_pdf() -> Any:
    return make_text_pdf
