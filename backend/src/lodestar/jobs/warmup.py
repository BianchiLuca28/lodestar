"""Models loaded at startup (#262): Ollama loads a model on its first call, which can take
longer than a question's timeout. One one-token call to each, with a long timeout, right after
startup; the chat model first and the parse model last, so the one Telegram needs stays loaded.
Through the same OpenAI-compatible endpoint as every call, so it works with any engine."""

import logging
from collections.abc import Callable
from typing import Any

from lodestar.adapters.job_status import describe
from lodestar.adapters.llm import chat_model

log = logging.getLogger(__name__)

WARMUP_TIMEOUT_S = 300.0
WARMUP_DELAY_S = 5  # after startup, so the app answers first


def warm_up(
    base_url: str,
    chat: str,
    parse: str,
    make: Callable[[str, str, float], Any] = chat_model,
) -> list[str]:
    """Loads each distinct model once; returns the ones that answered. Never raises."""
    warmed = []
    for name in dict.fromkeys([chat, parse]):  # distinct, in order: parse last
        try:
            make(base_url, name, WARMUP_TIMEOUT_S).invoke("ok", max_tokens=1)
        except Exception as error:
            log.warning("model %s not loaded at startup: %s", name, describe(error))
            continue
        log.info("model %s loaded", name)
        warmed.append(name)
    return warmed
