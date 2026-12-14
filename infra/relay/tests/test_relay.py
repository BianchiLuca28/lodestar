"""The relay's Lambda function (#241, ADR 0035), against an in-memory table: no AWS."""

import base64
import json
from pathlib import Path
from typing import Any

import pytest

import relay

SECRET = "webhook-secret"
KEY = "app-key"
USER = 4242
NOW = 1_800_000_000


class FakeTable:
    def __init__(self) -> None:
        self.rows: dict[int, dict[str, Any]] = {}

    def put_new(self, item: dict[str, Any]) -> bool:
        if item["update_id"] in self.rows:
            return False
        self.rows[item["update_id"]] = item
        return True

    def list_oldest(self, limit: int) -> list[dict[str, Any]]:
        return [self.rows[k] for k in sorted(self.rows)][:limit]

    def delete(self, update_id: int) -> None:
        self.rows.pop(update_id, None)


@pytest.fixture
def table(monkeypatch: pytest.MonkeyPatch) -> FakeTable:
    fake = FakeTable()
    monkeypatch.setattr(
        relay, "_secrets", lambda: {"webhook": SECRET, "app": KEY, "user": str(USER)}
    )
    monkeypatch.setenv("TABLE_NAME", "inbound")
    monkeypatch.setattr(relay, "_table", lambda: fake)
    monkeypatch.setattr(relay, "_now", lambda: NOW)
    return fake


def event(method: str, path: str, body: Any = None, headers: dict[str, str] | None = None,
          encode: bool = False) -> dict[str, Any]:  # fmt: skip
    raw = json.dumps(body) if body is not None else ""
    return {
        "rawPath": path,
        "requestContext": {"http": {"method": method}},
        "headers": headers or {},
        "body": base64.b64encode(raw.encode()).decode() if encode else raw,
        "isBase64Encoded": encode,
    }


def message(update_id: int, user: int = USER, text: str = "pizza 10") -> dict[str, Any]:
    return {
        "update_id": update_id,
        "message": {"message_id": 1, "from": {"id": user}, "chat": {"id": user}, "text": text},
    }


def press(update_id: int, user: int = USER) -> dict[str, Any]:
    return {
        "update_id": update_id,
        "callback_query": {"id": "cb-1", "from": {"id": user}, "data": "approve:7"},
    }


def webhook(update: dict[str, Any], secret: str | None = SECRET, encode: bool = False) -> Any:
    headers = {"x-telegram-bot-api-secret-token": secret} if secret is not None else {}
    return relay.handler(event("POST", "/telegram", update, headers, encode), None)


def app(method: str, path: str, body: Any = None, key: str | None = KEY) -> Any:
    headers = {"authorization": f"Bearer {key}"} if key is not None else {}
    return relay.handler(event(method, path, body, headers), None)


def body(response: dict[str, Any]) -> Any:
    return json.loads(response["body"]) if response.get("body") else None


# --- POST /telegram ---


def test_a_message_from_the_user_is_stored_with_its_expiry_and_answered_in_the_response(
    table: FakeTable,
) -> None:
    response = webhook(message(10))
    assert response["statusCode"] == 200
    # the reply travels in the webhook's response: the function holds no bot token
    assert body(response) == {
        "method": "sendMessage",
        "chat_id": USER,
        "text": "📥 Ricevuto, lo elaboro appena il PC è acceso",
    }
    row = table.rows[10]
    assert json.loads(row["update"]) == message(10)
    assert row["received_at"] == NOW
    assert row["expires_at"] == NOW + 30 * 24 * 3600


def test_a_button_press_is_stored_and_answered_as_a_callback(table: FakeTable) -> None:
    response = webhook(press(11))
    assert body(response) == {
        "method": "answerCallbackQuery",
        "callback_query_id": "cb-1",
        "text": "📥 Ricevuto, lo elaboro appena il PC è acceso",
    }
    assert 11 in table.rows


def test_a_photo_is_stored_as_its_update_only(table: FakeTable) -> None:
    update = {
        "update_id": 12,
        "message": {"message_id": 2, "from": {"id": USER}, "chat": {"id": USER},
                    "photo": [{"file_id": "AgAD", "width": 90}]},
    }  # fmt: skip
    webhook(update)
    # no file is downloaded: the PC fetches it by file_id later
    assert json.loads(table.rows[12]["update"])["message"]["photo"][0]["file_id"] == "AgAD"


@pytest.mark.parametrize("secret", ["wrong", "", None])
def test_a_wrong_or_missing_secret_is_dropped_silently(
    table: FakeTable, secret: str | None
) -> None:
    response = webhook(message(13), secret=secret)
    assert response["statusCode"] == 200 and not response.get("body")
    assert table.rows == {}


