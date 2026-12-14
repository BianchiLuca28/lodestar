"""`make relay-webhook MODE=relay|polling` (#242, ADR 0035): where Telegram delivers updates.

`relay` points Telegram's webhook at the relay's function URL with the webhook secret; updates
still pending on Telegram go there too, so none is lost. `polling` removes the webhook, so the
app can read `getUpdates` again. Run it only with the user's OK: it changes how the bot works.
"""

import argparse
import sys
from typing import Protocol

from lodestar.adapters.telegram import HttpTelegramClient
from lodestar.config.loader import load_config
from lodestar.config.settings import Settings

ALLOWED_UPDATES = ["message", "edited_message", "callback_query"]


class Webhooks(Protocol):
    def set_webhook(self, url: str, secret: str, allowed: list[str]) -> None: ...
    def delete_webhook(self) -> None: ...


def switch(mode: str, settings: Settings, telegram: Webhooks) -> str:
    """Points Telegram at the relay or back to polling; what it did, in words."""
    if mode == "polling":
        telegram.delete_webhook()
        return (
            "Telegram is back to polling: the app reads getUpdates (set telegram.source: polling)."
        )
    if mode != "relay":
        sys.exit(f"MODE must be relay or polling, not {mode!r}")
    url, secret = settings.relay_url, settings.relay_webhook_secret
    if not url or not url.startswith("https://") or not secret:
        sys.exit(
            "Set LODESTAR_RELAY_URL (https://…) and LODESTAR_RELAY_WEBHOOK_SECRET in .env first"
        )
    telegram.set_webhook(f"{url.rstrip('/')}/telegram", secret, ALLOWED_UPDATES)
    return "Telegram now delivers to the relay (set telegram.source: relay)."


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["relay", "polling"])
    args = parser.parse_args(argv)
    settings = Settings.from_config(load_config(Settings.config_dir()))
    if not settings.telegram_bot_token:
        sys.exit("Set LODESTAR_TELEGRAM_BOT_TOKEN in .env first")
    print(switch(args.mode, settings, HttpTelegramClient(settings.telegram_bot_token)))


if __name__ == "__main__":
    main()
