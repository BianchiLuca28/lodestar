"""Each background job's and dependency's last run and last error, for /api/health and the
sidebar (#261). Kept in memory: it starts fresh at each restart."""

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class JobState:
    name: str
    last_run: datetime | None = None
    last_ok: datetime | None = None
    last_error: str | None = None
    last_error_at: datetime | None = None
    failing_since: datetime | None = None  # None: fine now


def describe(error: BaseException) -> str:
    """One line for the log and the page: the type and the message, no traceback."""
    text = " ".join(str(error).split())
    return f"{type(error).__name__}: {text}"[:300] if text else type(error).__name__


def _now() -> datetime:
    return datetime.now(UTC)


class JobStatus:
    def __init__(self) -> None:
        self._states: dict[str, JobState] = {}
        self._lock = threading.Lock()

    def _get(self, name: str) -> JobState:
        return self._states.get(name) or JobState(name)

    def started(self, name: str, now: datetime) -> None:
        with self._lock:
            self._states[name] = replace(self._get(name), last_run=now)

    def succeeded(self, name: str, now: datetime) -> bool:
        """Records a success; True when it was failing until now (a recovery)."""
        with self._lock:
            state = self._get(name)
            self._states[name] = replace(state, last_ok=now, failing_since=None)
            return state.failing_since is not None

    def failed(self, name: str, error: BaseException, now: datetime) -> bool:
        """Records a failure; True when it's the first of a run of failures."""
        with self._lock:
            state = self._get(name)
            self._states[name] = replace(
                state,
                last_error=describe(error),
                last_error_at=now,
                failing_since=state.failing_since or now,
            )
            return state.failing_since is None

    def run(self, name: str, job: Callable[[], object], now: Callable[[], datetime] = _now) -> None:
        """A scheduled job: never raises (no traceback in the log every run); logged once when
        it starts failing and once when it works again."""
        self.started(name, now())
        try:
            job()
        except Exception as error:
            if self.failed(name, error, now()):
                log.warning("job %s failed: %s", name, describe(error))
            log.debug("job %s failed", name, exc_info=True)
            return
        if self.succeeded(name, now()):
            log.info("job %s works again", name)

    def snapshot(self) -> list[JobState]:
        with self._lock:
            return sorted(self._states.values(), key=lambda s: s.name)
