"""The chat model adapter (invariant 4)."""

from langchain_openai import ChatOpenAI

from lodestar.adapters.llm import chat_model


def test_the_model_reports_token_usage_when_streaming_too() -> None:
    model = chat_model("http://127.0.0.1:11434", "gpt-oss:20b")
    assert isinstance(model, ChatOpenAI)
    assert model.openai_api_base == "http://127.0.0.1:11434/v1"
    assert model.stream_usage is True  # the step log's tokens (#190)


def bodies(effort: str | None) -> list[dict[str, object]]:
    """The request bodies a model built with this effort sends (no network)."""
    import json

    import httpx

    sent: list[dict[str, object]] = []

    def answer(request: httpx.Request) -> httpx.Response:
        sent.append({"url": str(request.url), **json.loads(request.content)})
        reply = {"id": "x", "object": "chat.completion", "created": 0, "model": "m",
                 "choices": [{"index": 0, "finish_reason": "stop",
                              "message": {"role": "assistant", "content": "ok"}}]}  # fmt: skip
        return httpx.Response(200, json=reply)

    model = chat_model("http://basalt.test:8081", "qwen4", reasoning_effort=effort,
                       transport=httpx.MockTransport(answer))  # fmt: skip
    model.invoke("ciao")
    return sent


def test_reasoning_effort_is_sent_only_when_set() -> None:
    [with_effort] = bodies("none")
    assert with_effort["reasoning_effort"] == "none"
    assert with_effort["url"] == "http://basalt.test:8081/v1/chat/completions"
    [without] = bodies(None)
    assert "reasoning_effort" not in without
