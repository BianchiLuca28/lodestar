"""When notifications may go out (#261): quiet hours hold alerts and the digest until they
end; the digest's day sets when the month's digest is built."""

from collections.abc import Sequence
from datetime import time


def parse_hhmm(text: str) -> time:
    hours, minutes = text.split(":")
    return time(int(hours), int(minutes))


def in_quiet_hours(at: time, quiet: Sequence[str]) -> bool:
    """Whether `at` (local time) is inside `[start, end)`; a window may cross midnight
    (["22:00", "08:00"]). An empty list, or the same start and end, means never quiet."""
    if len(quiet) != 2:
        return False
    start, end = parse_hhmm(quiet[0]), parse_hhmm(quiet[1])
    if start == end:
        return False
    if start < end:
        return start <= at < end
    return at >= start or at < end


def digest_due(day_of_month: int, digest_day: int) -> bool:
    """The month's digest (about the month just closed) is built from `digest_day` on."""
    return day_of_month >= digest_day
