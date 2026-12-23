"""Long requests don't double up (#257): the same receipt uploaded twice makes one draft, photos
of reads that never finished are swept, and a stale interview step changes nothing."""

import io
import json
import os
import threading
import time
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from httpx import Response
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from PIL import Image

from lodestar.adapters.db.drafts_repo import DraftRepository
from lodestar.adapters.embeddings import HashingEmbedder
from lodestar.adapters.receipt_store import ReceiptStore
from lodestar.config.models import AppConfig
from lodestar.config.settings import Settings
from lodestar.main import create_app

OCR = "SPACE-SMASH SNC\nTOTALE EURO 17,00\n05/12/2026 22:10"
FIELDS = {"merchant": "Space-Smash", "date_text": "05/12/2026", "total": "17,00",
          "payment": "card", "purpose": "hamburger"}  # fmt: skip
LINES = {"lines": [{"date_text": "05/12/2026", "amount": "17.00", "from_account": "Banca Aurora",
                    "to_account": None, "category": "🍝 Ristoranti", "subcategory": None,
                    "note": "Space-Smash", "tag": None}]}  # fmt: skip


def fake(*answers: object) -> GenericFakeChatModel:
    texts = [a if isinstance(a, str) else json.dumps(a) for a in answers]
    return GenericFakeChatModel(messages=iter([AIMessage(content=t) for t in texts]))


class HeldVision(GenericFakeChatModel):
    """Reads the receipt only once released: a read still running."""

    started: Any = None
    release: Any = None

    def invoke(self, *args: Any, **kwargs: Any) -> Any:
        self.started.set()
        self.release.wait(5)
        return AIMessage(content=OCR)


def photo(colour: str = "white") -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (300, 500), colour).save(out, "JPEG")
    return out.getvalue()


def upload(api: TestClient, data: bytes) -> Response:
    return api.post("/api/receipts", params={"file_name": "s.jpg"}, content=data,
                    headers={"content-type": "application/octet-stream"})  # fmt: skip


def app_with(example_config: AppConfig, settings: Settings, vision: Any, parse: Any) -> Any:
    return create_app(example_config, settings, HashingEmbedder(), {}, chat=parse, vision=vision)


def test_the_same_receipt_after_it_became_a_draft_is_already_in_the_inbox(
    example_config: AppConfig, settings: Settings
) -> None:
    app = app_with(example_config, settings, fake(OCR), fake(FIELDS, LINES))
    with TestClient(app) as api:
        first = upload(api, photo())
        second = upload(api, photo())
        assert first.status_code == 201
        assert second.status_code == 409
        assert second.json()["key"] == "error.receiptInInbox"
        assert len(api.get("/api/drafts").json()) == 1


def test_the_same_receipt_already_approved_is_already_recorded(
    example_config: AppConfig, settings: Settings
) -> None:
    app = app_with(example_config, settings, fake(OCR), fake(FIELDS, LINES))
    with TestClient(app) as api:
        draft_id = upload(api, photo()).json()["id"]
        assert api.post(f"/api/drafts/{draft_id}/approve").status_code == 200
        again = upload(api, photo())
    assert again.status_code == 409
    assert again.json()["key"] == "error.receiptRecorded"


def test_a_rejected_receipt_can_be_read_again(
    example_config: AppConfig, settings: Settings
) -> None:
    app = app_with(example_config, settings, fake(OCR, OCR), fake(FIELDS, LINES, FIELDS, LINES))
    with TestClient(app) as api:
        draft_id = upload(api, photo()).json()["id"]
        assert api.post(f"/api/drafts/{draft_id}/reject").status_code in (200, 204)
        again = upload(api, photo())
    assert again.status_code == 201


def test_the_same_receipt_while_the_first_is_read_is_already_being_read(
    example_config: AppConfig, settings: Settings
) -> None:
    vision = HeldVision(messages=iter([]), started=threading.Event(), release=threading.Event())
    app = app_with(example_config, settings, vision, fake(FIELDS, LINES))
    with TestClient(app) as api:
        first: dict[str, Response] = {}
        worker = threading.Thread(target=lambda: first.update(r=upload(api, photo())))
        worker.start()
        assert vision.started.wait(5)
        second = upload(api, photo())
        vision.release.set()
        worker.join(5)
        assert second.status_code == 409
        assert second.json()["key"] == "error.receiptReading"
        assert first["r"].status_code == 201
        assert len(api.get("/api/drafts").json()) == 1


def test_different_receipts_are_both_read(example_config: AppConfig, settings: Settings) -> None:
    app = app_with(example_config, settings, fake(OCR, OCR), fake(FIELDS, LINES, FIELDS, LINES))
    with TestClient(app) as api:
        assert upload(api, photo("white")).status_code == 201
        assert upload(api, photo("black")).status_code == 201


def test_photos_of_reads_that_never_finished_are_swept_after_a_day(
    example_config: AppConfig, settings: Settings
) -> None:
    folder: Path = settings.data_dir / "receipts"
    store = ReceiptStore(folder)
    old_orphan = store.save("upload-aaaaaaaaaaaaaaaa", photo())
    new_orphan = store.save("upload-bbbbbbbbbbbbbbbb", photo())
    kept = store.save("upload-cccccccccccccccc", photo())
    telegram = store.save("100042", photo())
    assert old_orphan and new_orphan and kept and telegram
    day_ago = time.time() - 25 * 3600
    for name in (old_orphan, kept, telegram):
        os.utime(folder / name, (day_ago, day_ago))
    app = app_with(example_config, settings, fake(), fake())
    DraftRepository(app.state.engine).create(
        [], source="receipt", origin_text="Scontrino", photo_file=kept
    )

    with TestClient(app):  # the sweep runs at startup
        pass

    left = sorted(p.name for p in folder.iterdir())
    assert left == sorted([new_orphan, kept, telegram])


# The interview: a step names the question it answers


def test_an_answer_to_a_question_no_longer_shown_is_refused_and_changes_nothing(
    example_config: AppConfig, settings: Settings
) -> None:
    app = app_with(example_config, settings, fake(), fake())
    with TestClient(app) as api:
        first = api.post("/api/plan/interview/start").json()
        assert first["question"]["id"] == "name"
        stale = api.post("/api/plan/interview/skip", json={"question_id": "net_income"})
        stale_answer = api.post(
            "/api/plan/interview/answer", json={"question_id": "net_income", "text": "2.150"}
        )
        after = api.get("/api/plan/interview").json()
    assert stale.status_code == 409 and stale.json()["key"] == "error.interviewMoved"
    assert stale_answer.status_code == 409
    assert after["question"]["id"] == "name" and after["answered"] == 0
    assert after["transcript"] == first["transcript"]


def test_a_step_without_the_question_id_is_refused(
    example_config: AppConfig, settings: Settings
) -> None:
    app = app_with(example_config, settings, fake(), fake())
    with TestClient(app) as api:
        api.post("/api/plan/interview/start")
        assert api.post("/api/plan/interview/skip").status_code == 422
