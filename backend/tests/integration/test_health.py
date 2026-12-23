from importlib.metadata import version
from typing import Any

import httpx
import pytest
import respx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from lodestar.adapters.embeddings import HashingEmbedder

TEST_LLM_URL = "http://llm.test:11434"  # matches the settings fixture in conftest.py

MODELS_URL = f"{TEST_LLM_URL}/v1/models"


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


@respx.mock
def test_health_reports_ok_version_llm_and_database(client: TestClient) -> None:
    respx.get(MODELS_URL).mock(return_value=httpx.Response(200, json={"data": []}))

    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "version": version("lodestar"),
        "llm": {"reachable": True, "base_url": TEST_LLM_URL},
        "database": {"reachable": True, "revision": "0037"},
        "backup": {"enabled": True, "last_backup": None, "folder": "backups", "error": None},
        "telegram": {
            "enabled": False,
            "source": "polling",
            "last_poll": None,
            "gap_warning": False,
            "relay_last_read": None,
            "relay_error": None,
            "relay_reachable": None,
        },  # fmt: skip
        "problems": [],  # started normally (#259)
        "jobs": [],  # nothing has run yet: no lifespan in this test (#261)
    }


@respx.mock
def test_health_reports_llm_unreachable_when_connection_refused(client: TestClient) -> None:
    respx.get(MODELS_URL).mock(side_effect=httpx.ConnectError("refused"))

    body = client.get("/api/health").json()

    assert body["status"] == "ok"
    assert body["llm"] == {"reachable": False, "base_url": TEST_LLM_URL}


@respx.mock
def test_health_reports_llm_unreachable_on_timeout(client: TestClient) -> None:
    respx.get(MODELS_URL).mock(side_effect=httpx.ReadTimeout("slow"))

    assert client.get("/api/health").json()["llm"]["reachable"] is False


@respx.mock
def test_health_reports_llm_unreachable_on_error_status(client: TestClient) -> None:
    respx.get(MODELS_URL).mock(return_value=httpx.Response(500))

    assert client.get("/api/health").json()["llm"]["reachable"] is False


def test_health_schema_is_in_openapi(app: FastAPI) -> None:
    schemas = app.openapi()["components"]["schemas"]

    assert {"HealthResponse", "LlmStatus", "DatabaseStatus"} <= schemas.keys()


@respx.mock
def test_health_warns_when_the_last_telegram_poll_is_over_a_day_old(
    example_config: Any, settings: Any
) -> None:
    from dataclasses import replace
    from datetime import UTC, datetime, timedelta

    from lodestar.adapters.db.inbound_repo import InboundRepository
    from lodestar.main import create_app

    respx.get(MODELS_URL).mock(return_value=httpx.Response(200, json={"data": []}))
    app = create_app(
        example_config,
        replace(settings, telegram_bot_token="t", telegram_user_id=42),
        HashingEmbedder(),
    )
    old = datetime.now(UTC) - timedelta(hours=30)
    InboundRepository(app.state.engine).set_last_poll_at(old)

    body = TestClient(app).get("/api/health").json()  # no lifespan: the poller does not start
    assert body["telegram"]["enabled"] is True
    assert body["telegram"]["gap_warning"] is True


@respx.mock
def test_health_reports_the_relay_and_no_gap_warning_in_relay_mode(
    example_config: Any, settings: Any
) -> None:
    from dataclasses import replace
    from datetime import UTC, datetime, timedelta

    from lodestar.adapters.db.inbound_repo import InboundRepository
    from lodestar.main import create_app

    respx.get(MODELS_URL).mock(return_value=httpx.Response(200, json={"data": []}))
    from lodestar.config.models import TelegramConfig

    settings_yaml = example_config.settings.model_copy(
        update={"telegram": TelegramConfig(source="relay")}
    )
    config = example_config.model_copy(update={"settings": settings_yaml})
    relay = replace(settings, telegram_bot_token="t", telegram_user_id=42,
                    relay_url="https://r.test", relay_key="k")  # fmt: skip
    app = create_app(config, relay, HashingEmbedder())
    repo = InboundRepository(app.state.engine)
    repo.set_last_poll_at(datetime.now(UTC) - timedelta(hours=30))  # from earlier polling
    read = datetime.now(UTC) - timedelta(seconds=40)
    repo.relay_read(read)

    status = TestClient(app).get("/api/health").json()["telegram"]
    assert status["source"] == "relay" and status["gap_warning"] is False
    assert status["relay_reachable"] is True and status["relay_error"] is None
    assert datetime.fromisoformat(status["relay_last_read"]) == read

    repo.relay_failed("ConnectError: relay unreachable")
    status = TestClient(app).get("/api/health").json()["telegram"]
    assert status["relay_reachable"] is False and "unreachable" in status["relay_error"]

    missing = create_app(config, replace(relay, relay_key=None), HashingEmbedder())
    status = TestClient(missing).get("/api/health").json()["telegram"]
    assert status["relay_reachable"] is False and "LODESTAR_RELAY_KEY" in status["relay_error"]
