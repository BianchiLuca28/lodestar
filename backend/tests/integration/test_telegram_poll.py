import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx

from lodestar.adapters.db.engine import make_engine, migrate
from lodestar.adapters.db.inbound_repo import InboundRepository
from lodestar.adapters.telegram import HttpTelegramClient
from lodestar.jobs.telegram_poll import GAP_WARNING, RECEIVED, poll_once

USER = 42
NOW = datetime(2026, 3, 14, 19, 0, tzinfo=UTC)


class FakeClient:
    def __init__(self, updates: list[dict[str, Any]]) -> None:
        self.updates = updates
        self.offsets: list[int | None] = []
        self.sent: list[tuple[int, str]] = []

    def get_updates(self, offset: int | None, timeout: int) -> list[dict[str, Any]]:
        self.offsets.append(offset)
        return [u for u in self.updates if offset is None or u["update_id"] >= offset]

    def send_message(
        self, chat_id: int, text: str, buttons: list[tuple[str, str]] | None = None
    ) -> int:
        self.sent.append((chat_id, text))
        return len(self.sent)


def text(update_id: int, body: str, user: int = USER) -> dict[str, Any]:
    msg = {"message_id": update_id, "from": {"id": user}, "chat": {"id": user}, "date": 1773512400}
    return {"update_id": update_id, "message": msg | {"text": body}}


@pytest.fixture
def repo(tmp_path: Path) -> InboundRepository:
    db = tmp_path / "lodestar.db"
    migrate(db)
    return InboundRepository(make_engine(db))


def test_stores_messages_from_the_user_and_replies(repo: InboundRepository) -> None:
    client = FakeClient([text(1, "pizza 12€"), text(2, "benzina 50")])
    assert poll_once(client, repo, USER, NOW) == 2
    assert [m.text for m in repo.pending()] == ["pizza 12€", "benzina 50"]
    assert client.sent == [(USER, RECEIVED), (USER, RECEIVED)]
    assert repo.last_poll_at() == NOW


def test_other_senders_are_dropped_but_the_offset_moves_on(repo: InboundRepository) -> None:
    client = FakeClient([text(1, "spam", user=99)])
    assert poll_once(client, repo, USER, NOW) == 0
    assert repo.pending() == []
    assert client.sent == []
    poll_once(client, repo, USER, NOW)
    assert client.offsets == [None, 2]


def test_the_same_update_twice_is_stored_once(repo: InboundRepository) -> None:
    client = FakeClient([text(1, "pizza")])
    poll_once(client, repo, USER, NOW)
    client.offsets.clear()
    repo_again = poll_once(FakeClient([text(1, "pizza")]), repo, USER, NOW)
    assert repo_again == 0
    assert len(repo.pending()) == 1


def test_warns_once_after_more_than_a_day_off(repo: InboundRepository) -> None:
    poll_once(FakeClient([]), repo, USER, NOW)
    later = NOW + timedelta(hours=25)
    client = FakeClient([])
    poll_once(client, repo, USER, later)
    assert client.sent == [(USER, GAP_WARNING)]
    poll_once(client, repo, USER, later + timedelta(minutes=1))
    assert client.sent == [(USER, GAP_WARNING)]


def test_no_warning_on_the_very_first_poll(repo: InboundRepository) -> None:
    client = FakeClient([])
    poll_once(client, repo, USER, NOW)
    assert client.sent == []


@respx.mock
def test_http_client_calls_the_bot_api() -> None:
    base = "https://api.telegram.org/botTOKEN"
    updates = respx.post(f"{base}/getUpdates").mock(
        return_value=httpx.Response(200, json={"ok": True, "result": [text(1, "x")]})
    )
    send = respx.post(f"{base}/sendMessage").mock(
        return_value=httpx.Response(200, json={"ok": True, "result": {"message_id": 77}})
    )
    client = HttpTelegramClient("TOKEN")
    assert client.get_updates(offset=5, timeout=0)[0]["update_id"] == 1
    client.send_message(42, "ciao")
    assert b'"offset":5' in updates.calls[0].request.content
    assert b'"chat_id":42' in send.calls[0].request.content


@respx.mock
def test_http_client_sends_buttons_edits_and_answers() -> None:
    base = "https://api.telegram.org/botTOKEN"
    send = respx.post(f"{base}/sendMessage").mock(
        return_value=httpx.Response(200, json={"ok": True, "result": {"message_id": 77}})
    )
    edit = respx.post(f"{base}/editMessageText").mock(
        return_value=httpx.Response(200, json={"ok": True, "result": {}})
    )
    answer = respx.post(f"{base}/answerCallbackQuery").mock(
        return_value=httpx.Response(200, json={"ok": True, "result": True})
    )
    client = HttpTelegramClient("TOKEN")
    assert client.send_message(42, "bozza", [("✅", "approve:3"), ("❌", "reject:3")]) == 77
    sent = json.loads(send.calls[0].request.content)
    assert sent["reply_markup"] == {
        "inline_keyboard": [
            [
                {"text": "✅", "callback_data": "approve:3"},
                {"text": "❌", "callback_data": "reject:3"},
            ]
        ]
    }
    client.edit_message_text(42, 77, "✅ Approvata")
    edited = json.loads(edit.calls[0].request.content)
    assert edited == {"chat_id": 42, "message_id": 77, "text": "✅ Approvata"}  # buttons gone
    client.answer_callback_query("cb", "fatto")
    assert json.loads(answer.calls[0].request.content) == {
        "callback_query_id": "cb",
        "text": "fatto",
    }


