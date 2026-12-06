"""Receipt photos uploaded in the Inbox (issue #142): each one is read like a Telegram photo
(#141) and becomes a `receipt` draft with its photo, never sent to the chat. Scripted fake
models: the OCR model's text, then the parse model's answers in order (fields, then lines)."""

import io
import json
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pillow_heif
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx import Response
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from PIL import Image

from lodestar.adapters.db.drafts_repo import DraftRepository
from lodestar.adapters.embeddings import HashingEmbedder
from lodestar.config.models import AppConfig
from lodestar.config.settings import Settings
from lodestar.jobs.telegram_drafts import notify_drafts
from lodestar.main import create_app

ROME = ZoneInfo("Europe/Rome")
OCR = "SPACE-SMASH SNC\nHAMBURGER 11,50\nBIRRA MEDIA 5,50\nTOTALE EURO 17,00\n05/12/2026 22:10"
FIELDS = {"merchant": "Space-Smash", "date_text": "05/12/2026", "total": "17,00",
          "payment": "card", "purpose": "hamburger, birra"}  # fmt: skip


def lines(**change: Any) -> str:
    line = {
        "date_text": "05/12/2026",
        "amount": "17.00",
        "from_account": "Banca Aurora",
        "to_account": None,
        "category": "🍝 Ristoranti",
        "subcategory": None,
        "note": "Space-Smash",
        "tag": None,
    }
    return json.dumps({"lines": [line | change]})


def fake(*answers: object) -> GenericFakeChatModel:
    texts = [a if isinstance(a, str) else json.dumps(a) for a in answers]
    return GenericFakeChatModel(messages=iter([AIMessage(content=t) for t in texts]))


class Down(GenericFakeChatModel):
    def invoke(self, *args: Any, **kwargs: Any) -> Any:
        raise ConnectionError("ollama is off")


def photo(fmt: str = "JPEG", taken: str | None = "2026:12:05 22:15:00") -> bytes:
    """A blank image; `taken`: its EXIF capture time, as a phone writes it."""
    image = Image.new("RGB", (300, 500), "white")
    out = io.BytesIO()
    if taken is None:
        image.save(out, fmt)
    else:
        exif = Image.Exif()
        exif.get_ifd(0x8769)[0x9003] = taken  # DateTimeOriginal
        image.save(out, fmt, exif=exif.tobytes())
    return out.getvalue()


def client(
    example_config: AppConfig, settings: Settings, vision: Any, parse: Any
) -> tuple[TestClient, FastAPI]:
    app = create_app(example_config, settings, HashingEmbedder(), {}, chat=parse, vision=vision)
    return TestClient(app), app


def upload(api: TestClient, data: bytes, name: str = "scontrino.jpg") -> Response:
    return api.post(
        "/api/receipts",
        params={"file_name": name},
        content=data,
        headers={"content-type": "application/octet-stream"},
    )


def photos_kept(settings: Settings) -> list[str]:
    folder = settings.data_dir / "receipts"
    return sorted(p.name for p in folder.glob("*.jpg")) if folder.is_dir() else []


def test_each_photo_becomes_a_receipt_draft_with_its_photo(
    example_config: AppConfig, settings: Settings
) -> None:
    vision = fake(OCR, OCR)
    parse = fake(FIELDS, lines(), FIELDS, lines())
    api, _ = client(example_config, settings, vision, parse)

    first = upload(api, photo("JPEG"), "a.jpg")
    second = upload(api, photo("PNG"), "b.png")

    assert (first.status_code, second.status_code) == (201, 201)
    listed = api.get("/api/drafts").json()
    assert len(listed) == 2
    for draft in listed:
        assert draft["source"] == "receipt"
        assert draft["has_photo"] is True
        assert draft["photo_text"] == OCR
        assert draft["origin_text"].startswith("Scontrino Space-Smash (hamburger, birra): 17,00")
        shown = api.get(f"/api/drafts/{draft['id']}/photo")
        assert shown.status_code == 200 and shown.content.startswith(bytes([0xFF, 0xD8]))
    assert len(photos_kept(settings)) == 2


