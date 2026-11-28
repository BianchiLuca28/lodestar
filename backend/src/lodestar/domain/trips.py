"""Trip mode: while a trip is active, new drafts get its tag (design §7, F9).

User's decisions (28/11/2026): `/viaggio Zante` tags "Vacanza Zante - 2026" (the year the trip
starts, in Rome); a trip lasts 14 days unless `/viaggio Zante 5` says otherwise or `/fine`
ends it earlier. Which trip applies is decided by when a message was sent, not when it was
parsed, so messages read late (PC off) still get the right tag.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

DEFAULT_DAYS = 14
MAX_DAYS = 365
PREFIX = "vacanza"
ROME = ZoneInfo("Europe/Rome")


@dataclass(frozen=True)
class Trip:
    tag: str
    started_at: datetime  # UTC
    expires_at: datetime  # UTC
    ended_at: datetime | None = None  # UTC, set by /fine or by the next /viaggio
    announced_at: datetime | None = None  # UTC, when the bot said it expired
    id: int | None = None  # set once stored

    @property
    def ends_at(self) -> datetime:
        return min(self.expires_at, self.ended_at) if self.ended_at else self.expires_at

    def active_at(self, when: datetime) -> bool:
        return self.started_at <= when < self.ends_at


@dataclass(frozen=True)
class TripArgs:
    name: str
    days: int
    year: int | None = None  # "Parigi 2024": the tag's year instead of the start year


def trip_tag(
    name: str, started_at: datetime, year: int | None = None, timezone: ZoneInfo = ROME
) -> str:
    """ "Zante" → "Vacanza Zante - 2026"; a name already starting with "Vacanza" stays as is."""
    if name.lower().startswith(PREFIX + " "):
        return name
    return f"Vacanza {name} - {year or started_at.astimezone(timezone).year}"


def _number(word: str, low: int, high: int) -> int | None:
    return int(word) if re.fullmatch(r"\d+", word) and low <= int(word) <= high else None


def parse_trip_args(text: str) -> TripArgs | None:
    """ "Parigi - 2024 5" → name, days and year, all but the name optional.

    A trailing number is the length when it is 1–365, then a year when it is 1900–2100 (with
    or without a dash before it). The name needs a letter.
    """
    words = text.split()
    days = _number(words[-1], 1, MAX_DAYS) if words else None
    if days is not None:
        words.pop()
    year = _number(words[-1], 1900, 2100) if words else None
    if year is not None:
        words.pop()
        if words and words[-1] == "-":
            words.pop()
    name = " ".join(words)
    if not re.search(r"[^\W\d_]", name):
        return None
    return TripArgs(name, days or DEFAULT_DAYS, year)


def start_trip(tag: str, at: datetime, days: int = DEFAULT_DAYS) -> Trip:
    return Trip(tag=tag, started_at=at, expires_at=at + timedelta(days=days))


def active_trip(trips: Iterable[Trip], when: datetime) -> Trip | None:
    """The trip whose tag a message sent at `when` gets: the newest one active then."""
    active = [t for t in trips if t.active_at(when)]
    return max(active, key=lambda t: t.started_at, default=None)


def needs_announcement(trip: Trip, now: datetime) -> bool:
    """A trip that ran out by itself (no /fine, not replaced) and was not announced yet."""
    return trip.ended_at is None and trip.announced_at is None and trip.expires_at <= now