# Receipt photos (#141)


def jpeg(width: int = 300, height: int = 500) -> bytes:
    import io

    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", (width, height), "white").save(out, "PNG")  # any format the phone sends
    return out.getvalue()


class FilesClient(FakeClient):
    def __init__(self, updates: list[dict[str, Any]], files: dict[str, bytes]) -> None:
        super().__init__(updates)
        self.files = files

    def download_file(self, file_id: str) -> bytes:
        return self.files[file_id]


def photo(update_id: int, caption: str | None = None) -> dict[str, Any]:
    msg: dict[str, Any] = {
        "message_id": update_id,
        "from": {"id": USER},
        "chat": {"id": USER},
        "date": 1773512400,
        "photo": [{"file_id": "small"}, {"file_id": "large"}],  # sizes, largest last
    }
    if caption:
        msg["caption"] = caption
    return {"update_id": update_id, "message": msg}


def document(update_id: int, mime: str) -> dict[str, Any]:
    msg = {
        "message_id": update_id,
        "from": {"id": USER},
        "chat": {"id": USER},
        "date": 1773512400,
        "document": {"file_id": "doc", "mime_type": mime},
    }
    return {"update_id": update_id, "message": msg}


def test_a_photo_is_downloaded_shrunk_and_kept_with_its_message(
    repo: InboundRepository, tmp_path: Path
) -> None:
    from PIL import Image

    from lodestar.adapters.receipt_store import ReceiptStore

    store = ReceiptStore(tmp_path / "receipts")
    client = FilesClient([photo(1, "contanti")], {"large": jpeg(3000, 4000)})
    assert poll_once(client, repo, USER, NOW, photos=store) == 1
    [message] = repo.pending()
    assert (message.kind, message.text, message.file_path) == ("photo", "contanti", "1.jpg")
    with Image.open(store.path("1.jpg")) as kept:
        assert (kept.format, max(kept.size)) == ("JPEG", 1600)  # the copy the OCR reads
    assert client.sent == [(USER, RECEIVED)]


def test_an_image_sent_as_a_file_is_kept_like_a_photo(
    repo: InboundRepository, tmp_path: Path
) -> None:
    from lodestar.adapters.receipt_store import ReceiptStore

    store = ReceiptStore(tmp_path / "receipts")
    client = FilesClient([document(1, "image/png")], {"doc": jpeg()})
    poll_once(client, repo, USER, NOW, photos=store)
    [message] = repo.pending()
    assert (message.kind, message.file_path) == ("document", "1.jpg")
    assert store.path("1.jpg").is_file()


def test_a_pdf_is_kept_as_it_is_like_a_photo(repo: InboundRepository, tmp_path: Path) -> None:
    import io

    from PIL import Image

    from lodestar.adapters.receipt_store import ReceiptStore

    out = io.BytesIO()
    Image.new("RGB", (620, 877), "white").save(out, "PDF")
    store = ReceiptStore(tmp_path / "receipts")
    client = FilesClient([document(1, "application/pdf")], {"doc": out.getvalue()})
    poll_once(client, repo, USER, NOW, photos=store)
    [message] = repo.pending()
    assert (message.kind, message.file_path) == ("document", "1.pdf")
    assert store.load("1.pdf") == out.getvalue()
    assert client.sent == [(USER, RECEIVED)]


def test_a_file_that_is_neither_an_image_nor_a_pdf_is_answered_and_not_kept(
    repo: InboundRepository, tmp_path: Path
) -> None:
    from lodestar.adapters.receipt_store import ReceiptStore
    from lodestar.jobs.telegram_poll import ONLY_PHOTOS

    store = ReceiptStore(tmp_path / "receipts")
    client = FilesClient([document(1, "application/zip")], {})
    poll_once(client, repo, USER, NOW, photos=store)
    assert [m.file_path for m in repo.pending()] == [None]
    assert client.sent == [(USER, ONLY_PHOTOS)]


def test_a_failed_download_leaves_the_update_to_the_next_poll(
    repo: InboundRepository, tmp_path: Path
) -> None:
    from lodestar.adapters.receipt_store import ReceiptStore

    store = ReceiptStore(tmp_path / "receipts")
    with pytest.raises(KeyError):  # the network failed: the poll stops before confirming it
        poll_once(FilesClient([photo(1)], {}), repo, USER, NOW, photos=store)
    assert repo.pending() == []
    assert repo.next_offset() is None  # Telegram sends it again
    client = FilesClient([photo(1)], {"large": jpeg()})
    assert poll_once(client, repo, USER, NOW, photos=store) == 1


@respx.mock
def test_http_client_downloads_a_file() -> None:
    base = "https://api.telegram.org"
    respx.post(f"{base}/botTOKEN/getFile").mock(
        return_value=httpx.Response(200, json={"ok": True, "result": {"file_path": "photos/a.jpg"}})
    )
    respx.get(f"{base}/file/botTOKEN/photos/a.jpg").mock(
        return_value=httpx.Response(200, content=b"jpeg-bytes")
    )
    assert HttpTelegramClient("TOKEN").download_file("abc") == b"jpeg-bytes"
