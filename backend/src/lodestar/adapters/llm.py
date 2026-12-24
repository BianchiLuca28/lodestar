"""The chat model behind every AI task: the configured OpenAI-compatible endpoint (invariant 4)."""

import httpx
import openai
from langchain_core.language_models import BaseChatModel
from langchain_openai import ChatOpenAI

from lodestar.adapters.retry_once import retrying_client


def chat_model(base_url: str, model: str, timeout: float = 120) -> BaseChatModel:
    # Ollama serves the OpenAI API under /v1 and ignores the key; temperature 0 for extraction.
    return ChatOpenAI(
        base_url=f"{base_url}/v1",
        model=model,
        api_key="ollama",  # type: ignore[arg-type]
        temperature=0,
        timeout=timeout,
        max_retries=0,  # one retry of our own, for connection errors and 5xx only (#262)
        http_client=retrying_client(),
        stream_usage=True,  # tokens in a streamed answer too, for the chat's step log (#190)
    )


def model_unreachable(error: BaseException) -> bool:
    """The model endpoint can't be reached at all: nothing the message did, so wait and retry.

    A refused connection or no answer, or a gateway saying the server is down (502/503). A
    timeout is not: a message that always takes too long must not block the queue (#252)."""
    if isinstance(error, openai.APITimeoutError | httpx.TimeoutException | TimeoutError):
        return False
    if isinstance(error, openai.APIConnectionError | httpx.TransportError | ConnectionError):
        return True
    return isinstance(error, openai.APIStatusError) and error.status_code in (502, 503)
