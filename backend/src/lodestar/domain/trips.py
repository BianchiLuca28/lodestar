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
    ended_at: datetime | None = None  # UTC, set by /fine

    @property
    def ends_at(self) -> datetime:
        return min(self.expires_at, self.ended_at) if self.ended_at else self.expires_at

    def active_at(self, when: datetime) -> bool:
        return self.started_at <= when < self.ends_at


@dataclass(frozen=True)
class TripArgs:
    name: str
    days: int


def trip_tag(name: str, started_at: datetime, timezone: ZoneInfo = ROME) -> str:
    """ "Zante" → "Vacanza Zante - 2026"; a name already starting with "Vacanza" stays as is."""
    if name.lower().startswith(PREFIX + " "):
        return name
    return f"Vacanza {name} - {started_at.astimezone(timezone).year}"


def parse_trip_args(text: str) -> TripArgs | None:
    """ "Zante 5" → name and days; a trailing number is the length when it is 1–365."""
    words = text.split()
    days = DEFAULT_DAYS
    if words and re.fullmatch(r"\d+", words[-1]) and 1 <= int(words[-1]) <= MAX_DAYS:
        days = int(words.pop())
    return TripArgs(" ".join(words), days) if words else None


def start_trip(tag: str, at: datetime, days: int = DEFAULT_DAYS) -> Trip:
    return Trip(tag=tag, started_at=at, expires_at=at + timedelta(days=days))


def active_trip(trips: Iterable[Trip], when: datetime) -> Trip | None:
    """The trip whose tag a message sent at `when` gets: the newest one active then."""
    active = [t for t in trips if t.active_at(when)]
    return max(active, key=lambda t: t.started_at, default=None)
