"""Telegram Bot API: the client and the parsing of raw updates (design §7, ADR 0019)."""

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal, Protocol

import httpx

Kind = Literal["text", "photo", "document", "callback"]


@dataclass(frozen=True)
class ParsedUpdate:
    update_id: int
    kind: Kind
    user_id: int
    chat_id: int
    message_id: int | None
    text: str | None
    file_id: str | None
    sent_at: datetime
    callback_id: str | None = None  # a button press, answered to stop its spinner
    reply_to: int | None = None  # the message this one replies to: a draft's means a correction
    mime: str | None = None  # a photo's or a file's type: only images are read as receipts
    edited: bool = False  # an edit of the message `message_id` (#254)
    media: str | None = None  # what a message Lodestar can't read was: "sticker", "voice"… (#254)


# Messages Lodestar can't read, answered "Leggo solo testo, foto e PDF" (#254). An animation (a
# GIF) also carries a `document`, so it is checked first.
UNSUPPORTED = (
    "sticker", "animation", "voice", "video", "video_note", "audio", "location", "venue",
    "contact", "poll", "dice",
)  # fmt: skip


def _sent_at(message: dict[str, Any]) -> datetime:
    """When the user wrote it: a forwarded message counts from when it was first sent (#254)."""
    origin = message.get("forward_origin") or {}
    stamp = origin.get("date") or message.get("forward_date") or message["date"]
    return datetime.fromtimestamp(int(stamp), tz=UTC)


def _private(message: dict[str, Any]) -> bool:
    """Only the user's own chat with the bot: a group or channel is ignored, even from them."""
    chat_type: str = (message.get("chat") or {}).get("type", "private")
    return chat_type == "private"


def parse_update(update: dict[str, Any]) -> ParsedUpdate | None:
    """The fields Lodestar keeps from an update, or None for kinds it does not handle."""
    update_id = int(update["update_id"])
    if callback := update.get("callback_query"):
        message = callback.get("message") or {}
        if not _private(message):
            return None
        return ParsedUpdate(
            update_id=update_id,
            kind="callback",
            user_id=int(callback["from"]["id"]),
            chat_id=int(message.get("chat", {}).get("id", callback["from"]["id"])),
            message_id=message.get("message_id"),
            text=callback.get("data"),
            file_id=None,
            sent_at=_sent_at(message) if "date" in message else datetime.now(UTC),
            callback_id=callback.get("id"),
        )
    edited = "edited_message" in update
    message = update.get("edited_message") if edited else update.get("message")
    if not message or "from" not in message or not _private(message):
        return None
    kind: Kind
    mime = media = None
    if found := next((field for field in UNSUPPORTED if field in message), None):
        kind, file_id, text, media = "text", None, None, found
    elif "text" in message:
        kind, file_id, text = "text", None, message["text"]
    elif message.get("photo"):  # sizes, the largest last
        kind, file_id, text = "photo", message["photo"][-1]["file_id"], message.get("caption")
        mime = "image/jpeg"
    elif "document" in message:
        kind, file_id, text = "document", message["document"]["file_id"], message.get("caption")
        mime = message["document"].get("mime_type")
    else:
        return None
    return ParsedUpdate(
        update_id=update_id,
        kind=kind,
        user_id=int(message["from"]["id"]),
        chat_id=int(message["chat"]["id"]),
        message_id=message.get("message_id"),
        text=text,
        file_id=file_id,
        sent_at=_sent_at(message),
        reply_to=(message.get("reply_to_message") or {}).get("message_id"),
        mime=mime,
        edited=edited,
        media=media,
    )


def command_of(text: str | None) -> tuple[str, str] | None:
    """ "/viaggio@Bot Zante 5" → ("viaggio", "Zante 5"); None when the text is not a command."""
    if not text or not text.startswith("/"):
        return None
    head, _, args = text.strip().partition(" ")
    name = head[1:].split("@", 1)[0].lower()
    return (name, args.strip()) if name else None


@dataclass(frozen=True)
class RepliedTo:
    """The message a stored update replies to, as Telegram includes it (#255)."""

    message_id: int
    from_bot: bool  # one of the bot's messages: a draft, a "Ricevuto", a digest…
    text: str
    sent_at: datetime


def replied_to(raw: str) -> RepliedTo | None:
    """What a stored update (its raw JSON) replies to, if anything."""
    update = json.loads(raw)
    message = update.get("message") or update.get("edited_message") or {}
    target = message.get("reply_to_message")
    if not target or "message_id" not in target:
        return None
    return RepliedTo(
        message_id=int(target["message_id"]),
        from_bot=bool((target.get("from") or {}).get("is_bot")),
        text=target.get("text") or target.get("caption") or "",
        sent_at=datetime.fromtimestamp(int(target.get("date", 0)), tz=UTC),
    )


def replied_message_id(raw: str) -> int | None:
    """The message a stored update (its raw JSON) replies to, if any."""
    update = parse_update(json.loads(raw))
    return update.reply_to if update else None


