"""Telegram errors never reveal the bot token, and harmless ones stay quiet (#244)."""

import logging

import httpx
import pytest
import respx

from lodestar.adapters.telegram import HttpTelegramClient, TelegramError
from lodestar.jobs.telegram_drafts import best_effort

TOKEN = "123456:SECRET-token-value"
BOT = f"https://api.telegram.org/bot{TOKEN}"


def refuse(method: str, description: str) -> None:
    respx.post(f"{BOT}/{method}").mock(
        return_value=httpx.Response(400, json={"ok": False, "description": description})
    )


@respx.mock
def test_an_error_names_the_method_and_reason_never_the_token() -> None:
    refuse("sendMessage", "Bad Request: chat not found")
    with pytest.raises(TelegramError) as raised:
        HttpTelegramClient(TOKEN).send_message(1, "x")
    error = raised.value
    assert (error.method, error.status) == ("sendMessage", 400)
    assert "chat not found" in str(error) and TOKEN not in str(error)
    assert error.__cause__ is None and error.__suppress_context__  # no URL in the traceback


@respx.mock
def test_a_download_error_never_shows_the_file_address() -> None:
    respx.post(f"{BOT}/getFile").mock(
        return_value=httpx.Response(200, json={"ok": True, "result": {"file_path": "p/a.jpg"}})
    )
    respx.get(f"https://api.telegram.org/file/bot{TOKEN}/p/a.jpg").mock(
        return_value=httpx.Response(502)
    )
    with pytest.raises(TelegramError) as raised:
        HttpTelegramClient(TOKEN).download_file("f")
    assert TOKEN not in str(raised.value)


@respx.mock
def test_an_unchanged_edit_and_an_old_button_answer_are_not_errors() -> None:
    # The relay already answered the press, and a second press shows the same outcome again.
    refuse("editMessageText", "Bad Request: message is not modified: specified new message ...")
    refuse("answerCallbackQuery", "Bad Request: query is too old and response timeout expired")
    client = HttpTelegramClient(TOKEN)
    client.edit_message_text(1, 2, "❌ Rifiutata")
    client.answer_callback_query("cb", "Bozza già rifiutata")


@respx.mock
def test_a_failed_reply_is_one_log_line_without_the_token(
    caplog: pytest.LogCaptureFixture,
) -> None:
    refuse("sendMessage", "Bad Request: chat not found")
    with caplog.at_level(logging.WARNING):
        assert best_effort(HttpTelegramClient(TOKEN).send_message, 1, "x") is False
    assert TOKEN not in caplog.text and "chat not found" in caplog.text
    assert all(record.exc_info is None for record in caplog.records)


def test_httpx_never_logs_request_addresses() -> None:
    import lodestar.main  # noqa: F401  (sets the levels at import)

    for name in ("httpx", "httpcore"):
        assert logging.getLogger(name).getEffectiveLevel() >= logging.WARNING


@respx.mock
def test_a_429_carries_telegrams_retry_after() -> None:
    respx.post(f"{BOT}/getUpdates").mock(
        return_value=httpx.Response(
            429,
            json={
                "ok": False,
                "description": "Too Many Requests: retry after 42",
                "parameters": {"retry_after": 42},
            },
        )
    )
    with pytest.raises(TelegramError) as raised:
        HttpTelegramClient(TOKEN).get_updates(None, 0)
    assert (raised.value.status, raised.value.retry_after) == (429, 42)