def test_another_user_or_an_unsupported_update_is_dropped(table: FakeTable) -> None:
    assert not webhook(message(14, user=999)).get("body")
    assert not webhook(press(15, user=999)).get("body")
    assert not webhook({"update_id": 16, "my_chat_member": {"from": {"id": USER}}}).get("body")
    assert not webhook({"no": "update_id"}).get("body")
    assert table.rows == {}


def test_telegram_retrying_an_update_stores_it_once(table: FakeTable) -> None:
    webhook(message(17, text="prima"))
    webhook(message(17, text="ritentato"))
    assert json.loads(table.rows[17]["update"])["message"]["text"] == "prima"


def test_a_base64_body_is_read(table: FakeTable) -> None:
    webhook(message(18), encode=True)
    assert 18 in table.rows


# --- GET /inbound ---


def test_the_app_gets_the_waiting_updates_oldest_first_at_most_100(table: FakeTable) -> None:
    for update_id in [30, 20, *range(100, 210)]:
        webhook(message(update_id))
    response = app("GET", "/inbound")
    assert response["statusCode"] == 200
    updates = body(response)["updates"]
    assert len(updates) == 100
    assert [u["update_id"] for u in updates[:3]] == [20, 30, 100]
    assert updates[0] == message(20)


@pytest.mark.parametrize("key", ["wrong", "", None])
def test_a_wrong_or_missing_key_gets_401(table: FakeTable, key: str | None) -> None:
    assert app("GET", "/inbound", key=key)["statusCode"] == 401
    assert app("POST", "/inbound/ack", {"update_ids": [1]}, key=key)["statusCode"] == 401


# --- POST /inbound/ack ---


def test_ack_deletes_the_listed_updates_and_is_idempotent(table: FakeTable) -> None:
    for update_id in (40, 41, 42):
        webhook(message(update_id))
    assert app("POST", "/inbound/ack", {"update_ids": [40, 42]})["statusCode"] == 200
    assert app("POST", "/inbound/ack", {"update_ids": [40, 42]})["statusCode"] == 200
    assert sorted(table.rows) == [41]


@pytest.mark.parametrize(
    "bad",
    [
        None,
        {},
        {"update_ids": "40"},
        {"update_ids": ["40"]},
        {"update_ids": [True]},
        {"update_ids": list(range(101))},
    ],  # fmt: skip
)
def test_a_bad_ack_body_gets_400(table: FakeTable, bad: Any) -> None:
    assert app("POST", "/inbound/ack", bad)["statusCode"] == 400


# --- everything else ---


def test_an_unknown_route_gets_404(table: FakeTable) -> None:
    assert app("GET", "/telegram")["statusCode"] == 404
    assert app("DELETE", "/inbound")["statusCode"] == 404
    assert app("GET", "/")["statusCode"] == 404


def test_no_secret_is_written_in_the_source() -> None:
    source = Path(relay.__file__).read_text(encoding="utf-8")
    # the secrets come from encrypted SSM parameters named by the environment (#242)
    for name in ("WEBHOOK_SECRET_PARAM", "APP_KEY_PARAM", "USER_ID_PARAM", "TABLE_NAME"):
        assert f'os.environ["{name}"]' in source
    assert "WithDecryption=True" in source
    assert "api.telegram.org" not in source  # it never calls Telegram, so it holds no token


def test_the_secrets_are_read_once_from_encrypted_parameters(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, Any]] = []

    class FakeSsm:
        def get_parameters(self, **kwargs: Any) -> dict[str, Any]:
            calls.append(kwargs)
            return {"Parameters": [
                {"Name": "/lodestar/relay/webhook-secret", "Value": "s"},
                {"Name": "/lodestar/relay/app-key", "Value": "k"},
                {"Name": "/lodestar/relay/user-id", "Value": "4242"},
            ]}  # fmt: skip

    class FakeBoto3:
        @staticmethod
        def client(name: str) -> FakeSsm:
            assert name == "ssm"
            return FakeSsm()

    monkeypatch.setitem(__import__("sys").modules, "boto3", FakeBoto3)
    monkeypatch.setenv("WEBHOOK_SECRET_PARAM", "/lodestar/relay/webhook-secret")
    monkeypatch.setenv("APP_KEY_PARAM", "/lodestar/relay/app-key")
    monkeypatch.setenv("USER_ID_PARAM", "/lodestar/relay/user-id")
    monkeypatch.setattr(relay, "_secrets_cache", None)
    assert relay._secrets() == {"webhook": "s", "app": "k", "user": "4242"}
    assert relay._secrets() == {"webhook": "s", "app": "k", "user": "4242"}
    assert len(calls) == 1 and calls[0]["WithDecryption"] is True
