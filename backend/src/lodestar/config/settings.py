"""Runtime settings: config/settings.yaml plus environment overrides."""

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from lodestar.config.models import AppConfig, ModelConfig

CONFIG_DIR_ENV = "LODESTAR_CONFIG_DIR"
DATA_DIR_ENV = "LODESTAR_DATA_DIR"
KNOWLEDGE_DIR_ENV = "LODESTAR_KNOWLEDGE_DIR"
MANUAL_DIR_ENV = "LODESTAR_MANUAL_DIR"
# The user's manual (#194): in the repository next to the backend; Docker copies it to /app/manual.
DEFAULT_MANUAL_DIR = Path(__file__).resolve().parents[4] / "docs" / "manual"
EXAMPLE_DIR_ENV = "LODESTAR_EXAMPLE_CONFIG_DIR"
# The fake persona's config (#196), copied at a first start without config/.
# Docker sets it to /app/config.example.
DEFAULT_EXAMPLE_DIR = Path(__file__).resolve().parents[4] / "config.example"
LLM_URL_ENV = "LODESTAR_LLM_BASE_URL"
BOT_TOKEN_ENV = "LODESTAR_TELEGRAM_BOT_TOKEN"
BOT_USER_ENV = "LODESTAR_TELEGRAM_USER_ID"
# The Telegram relay (ADR 0035): its function URL and the secret Telegram sends it.
RELAY_URL_ENV = "LODESTAR_RELAY_URL"
RELAY_WEBHOOK_SECRET_ENV = "LODESTAR_RELAY_WEBHOOK_SECRET"
RELAY_KEY_ENV = "LODESTAR_RELAY_KEY"  # the app's key for GET /inbound and the ack


@dataclass(frozen=True)
class Endpoint:
    """Where one task's model runs (#273): its name, server and reasoning effort."""

    name: str
    base_url: str
    reasoning_effort: str | None = None


@dataclass(frozen=True)
class Settings:
    llm_base_url: str
    data_dir: Path = field(default=Path("data"))
    knowledge_dir: Path = field(default=Path("knowledge"))  # the course material, read only
    manual_dir: Path = field(default=DEFAULT_MANUAL_DIR)  # Lodestar's manual, read only
    # Secrets come from the environment (.env), never from config files.
    telegram_bot_token: str | None = None
    telegram_user_id: int | None = None
    relay_url: str | None = None
    relay_webhook_secret: str | None = None
    relay_key: str | None = None

    def endpoint(self, model: ModelConfig, name: str | None = None) -> Endpoint:
        """The model's own address, else the default (`llm.base_url`, or Docker's override).
        `name` replaces the model on the same server (the evals' --model)."""
        base_url = (model.base_url or self.llm_base_url).rstrip("/")
        return Endpoint(name or model.name, base_url, model.reasoning_effort)

    @property
    def telegram_enabled(self) -> bool:
        return bool(self.telegram_bot_token) and self.telegram_user_id is not None

    def relay_missing(self) -> list[str]:
        """What `.env` still needs for `telegram.source: relay` (#243); empty when ready."""
        needed = ((RELAY_URL_ENV, self.relay_url), (RELAY_KEY_ENV, self.relay_key))
        return [name for name, value in needed if not value]

    @classmethod
    def from_config(cls, config: AppConfig, environ: Mapping[str, str] = os.environ) -> "Settings":
        # Docker overrides the URL to reach Ollama on the host (host.docker.internal).
        base_url = environ.get(LLM_URL_ENV) or config.settings.llm.base_url
        return cls(
            llm_base_url=base_url.rstrip("/"),
            data_dir=Path(environ.get(DATA_DIR_ENV, "data")),
            knowledge_dir=Path(environ.get(KNOWLEDGE_DIR_ENV, "knowledge")),
            manual_dir=Path(environ.get(MANUAL_DIR_ENV) or DEFAULT_MANUAL_DIR),
            telegram_bot_token=environ.get(BOT_TOKEN_ENV) or None,
            telegram_user_id=int(user) if (user := environ.get(BOT_USER_ENV)) else None,
            relay_url=environ.get(RELAY_URL_ENV) or None,
            relay_webhook_secret=environ.get(RELAY_WEBHOOK_SECRET_ENV) or None,
            relay_key=environ.get(RELAY_KEY_ENV) or None,
        )

    @staticmethod
    def config_dir() -> Path:
        return Path(os.environ.get(CONFIG_DIR_ENV, "config"))

    @staticmethod
    def example_config_dir() -> Path:
        return Path(os.environ.get(EXAMPLE_DIR_ENV) or DEFAULT_EXAMPLE_DIR)