Buttons = list[tuple[str, str]]  # (label, callback data), shown in one row


class TelegramClient(Protocol):
    def get_updates(self, offset: int | None, timeout: int) -> list[dict[str, Any]]: ...

    def send_message(self, chat_id: int, text: str, buttons: Buttons | None = None) -> int:
        """Send a message; returns its id."""
        ...

    def edit_message_text(self, chat_id: int, message_id: int, text: str) -> None:
        """Replace a message's text; its buttons are removed."""
        ...

    def answer_callback_query(self, callback_id: str, text: str) -> None: ...

    def download_file(self, file_id: str) -> bytes: ...


class TelegramError(Exception):
    """A Bot API call that failed, said without its address: the address holds the bot token,
    so the original error (and its traceback) is never shown (#244)."""

    def __init__(
        self, method: str, status: int | None, description: str, retry_after: float | None = None
    ) -> None:
        super().__init__(f"Telegram {method} failed ({status or 'no answer'}): {description}")
        self.method, self.status, self.description = method, status, description
        self.retry_after = retry_after  # a 429's wait in seconds, as Telegram asks (#261)


# Refusals that mean "nothing to do" (#244): a second press shows the same outcome again, and
# with the relay the press was already answered when it was made.
_HARMLESS = ("message is not modified", "query is too old", "query id is invalid")


class FileGone(Exception):
    """Telegram no longer has the file (`getFile` refused its id): it can't be downloaded."""


class HttpTelegramClient:
    """Long polling over the Bot API; the PC opens no inbound port."""

    def __init__(self, token: str, base_url: str = "https://api.telegram.org") -> None:
        self._url = f"{base_url}/bot{token}"
        self._files = f"{base_url}/file/bot{token}"

    def _call(self, method: str, payload: dict[str, Any], timeout: float) -> Any:
        try:
            response = httpx.post(f"{self._url}/{method}", json=payload, timeout=timeout)
        except httpx.HTTPError as error:
            raise TelegramError(method, None, type(error).__name__) from None
        if response.is_error:
            raise TelegramError(
                method, response.status_code, _description(response), _retry_after(response)
            ) from None
        return response.json()["result"]

    def _quiet(self, method: str, payload: dict[str, Any]) -> None:
        try:
            self._call(method, payload, 10)
        except TelegramError as error:
            if not any(h in error.description.lower() for h in _HARMLESS):
                raise

    def get_updates(self, offset: int | None, timeout: int) -> list[dict[str, Any]]:
        payload: dict[str, Any] = {"timeout": timeout}
        if offset is not None:
            payload["offset"] = offset
        result: list[dict[str, Any]] = self._call("getUpdates", payload, timeout + 10)
        return result

    def send_message(self, chat_id: int, text: str, buttons: Buttons | None = None) -> int:
        payload: dict[str, Any] = {"chat_id": chat_id, "text": text}
        if buttons:
            row = [{"text": label, "callback_data": data} for label, data in buttons]
            payload["reply_markup"] = {"inline_keyboard": [row]}
        return int(self._call("sendMessage", payload, 10)["message_id"])

    def edit_message_text(self, chat_id: int, message_id: int, text: str) -> None:
        self._quiet("editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": text})

    def answer_callback_query(self, callback_id: str, text: str) -> None:
        self._quiet("answerCallbackQuery", {"callback_query_id": callback_id, "text": text})

    def set_webhook(self, url: str, secret: str, allowed: list[str]) -> None:
        """Telegram delivers updates to `url` with the secret header (the relay, ADR 0035)."""
        self._call(
            "setWebhook", {"url": url, "secret_token": secret, "allowed_updates": allowed}, 10
        )

    def delete_webhook(self) -> None:
        """Back to getUpdates; pending updates are kept."""
        self._call("deleteWebhook", {"drop_pending_updates": False}, 10)

    def download_file(self, file_id: str) -> bytes:
        """A photo or file the user sent (up to 20 MB, the Bot API's limit)."""
        try:
            path = self._call("getFile", {"file_id": file_id}, 10)["file_path"]
        except TelegramError as error:
            if error.status == 400:  # an expired or unknown file id
                raise FileGone(file_id) from None
            raise
        try:
            response = httpx.get(f"{self._files}/{path}", timeout=60)
        except httpx.HTTPError as error:
            raise TelegramError("file download", None, type(error).__name__) from None
        if response.is_error:
            raise TelegramError("file download", response.status_code, "refused") from None
        return response.content


def _retry_after(response: httpx.Response) -> float | None:
    """A 429's `parameters.retry_after`: how long Telegram asks to wait (#261)."""
    try:
        value = (response.json().get("parameters") or {}).get("retry_after")
    except (ValueError, AttributeError):
        return None
    return float(value) if isinstance(value, int | float) else None


def _description(response: httpx.Response) -> str:
    """Telegram's reason for a refusal, e.g. "Bad Request: chat not found"."""
    try:
        return str(response.json().get("description") or response.reason_phrase)
    except ValueError:
        return response.reason_phrase
