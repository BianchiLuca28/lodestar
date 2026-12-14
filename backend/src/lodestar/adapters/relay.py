"""The Telegram relay's client (ADR 0035, #243): read the waiting updates, then ack them."""

from typing import Any, Protocol

import httpx


class RelayClient(Protocol):
    def inbound(self) -> list[dict[str, Any]]: ...  # Telegram updates, oldest first
    def ack(self, update_ids: list[int]) -> None: ...  # the relay forgets them


class HttpRelayClient:
    """The relay's function URL with the app's key; nothing else is sent."""

    def __init__(self, url: str, key: str, timeout: float = 20) -> None:
        self._url = url.rstrip("/")
        self._headers = {"Authorization": f"Bearer {key}"}
        self._timeout = timeout

    def inbound(self) -> list[dict[str, Any]]:
        response = httpx.get(f"{self._url}/inbound", headers=self._headers, timeout=self._timeout)
        response.raise_for_status()
        updates: list[dict[str, Any]] = response.json()["updates"]
        return updates

    def ack(self, update_ids: list[int]) -> None:
        response = httpx.post(
            f"{self._url}/inbound/ack",
            headers=self._headers,
            json={"update_ids": update_ids},
            timeout=self._timeout,
        )
        response.raise_for_status()
