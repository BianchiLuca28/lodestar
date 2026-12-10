from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel

from lodestar.adapters.embeddings import HashingEmbedder
from lodestar.ai.evals.text_pdf import text_pdf as text_pdf_bytes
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


@pytest.fixture
def text_pdf() -> Any:
    return text_pdf_bytes