def test_a_heic_photo_is_read_and_kept_as_jpeg(
    example_config: AppConfig, settings: Settings
) -> None:
    pillow_heif.register_heif_opener()
    heic = io.BytesIO()
    Image.new("RGB", (300, 500), "white").save(heic, "HEIF")
    api, _ = client(example_config, settings, fake(OCR), fake(FIELDS, lines()))

    assert upload(api, heic.getvalue(), "IMG_0001.HEIC").status_code == 201
    [name] = photos_kept(settings)
    assert Path(name).suffix == ".jpg"


def test_a_file_that_is_no_image_is_refused_before_any_model(
    example_config: AppConfig, settings: Settings
) -> None:
    api, _ = client(example_config, settings, Down(messages=iter([])), Down(messages=iter([])))
    answer = upload(api, b"%PDF-1.7 not an image", "fattura.pdf")
    assert answer.status_code == 422
    assert answer.json()["key"] == "error.notImage"
    assert photos_kept(settings) == []


def test_an_unreadable_total_is_refused_and_nothing_is_kept(
    example_config: AppConfig, settings: Settings
) -> None:
    no_total = FIELDS | {"total": None}
    api, _ = client(example_config, settings, fake(OCR), fake(no_total, no_total))
    answer = upload(api, photo())
    assert answer.status_code == 422
    assert answer.json()["key"] == "error.receiptUnreadable"
    assert api.get("/api/drafts").json() == []  # never a guessed amount
    assert photos_kept(settings) == []


def test_a_model_that_is_down_is_a_503_and_nothing_is_kept(
    example_config: AppConfig, settings: Settings
) -> None:
    api, _ = client(example_config, settings, Down(messages=iter([])), fake())
    answer = upload(api, photo())
    assert answer.status_code == 503
    assert answer.json()["key"] == "error.modelUnavailable"
    assert photos_kept(settings) == []


def test_without_an_ocr_model_the_upload_says_so(
    example_config: AppConfig, settings: Settings
) -> None:
    config = example_config.model_copy(
        update={
            "settings": example_config.settings.model_copy(
                update={
                    "models": example_config.settings.models.model_copy(update={"vision": None})
                }  # fmt: skip
            )
        }
    )
    app = create_app(config, settings, HashingEmbedder(), {}, chat=fake())
    answer = upload(TestClient(app), photo())
    assert answer.status_code == 503
    assert answer.json()["key"] == "error.noVisionModel"


@pytest.mark.parametrize(
    ("taken", "day"),
    [
        ("2026:11:20 13:00:00", "2026-11-20"),  # the day the photo was taken
        (None, None),  # no capture time: the upload day
    ],
)
def test_a_receipt_without_a_readable_date_takes_the_day_the_photo_was_taken(
    example_config: AppConfig, settings: Settings, taken: str | None, day: str | None
) -> None:
    no_date = FIELDS | {"date_text": None}
    api, _ = client(
        example_config, settings, fake(OCR), fake(no_date, no_date, lines(date_text=None))
    )
    assert upload(api, photo(taken=taken)).status_code == 201
    [draft] = api.get("/api/drafts").json()
    expected = day or datetime.now(ROME).date().isoformat()
    assert draft["lines"][0]["date"] == expected


def test_uploaded_receipt_drafts_are_not_sent_to_telegram(
    example_config: AppConfig, settings: Settings
) -> None:
    api, app = client(example_config, settings, fake(OCR), fake(FIELDS, lines()))
    assert upload(api, photo()).status_code == 201

    class Chat:
        sent: list[str] = []

        def send_message(self, chat_id: int, text: str, buttons: Any = None) -> int:
            self.sent.append(text)
            return 1

    assert notify_drafts(Chat(), DraftRepository(app.state.engine), 42) == 0  # type: ignore[arg-type]
