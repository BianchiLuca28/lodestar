"""Agent answers streamed as NDJSON (#256): the agent works in a thread, the response reads its
events, and a closed connection (Stop, a closed tab, another thread opened) sets the cancel flag
the agent's loop checks. One answer at a time per chat thread."""

import asyncio
import queue
import threading
from collections.abc import AsyncIterator, Callable

from fastapi.responses import StreamingResponse

from lodestar.ai.graphs.react import Cancelled
from lodestar.domain.errors import Conflict

POLL_S = 0.02
# nginx buffers proxied responses by default: an answer would arrive all at once.
HEADERS = {"X-Accel-Buffering": "no", "Cache-Control": "no-cache"}

Put = Callable[[bytes], None]


class AgentRuns:
    """The answers being written, by chat thread: each has its cancel flag."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._running: dict[str, threading.Event] = {}

    def start(self, key: str) -> threading.Event:
        with self._lock:
            if key in self._running:
                raise Conflict("error.chatBusy", f"thread {key} is still answering")
            cancel = threading.Event()
            self._running[key] = cancel
            return cancel

    def finish(self, key: str, cancel: threading.Event) -> None:
        with self._lock:
            if self._running.get(key) is cancel:
                del self._running[key]

    def running(self, key: str) -> bool:
        with self._lock:
            return key in self._running


def agent_stream(
    work: Callable[[Put], None],
    cancel: threading.Event,
    first: bytes | None = None,
    done: Callable[[], None] = lambda: None,
) -> StreamingResponse:
    """Run `work(put)` in a thread and stream what it puts. `work` handles its own errors;
    `done` runs in the thread when it ends, however it ends."""
    events: queue.Queue[bytes | None] = queue.Queue()
    if first is not None:
        events.put(first)

    def run() -> None:
        try:
            work(events.put)
        except Cancelled:  # stopped: nobody is reading any more
            pass
        finally:
            done()
            events.put(None)

    async def stream() -> AsyncIterator[bytes]:
        threading.Thread(target=run, name="agent", daemon=True).start()
        try:
            while True:
                try:
                    item = events.get_nowait()
                except queue.Empty:
                    await asyncio.sleep(POLL_S)
                    continue
                if item is None:
                    return
                yield item
        finally:  # the client went away, or the answer is over: either way the agent stops
            cancel.set()

    return StreamingResponse(stream(), media_type="application/x-ndjson", headers=HEADERS)
