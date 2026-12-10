"""The chat model adapter (invariant 4)."""

from langchain_openai import ChatOpenAI

from lodestar.adapters.llm import chat_model


def test_the_model_reports_token_usage_when_streaming_too() -> None:
    model = chat_model("http://127.0.0.1:11434", "gpt-oss:20b")
    assert isinstance(model, ChatOpenAI)
    assert model.openai_api_base == "http://127.0.0.1:11434/v1"
    assert model.stream_usage is True  # the step log's tokens (#190)
