"""Reading Telegram through the relay (#243, ADR 0035): read, keep files, store, then ack."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx

from lodestar.adapters.db.engine import make_engine, migrate
from lodestar.adapters.db.inbound_repo import InboundRepository
from lodestar.adapters.receipt_store import ReceiptStore
from lodestar.adapters.relay import HttpRelayClient
from lodestar.adapters.telegram import FileGone, HttpTelegramClient
from lodestar.jobs.relay_poll import FILE_GONE, relay_once, safe_relay
from lodestar.jobs.telegram_poll import ONLY_PHOTOS, RECEIVED

USER = 42
NOW = datetime(2026, 3, 14, 19, 0, tzinfo=UTC)
URL = "https://abc.lambda-url.eu-central-1.on.aws"


def message(update_id: int, user: int = USER, **fields: Any) -> dict[str, Any]:
    msg = {"message_id": update_id, "from": {"id": user}, "chat": {"id": user}, "date": 1773512400}
    return {"update_id": update_id, "message": msg | fields}


def jpeg() -> bytes:
    import io

    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", (300, 500), "white").save(out, "PNG")
    return out.getvalue()


class FakeRelay:
    def __init__(self, updates: list[dict[str, Any]]) -> None:
        self.queue = list(updates)
        self.acked: list[list[int]] = []
        self.down = False
        self.lose_ack = False

    def inbound(self) -> list[dict[str, Any]]:
        if self.down:
            raise httpx.ConnectError("relay unreachable")
        return list(self.queue)

    def ack(self, update_ids: list[int]) -> None:
        self.acked.append(update_ids)
        if not self.lose_ack:
            self.queue = [u for u in self.queue if u["update_id"] not in update_ids]


class FakeTelegram:
    def __init__(self, files: dict[str, bytes | Exception] | None = None) -> None:
        self.files = files or {}
        self.sent: list[tuple[int, str]] = []

    def send_message(self, chat_id: int, text: str, buttons: Any = None) -> int:
        self.sent.append((chat_id, text))
        return len(self.sent)

    def download_file(self, file_id: str) -> bytes:
        found = self.files[file_id]
        if isinstance(found, Exception):
            raise found
        return found


@pytest.fixture
def repo(tmp_path: Path) -> InboundRepository:
    db = tmp_path / "lodestar.db"
    migrate(db)
    return InboundRepository(make_engine(db))


@pytest.fixture
def store(tmp_path: Path) -> ReceiptStore:
    return ReceiptStore(tmp_path / "receipts")


def test_reads_stores_and_acks_without_replying_again(
    repo: InboundRepository, store: ReceiptStore
) -> None:
    relay = FakeRelay([message(1, text="pizza 12€"), message(2, text="benzina 50")])
    telegram = FakeTelegram()
    assert relay_once(relay, telegram, repo, USER, NOW, store) == 2
    assert [m.text for m in repo.pending()] == ["pizza 12€", "benzina 50"]
    assert relay.acked == [[1, 2]] and relay.queue == []
    assert RECEIVED not in [text for _, text in telegram.sent]  # the relay already said it
    assert repo.relay_status() == (NOW, None)


def test_a_photo_is_downloaded_and_kept_before_the_ack(
    repo: InboundRepository, store: ReceiptStore
) -> None:
    update = message(1, photo=[{"file_id": "small"}, {"file_id": "large"}])
    relay, telegram = FakeRelay([update]), FakeTelegram({"large": jpeg()})
    relay_once(relay, telegram, repo, USER, NOW, store)
    [kept] = repo.pending()
    assert (kept.kind, kept.file_path) == ("photo", "1.jpg")
    assert relay.acked == [[1]]


def test_a_failed_download_is_not_acked_and_is_retried_next_cycle(
    repo: InboundRepository, store: ReceiptStore
) -> None:
    update = message(1, photo=[{"file_id": "large"}])
    relay = FakeRelay([message(0, text="caffè 2"), update])
    telegram = FakeTelegram({"large": httpx.ConnectError("telegram down")})
    safe_relay(relay, telegram, repo, USER, NOW, store)
    assert relay.acked == [[0]]  # what was stored before the failure is acked
    assert [u["update_id"] for u in relay.queue] == [1]
    assert repo.relay_status()[1] is not None

    telegram.files["large"] = jpeg()
    later = NOW + timedelta(seconds=30)
    assert relay_once(relay, telegram, repo, USER, later, store) == 1
    assert relay.queue == [] and repo.relay_status() == (later, None)


def test_a_photo_no_longer_on_telegram_is_kept_with_a_note_and_acked(
    repo: InboundRepository, store: ReceiptStore
) -> None:
    relay = FakeRelay([message(1, photo=[{"file_id": "old"}])])
    telegram = FakeTelegram({"old": FileGone("invalid file_id")})
    relay_once(relay, telegram, repo, USER, NOW, store)
    assert repo.pending() == []  # kept, already handled: nothing to read
    assert relay.acked == [[1]]
    assert telegram.sent == [(USER, FILE_GONE)]


def test_a_lost_ack_stores_each_update_once(repo: InboundRepository, store: ReceiptStore) -> None:
    relay = FakeRelay([message(1, text="pizza 12€")])
    relay.lose_ack = True
    relay_once(relay, FakeTelegram(), repo, USER, NOW, store)
    relay.lose_ack = False
    assert relay_once(relay, FakeTelegram(), repo, USER, NOW, store) == 0
    assert len(repo.pending()) == 1
    assert relay.queue == []  # acked the second time, so the relay forgets it


def test_the_relay_down_is_recorded_and_the_next_cycle_works(
    repo: InboundRepository, store: ReceiptStore
) -> None:
    relay = FakeRelay([message(1, text="pizza 12€")])
    relay.down = True
    safe_relay(relay, FakeTelegram(), repo, USER, NOW, store)  # never raises
    last, error = repo.relay_status()
    assert last is None and error and "unreachable" in error
    relay.down = False
    safe_relay(relay, FakeTelegram(), repo, USER, NOW, store)
    assert repo.relay_status() == (NOW, None) and len(repo.pending()) == 1


def test_another_users_update_is_acked_but_not_stored(
    repo: InboundRepository, store: ReceiptStore
) -> None:
    relay = FakeRelay([message(1, user=99, text="spam")])
    relay_once(relay, FakeTelegram(), repo, USER, NOW, store)
    assert repo.pending() == [] and relay.acked == [[1]]


def test_a_file_that_is_no_image_still_gets_its_answer(
    repo: InboundRepository, store: ReceiptStore
) -> None:
    update = message(1, document={"file_id": "d", "mime_type": "application/zip"})
    telegram = FakeTelegram()
    relay_once(FakeRelay([update]), telegram, repo, USER, NOW, store)
    assert telegram.sent == [(USER, ONLY_PHOTOS)]


@respx.mock
def test_http_relay_client_sends_the_key_and_acks() -> None:
    read = respx.get(f"{URL}/inbound").mock(
        return_value=httpx.Response(200, json={"updates": [message(1, text="x")]})
    )
    ack = respx.post(f"{URL}/inbound/ack").mock(return_value=httpx.Response(200, json={}))
    client = HttpRelayClient(URL + "/", "k3y")
    assert [u["update_id"] for u in client.inbound()] == [1]
    client.ack([1])
    assert read.calls[0].request.headers["authorization"] == "Bearer k3y"
    assert ack.calls[0].request.headers["authorization"] == "Bearer k3y"
    assert ack.calls[0].request.read() == b'{"update_ids":[1]}'


@respx.mock
def test_a_file_telegram_no_longer_has_raises_file_gone() -> None:
    base = "https://api.telegram.org"
    respx.post(f"{base}/botT/getFile").mock(
        return_value=httpx.Response(400, json={"ok": False, "description": "invalid file_id"})
    )
    with pytest.raises(FileGone):
        HttpTelegramClient("T").download_file("old")
