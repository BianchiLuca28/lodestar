"""The Telegram relay (ADR 0035): a Lambda function behind its function URL.

Telegram calls `POST /telegram` while the PC may be off; each update from the user is stored as
it came, for up to 30 days, and acknowledged in the webhook's own response. The local app reads
`GET /inbound` and deletes what it saved with `POST /inbound/ack`. The function never parses a
message and never calls Telegram, so it holds no token: parsing and AI stay on the PC.
"""

from __future__ import annotations

import base64
import hmac
import json
import os
import time
from typing import Any, Protocol

RECEIVED = "📥 Ricevuto, lo elaboro appena il PC è acceso"
TTL_SECONDS = 30 * 24 * 3600
MAX_BATCH = 100
SUPPORTED = ("message", "edited_message", "callback_query")


class Table(Protocol):
    def put_new(self, item: dict[str, Any]) -> bool: ...  # False when the update is there already
    def list_oldest(self, limit: int) -> list[dict[str, Any]]: ...
    def delete(self, update_id: int) -> None: ...


class DynamoTable:
    """The real queue: DynamoDB, key `update_id`, TTL on `expires_at`."""

    def __init__(self, name: str) -> None:
        import boto3  # provided by the Lambda runtime

        self._table = boto3.resource("dynamodb").Table(name)

    def put_new(self, item: dict[str, Any]) -> bool:
        from botocore.exceptions import ClientError

        try:
            self._table.put_item(Item=item, ConditionExpression="attribute_not_exists(update_id)")
        except ClientError as error:
            if error.response["Error"]["Code"] == "ConditionalCheckFailedException":
                return False
            raise
        return True

    def list_oldest(self, limit: int) -> list[dict[str, Any]]:
        # one person's queue is a handful of rows: read it all, oldest first
        rows: list[dict[str, Any]] = []
        kwargs: dict[str, Any] = {}
        while True:
            page = self._table.scan(**kwargs)
            rows += page.get("Items", [])
            if "LastEvaluatedKey" not in page:
                break
            kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]
        rows.sort(key=lambda r: int(r["update_id"]))
        return rows[:limit]

    def delete(self, update_id: int) -> None:
        self._table.delete_item(Key={"update_id": update_id})


_cached: Table | None = None
_secrets_cache: dict[str, str] | None = None


def _secrets() -> dict[str, str]:
    """The webhook secret, the app's key and the user's Telegram ID (ADR 0035, #242): SSM
    parameters named by the environment (the two secrets encrypted), read once per cold start and
    kept in memory. No value is written in the template or the repository."""
    global _secrets_cache
    if _secrets_cache is None:
        import boto3  # provided by the Lambda runtime

        names = {
            "webhook": os.environ["WEBHOOK_SECRET_PARAM"],
            "app": os.environ["APP_KEY_PARAM"],
            "user": os.environ["USER_ID_PARAM"],
        }
        found = boto3.client("ssm").get_parameters(Names=list(names.values()), WithDecryption=True)
        values = {p["Name"]: p["Value"] for p in found["Parameters"]}
        _secrets_cache = {key: values.get(name, "") for key, name in names.items()}
    return _secrets_cache


def _table() -> Table:
    global _cached
    if _cached is None:
        _cached = DynamoTable(os.environ["TABLE_NAME"])
    return _cached


def _now() -> int:
    return int(time.time())


def _response(status: int, payload: Any = None) -> dict[str, Any]:
    out: dict[str, Any] = {"statusCode": status}
    if payload is not None:
        out["headers"] = {"content-type": "application/json"}
        out["body"] = json.dumps(payload, ensure_ascii=False)
    return out


def _same(given: str | None, expected: str) -> bool:
    return bool(given) and bool(expected) and hmac.compare_digest(str(given), expected)


def _json_body(event: dict[str, Any]) -> Any:
    raw = event.get("body") or ""
    if event.get("isBase64Encoded"):
        raw = base64.b64decode(raw).decode("utf-8")
    try:
        return json.loads(raw) if raw else None
    except ValueError:
        return None


def _sender(update: dict[str, Any]) -> tuple[str, dict[str, Any]] | None:
    for kind in SUPPORTED:
        part = update.get(kind)
        if isinstance(part, dict):
            return kind, part
    return None


def _webhook(event: dict[str, Any], headers: dict[str, str]) -> dict[str, Any]:
    """Telegram's call: always 200, so it never retries; only the user's updates are kept."""
    if not _same(headers.get("x-telegram-bot-api-secret-token"), _secrets()["webhook"]):
        return _response(200)
    update = _json_body(event)
    if not isinstance(update, dict) or not isinstance(update.get("update_id"), int):
        return _response(200)
    found = _sender(update)
    user = _secrets()["user"]
    if found is None or str(found[1].get("from", {}).get("id")) != user:
        return _response(200)
    kind, part = found
    now = _now()
    _table().put_new({
        "update_id": update["update_id"],
        "received_at": now,
        "expires_at": now + TTL_SECONDS,
        "update": json.dumps(update, ensure_ascii=False),
    })  # fmt: skip
    if kind == "callback_query":
        return _response(200, {"method": "answerCallbackQuery",
                               "callback_query_id": part.get("id"), "text": RECEIVED})  # fmt: skip
    return _response(200, {"method": "sendMessage", "chat_id": int(user), "text": RECEIVED})


def _authorised(headers: dict[str, str]) -> bool:
    given = headers.get("authorization", "")
    return given.startswith("Bearer ") and _same(given[7:], _secrets()["app"])


def _inbound() -> dict[str, Any]:
    rows = _table().list_oldest(MAX_BATCH)
    return _response(200, {"updates": [json.loads(r["update"]) for r in rows]})


def _update_ids(body: Any) -> list[int] | None:
    """The ack's ids: a list of at most 100 integers, or None."""
    ids = body.get("update_ids") if isinstance(body, dict) else None
    if not isinstance(ids, list) or len(ids) > MAX_BATCH:
        return None
    if not all(isinstance(i, int) and not isinstance(i, bool) for i in ids):
        return None
    return ids


def _ack(event: dict[str, Any]) -> dict[str, Any]:
    ids = _update_ids(_json_body(event))
    if ids is None:
        return _response(400, {"error": "update_ids must be a list of at most 100 integers"})
    for update_id in ids:  # deleting one already gone is fine: the ack is idempotent
        _table().delete(update_id)
    return _response(200, {"deleted": len(ids)})


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """The function URL's entry point (payload format 2.0)."""
    method = event.get("requestContext", {}).get("http", {}).get("method", "")
    path = event.get("rawPath", "")
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    if (method, path) == ("POST", "/telegram"):
        return _webhook(event, headers)
    if (method, path) in (("GET", "/inbound"), ("POST", "/inbound/ack")):
        if not _authorised(headers):
            return _response(401, {"error": "unauthorised"})
        return _inbound() if method == "GET" else _ack(event)
    return _response(404, {"error": "not found"})
