"""Quiet hours and the digest's day (#261)."""

from datetime import time

import pytest
from pydantic import ValidationError

from lodestar.config.models import NotificationsConfig
from lodestar.domain.notifications import digest_due, in_quiet_hours

NIGHT = ["22:00", "08:00"]


@pytest.mark.parametrize(
    ("at", "quiet"),
    [(time(22, 0), True), (time(23, 0), True), (time(0, 30), True), (time(7, 59), True),
     (time(8, 0), False), (time(12, 0), False), (time(21, 59), False)],
)  # fmt: skip
def test_a_window_across_midnight(at: time, quiet: bool) -> None:
    assert in_quiet_hours(at, NIGHT) is quiet


def test_a_window_within_the_day_and_no_window() -> None:
    assert in_quiet_hours(time(13, 30), ["13:00", "15:00"])
    assert not in_quiet_hours(time(15, 0), ["13:00", "15:00"])
    assert not in_quiet_hours(time(23, 0), [])
    assert not in_quiet_hours(time(23, 0), ["10:00", "10:00"])


def test_the_digest_is_built_from_its_day_on() -> None:
    assert not digest_due(4, 5)
    assert digest_due(5, 5) and digest_due(20, 5)
    assert digest_due(1, 1)


@pytest.mark.parametrize("bad", [["22:00"], ["22", "08:00"], ["25:00", "08:00"], ["a", "b"]])
def test_quiet_hours_must_be_two_times(bad: list[str]) -> None:
    with pytest.raises(ValidationError):
        NotificationsConfig(quiet_hours=bad)
