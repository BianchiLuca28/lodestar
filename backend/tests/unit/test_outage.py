"""A dependency that's down is logged once when it fails and once when it recovers, with a
growing wait between attempts (#261); job status for /api/health."""

import logging
from datetime import UTC, datetime, timedelta

import pytest

from lodestar.adapters.job_status import JobStatus
from lodestar.adapters.outage import Outage

T0 = datetime(2026, 12, 23, 10, tzinfo=UTC)


def test_the_wait_doubles_from_30_seconds_up_to_10_minutes() -> None:
    outage = Outage("telegram")
    waits = []
    now = T0
    for _ in range(7):
        outage.failed(ConnectionError("no network"), now)
        assert outage.next_try is not None
        waits.append(outage.next_try - now)
        assert not outage.due(now) and outage.due(outage.next_try)
        now = outage.next_try
    assert waits == [timedelta(seconds=s) for s in (30, 60, 120, 240, 480, 600, 600)]


def test_a_retry_after_is_waited_exactly() -> None:
    outage = Outage("telegram")
    outage.failed(ConnectionError("429 Too Many Requests"), T0, retry_after=42)
    assert outage.next_try == T0 + timedelta(seconds=42)


def test_logged_once_when_it_fails_and_once_when_it_recovers(
    caplog: pytest.LogCaptureFixture,
) -> None:
    outage = Outage("ollama")
    with caplog.at_level(logging.INFO, logger="lodestar"):
        for i in range(5):
            outage.failed(ConnectionError("connection refused"), T0 + timedelta(minutes=i))
        outage.ok(T0 + timedelta(minutes=10))
        outage.ok(T0 + timedelta(minutes=11))
    lines = [(r.levelname, r.getMessage()) for r in caplog.records]
    assert len(lines) == 2
    assert lines[0][0] == "WARNING" and "ollama" in lines[0][1]
    assert "connection refused" in lines[0][1]
    assert lines[1][0] == "INFO" and "ollama" in lines[1][1] and "back" in lines[1][1]
    assert all(r.exc_info is None for r in caplog.records)  # no tracebacks
    assert outage.due(T0 + timedelta(minutes=11))


def test_an_outage_reports_into_the_job_status() -> None:
    status = JobStatus()
    outage = Outage("telegram", status)
    outage.failed(ConnectionError("no network"), T0)
    (entry,) = status.snapshot()
    assert (entry.name, entry.failing_since, entry.last_error) == (
        "telegram",
        T0,
        "ConnectionError: no network",
    )
    outage.ok(T0 + timedelta(minutes=1))
    (entry,) = status.snapshot()
    assert entry.failing_since is None and entry.last_ok == T0 + timedelta(minutes=1)


def test_a_job_that_raises_is_recorded_and_logged_once(
    caplog: pytest.LogCaptureFixture,
) -> None:
    status = JobStatus()
    calls = iter([RuntimeError("disk full"), RuntimeError("disk full"), None])

    def job() -> None:
        error = next(calls)
        if error:
            raise error

    with caplog.at_level(logging.INFO, logger="lodestar"):
        for i in range(3):
            status.run("backup", job, now=lambda i=i: T0 + timedelta(hours=i))
    (entry,) = status.snapshot()
    assert entry.last_run == T0 + timedelta(hours=2) and entry.failing_since is None
    assert entry.last_error == "RuntimeError: disk full"  # the last one, kept for reference
    assert entry.last_error_at == T0 + timedelta(hours=1)
    levels = [r.levelname for r in caplog.records]
    assert levels == ["WARNING", "INFO"]  # failed once (not twice), then recovered
