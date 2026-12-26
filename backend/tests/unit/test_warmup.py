"""The chat and parse models are loaded at startup, so a first question isn't cut by its
timeout while the model loads (#262)."""

import logging
from typing import Any

import pytest

from lodestar.config.settings import Endpoint
from lodestar.jobs.warmup import WARMUP_TIMEOUT_S, warm_up


class Fake:
    def __init__(self, name: str, asked: list[str], broken: set[str]) -> None:
        self.name, self.asked, self.broken = name, asked, broken

    def invoke(self, text: str, **kwargs: Any) -> str:
        self.asked.append(self.name)
        if self.name in self.broken:
            raise ConnectionError("connection refused")
        return "ok"


def maker(asked: list[str], timeouts: list[float], broken: set[str] = set()) -> Any:  # noqa: B006
    def make(endpoint: Endpoint, timeout: float) -> Fake:
        timeouts.append(timeout)
        return Fake(endpoint.name, asked, broken)

    return make


def test_each_model_is_asked_once_with_parse_last() -> None:
    asked: list[str] = []
    timeouts: list[float] = []
    warmed = warm_up(Endpoint("qwen-chat", "http://ollama"), Endpoint("qwen-parse", "http://ollama"),
                     make=maker(asked, timeouts))  # fmt: skip
    assert asked == warmed == ["qwen-chat", "qwen-parse"]
    assert timeouts == [WARMUP_TIMEOUT_S] * 2


def test_the_same_model_for_both_is_asked_once() -> None:
    asked: list[str] = []
    warm_up(
        Endpoint("qwen", "http://ollama"), Endpoint("qwen", "http://ollama"), make=maker(asked, [])
    )
    assert asked == ["qwen"]


def test_a_model_that_fails_is_logged_and_the_next_one_still_loads(
    caplog: pytest.LogCaptureFixture,
) -> None:
    asked: list[str] = []
    with caplog.at_level(logging.INFO, logger="lodestar"):
        warmed = warm_up(Endpoint("qwen-chat", "http://ollama"), Endpoint("qwen-parse", "http://ollama"),
                         make=maker(asked, [], broken={"qwen-chat"}))  # fmt: skip
    assert asked == ["qwen-chat", "qwen-parse"] and warmed == ["qwen-parse"]
    warnings = [r for r in caplog.records if r.levelname == "WARNING"]
    assert len(warnings) == 1 and "qwen-chat" in warnings[0].getMessage()
    assert warnings[0].exc_info is None


def test_the_same_name_on_two_servers_is_loaded_on_each() -> None:
    asked: list[str] = []
    warm_up(Endpoint("qwen", "http://basalt"), Endpoint("qwen", "http://ollama"),
            make=maker(asked, []))  # fmt: skip
    assert asked == ["qwen", "qwen"]
