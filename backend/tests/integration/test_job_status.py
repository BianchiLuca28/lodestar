"""Calm errors (#261): a dependency that's down is retried with a growing wait, Telegram's
429 is honoured, and /api/health lists each job's last run and error."""

import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from lodestar.adapters.db.engine import make_engine, migrate
from lodestar.adapters.db.inbound_repo import InboundRepository
from lodestar.adapters.outage import Outage
from lodestar.adapters.telegram import TelegramError
from lodestar.jobs.telegram_poll import safe_poll

T0 = datetime(2026, 12, 23, 10, tzinfo=UTC)


@pytest.fixture
def engine(tmp_path: Path) -> Engine:
    db = tmp_path / "lodestar.db"
    migrate(db)
    return make_engine(db)


class Refusing:
    def __init__(self, error: Exception) -> None:
        self.error = error
        self.calls = 0

    def get_updates(self, offset: int | None, timeout: int) -> list[dict[str, Any]]:
        self.calls += 1
        raise self.error


def test_a_poll_that_fails_waits_longer_each_time_and_logs_once(
    engine: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    client = Refusing(TelegramError("getUpdates", None, "ConnectError"))
    outage = Outage("telegram")
    with caplog.at_level(logging.INFO, logger="lodestar"):
        for seconds in (0, 10, 30, 60, 89, 90):  # tries at 0, 30, 90
            safe_poll(client, InboundRepository(engine), 1, T0 + timedelta(seconds=seconds),
                      outage=outage)  # type: ignore[arg-type]  # fmt: skip
    assert client.calls == 3
    assert [r.levelname for r in caplog.records] == ["WARNING"]
    assert all(r.exc_info is None for r in caplog.records)


def test_a_429_waits_as_long_as_telegram_asks(engine: Engine) -> None:
    client = Refusing(TelegramError("getUpdates", 429, "Too Many Requests", retry_after=42))
    outage = Outage("telegram")
    safe_poll(client, InboundRepository(engine), 1, T0, outage=outage)  # type: ignore[arg-type]
    assert outage.next_try == T0 + timedelta(seconds=42)


def test_health_lists_each_job_and_what_is_failing(app: FastAPI) -> None:
    status = app.state.job_status

    def broken() -> None:
        raise OSError("disk full")

    status.run("backup", broken, now=lambda: T0)
    status.run("prices", lambda: None, now=lambda: T0)
    jobs = {j["name"]: j for j in TestClient(app).get("/api/health").json()["jobs"]}
    assert jobs["backup"]["last_error"] == "OSError: disk full"
    assert jobs["backup"]["failing_since"].startswith("2026-12-23T10:00:00")
    assert jobs["prices"]["failing_since"] is None and jobs["prices"]["last_ok"] is not None

    status.run("backup", lambda: None, now=lambda: T0 + timedelta(hours=1))
    jobs = {j["name"]: j for j in TestClient(app).get("/api/health").json()["jobs"]}
    assert jobs["backup"]["failing_since"] is None
