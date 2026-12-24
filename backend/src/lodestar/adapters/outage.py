"""A dependency that's down (Ollama, the network, Telegram, the relay), #261: logged once when
it fails and once when it's back, with a growing wait between attempts instead of a traceback
every 30 seconds. Telegram's "retry after" is waited exactly."""

import logging
from datetime import datetime, timedelta

from lodestar.adapters.job_status import JobStatus, describe

log = logging.getLogger(__name__)

FIRST_WAIT = timedelta(seconds=30)
LONGEST_WAIT = timedelta(minutes=10)


class Outage:
    def __init__(self, name: str, status: JobStatus | None = None) -> None:
        self.name = name
        self._status = status
        self.failures = 0
        self.since: datetime | None = None
        self.next_try: datetime | None = None

    def due(self, now: datetime) -> bool:
        """Whether to try now: always while it works, after the wait while it's down."""
        return self.next_try is None or now >= self.next_try

    def failed(self, error: BaseException, now: datetime, retry_after: float | None = None) -> None:
        self.failures += 1
        if self.since is None:
            self.since = now
            log.warning("%s is unreachable: %s; retrying with a growing wait",
                        self.name, describe(error))  # fmt: skip
        log.debug("%s failed", self.name, exc_info=error)
        if retry_after is not None:
            wait = timedelta(seconds=retry_after)
        else:
            wait = min(FIRST_WAIT * (2 ** min(self.failures - 1, 10)), LONGEST_WAIT)
        self.next_try = now + wait
        if self._status is not None:
            self._status.failed(self.name, error, now)

    def ok(self, now: datetime) -> None:
        if self.since is not None:
            log.info("%s is back after %s", self.name, _duration(now - self.since))
        self.failures, self.since, self.next_try = 0, None, None
        if self._status is not None:
            self._status.succeeded(self.name, now)


def _duration(delta: timedelta) -> str:
    minutes = int(delta.total_seconds() // 60)
    return f"{minutes} min" if minutes else f"{int(delta.total_seconds())} s"
