from datetime import UTC, datetime

import pytest

from lodestar.adapters.telegram import parse_update

USER = 42


def message(**extra: object) -> dict[str, object]:
    return {
        "message_id": 7,
        "from": {"id": USER},
        "chat": {"id": 1000},
        "date": 1773512400,  # 2026-03-14 18:20 UTC
        **extra,
    }


def test_text_message() -> None:
    parsed = parse_update({"update_id": 5, "message": message(text="pizza 12€")})
    assert parsed is not None
    assert (parsed.update_id, parsed.kind, parsed.user_id, parsed.chat_id) == (
        5,
        "text",
        USER,
        1000,
    )
    assert parsed.text == "pizza 12€"
    assert parsed.sent_at == datetime(2026, 3, 14, 18, 20, tzinfo=UTC)


def test_a_reply_keeps_the_id_of_the_message_it_answers() -> None:
    reply = message(text="no, era contanti", reply_to_message={"message_id": 501})
    parsed = parse_update({"update_id": 5, "message": reply})
    assert parsed is not None and parsed.reply_to == 501
    plain = parse_update({"update_id": 6, "message": message(text="pizza 12€")})
    assert plain is not None and plain.reply_to is None


def test_photo_keeps_the_largest_size_and_caption() -> None:
    photo = [{"file_id": "small"}, {"file_id": "big"}]
    parsed = parse_update({"update_id": 6, "message": message(photo=photo, caption="scontrino")})
    assert parsed is not None
    assert (parsed.kind, parsed.file_id, parsed.text) == ("photo", "big", "scontrino")


def test_document() -> None:
    parsed = parse_update({"update_id": 7, "message": message(document={"file_id": "doc"})})
    assert parsed is not None
    assert (parsed.kind, parsed.file_id) == ("document", "doc")


def test_button_press() -> None:
    callback = {"id": "cb", "from": {"id": USER}, "data": "approve:3", "message": message()}
    parsed = parse_update({"update_id": 8, "callback_query": callback})
    assert parsed is not None
    assert (parsed.kind, parsed.text, parsed.chat_id) == ("callback", "approve:3", 1000)
    assert parsed.callback_id == "cb"


def test_an_edited_message_is_kept_as_an_edit_of_the_same_message() -> None:
    edited = message(text="pizza 15", edit_date=1773516000)
    parsed = parse_update({"update_id": 9, "edited_message": edited})
    assert parsed is not None
    assert (parsed.kind, parsed.text, parsed.message_id, parsed.edited) == (
        "text",
        "pizza 15",
        7,
        True,
    )
    assert parsed.sent_at == datetime(2026, 3, 14, 18, 20, tzinfo=UTC)  # when first sent


@pytest.mark.parametrize(
    "field",
    ["sticker", "voice", "video", "video_note", "audio", "animation", "location", "venue",
     "contact", "poll", "dice"],
)  # fmt: skip
def test_what_cannot_be_read_is_kept_as_unsupported(field: str) -> None:
    parsed = parse_update({"update_id": 10, "message": message(**{field: {"file_id": "s"}})})
    assert parsed is not None
    assert (parsed.kind, parsed.media, parsed.text, parsed.file_id) == ("text", field, None, None)


def test_a_gif_is_an_animation_not_a_file() -> None:
    gif = message(animation={"file_id": "g"}, document={"file_id": "g", "mime_type": "video/mp4"})
    parsed = parse_update({"update_id": 11, "message": gif})
    assert parsed is not None and parsed.media == "animation"


def test_groups_and_channels_are_ignored() -> None:
    for chat_type in ("group", "supergroup", "channel"):
        group = message(text="pizza 12", chat={"id": -5, "type": chat_type})
        assert parse_update({"update_id": 12, "message": group}) is None
        press = {"id": "cb", "from": {"id": USER}, "data": "approve:3",
                 "message": message(chat={"id": -5, "type": chat_type})}  # fmt: skip
        assert parse_update({"update_id": 13, "callback_query": press}) is None
    private = message(text="pizza 12", chat={"id": 1000, "type": "private"})
    assert parse_update({"update_id": 14, "message": private}) is not None


def test_a_forwarded_message_is_dated_when_it_was_first_written() -> None:
    new_api = message(text="ieri pizza 12", forward_origin={"type": "user", "date": 1773100000})
    old_api = message(text="ieri pizza 12", forward_date=1773100000)
    for raw in (new_api, old_api):
        parsed = parse_update({"update_id": 15, "message": raw})
        assert parsed is not None
        assert parsed.sent_at == datetime.fromtimestamp(1773100000, tz=UTC)


def test_other_update_types_are_ignored() -> None:
    assert parse_update({"update_id": 9, "channel_post": message(text="x")}) is None
    assert parse_update({"update_id": 10, "message": message(new_chat_members=[{}])}) is None
