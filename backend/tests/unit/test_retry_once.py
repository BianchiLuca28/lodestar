"""A model or embedding call that fails to connect or gets a 5xx is retried once (#262)."""

from collections.abc import Callable

import httpx
import pytest

from lodestar.adapters.retry_once import RetryOnce

URL = "http://ollama.test/v1/chat/completions"
Step = Callable[[httpx.Request], httpx.Response]


def ok(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={"ok": True})


def refused(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("connection refused", request=request)


def status(code: int) -> Step:
    return lambda request: httpx.Response(code, json={"error": "x"})


def client(*steps: Step) -> tuple[httpx.Client, list[float], list[httpx.Request]]:
    queue = list(steps)
    seen: list[httpx.Request] = []
    waits: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return queue.pop(0)(request)

    transport = RetryOnce(httpx.MockTransport(handler), sleep=waits.append)
    return httpx.Client(transport=transport), waits, seen


def test_a_refused_connection_is_retried_once_after_a_short_wait() -> None:
    http, waits, seen = client(refused, ok)
    response = http.post(URL, json={"model": "m"})
    assert response.status_code == 200 and len(seen) == 2 and waits == [1.0]
    assert seen[1].content == seen[0].content  # the same body sent again


def test_a_5xx_is_retried_once() -> None:
    http, _, seen = client(status(500), ok)
    assert http.post(URL, json={}).status_code == 200 and len(seen) == 2


def test_two_failures_give_the_error() -> None:
    http, _, seen = client(refused, refused)
    with pytest.raises(httpx.ConnectError):
        http.post(URL, json={})
    assert len(seen) == 2
    http, _, seen = client(status(503), status(503))
    assert http.post(URL, json={}).status_code == 503 and len(seen) == 2


def test_a_read_timeout_or_a_4xx_is_not_retried() -> None:
    def slow(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("took too long", request=request)

    http, _, seen = client(slow, ok)
    with pytest.raises(httpx.ReadTimeout):
        http.post(URL, json={})
    assert len(seen) == 1
    http, _, seen = client(status(400), ok)
    assert http.post(URL, json={}).status_code == 400 and len(seen) == 1


def test_the_chat_model_and_the_embedder_use_it() -> None:
    from lodestar.adapters.embeddings import OpenAICompatEmbedder
    from lodestar.adapters.llm import chat_model

    chat = chat_model("http://ollama.test", "m")
    transport = chat.root_client._client._transport  # type: ignore[attr-defined]
    assert isinstance(transport, RetryOnce)
    embedder = OpenAICompatEmbedder("http://ollama.test", "bge-m3")
    inner = embedder._client.client._client._client._transport  # type: ignore[attr-defined]
    assert isinstance(inner, RetryOnce)
