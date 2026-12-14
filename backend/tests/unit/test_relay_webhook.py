"""`make relay-webhook` (#242): points Telegram at the relay, or back to polling."""

from typing import Any

import pytest

from lodestar.config.settings import Settings
from lodestar.jobs.relay_webhook import ALLOWED_UPDATES, switch


class FakeTelegram:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def set_webhook(self, url: str, secret: str, allowed: list[str]) -> None:
        self.calls.append(("setWebhook", {"url": url, "secret": secret, "allowed": allowed}))

    def delete_webhook(self) -> None:
        self.calls.append(("deleteWebhook", {}))


def settings(url: str | None = "https://abc.lambda-url.eu-central-1.on.aws/",
             secret: str | None = "s3cret") -> Settings:  # fmt: skip
    return Settings(llm_base_url="http://x", telegram_bot_token="t", telegram_user_id=1,
                    relay_url=url, relay_webhook_secret=secret)  # fmt: skip


def test_relay_points_telegram_at_the_function_url_with_the_secret() -> None:
    telegram = FakeTelegram()
    message = switch("relay", settings(), telegram)
    assert telegram.calls == [("setWebhook", {
        "url": "https://abc.lambda-url.eu-central-1.on.aws/telegram",
        "secret": "s3cret",
        "allowed": ["message", "edited_message", "callback_query"],
    })]  # fmt: skip
    assert ALLOWED_UPDATES == ["message", "edited_message", "callback_query"]
    assert "relay" in message


def test_polling_removes_the_webhook() -> None:
    telegram = FakeTelegram()
    switch("polling", settings(url=None, secret=None), telegram)
    assert telegram.calls == [("deleteWebhook", {})]


@pytest.mark.parametrize("url, secret", [(None, "s"), ("https://x/", None), ("http://x/", "s")])
def test_relay_needs_an_https_url_and_the_secret(url: str | None, secret: str | None) -> None:
    telegram = FakeTelegram()
    with pytest.raises(SystemExit):
        switch("relay", settings(url, secret), telegram)
    assert telegram.calls == []


def test_an_unknown_mode_is_refused() -> None:
    with pytest.raises(SystemExit):
        switch("webhook", settings(), FakeTelegram())


def test_the_relay_settings_come_from_the_environment(example_config: Any) -> None:
    env = {"LODESTAR_RELAY_URL": "https://r/", "LODESTAR_RELAY_WEBHOOK_SECRET": "w"}
    loaded = Settings.from_config(example_config, env)
    assert loaded.relay_url == "https://r/" and loaded.relay_webhook_secret == "w"
    assert Settings.from_config(example_config, {}).relay_url is None
