from datetime import UTC, datetime, timedelta

import pytest

from lodestar.domain.trips import (
    DEFAULT_DAYS,
    Trip,
    TripArgs,
    active_trip,
    needs_announcement,
    parse_trip_args,
    start_trip,
    trip_tag,
)

START = datetime(2026, 8, 10, 9, 0, tzinfo=UTC)


def test_the_tag_is_vacanza_name_and_the_year_of_the_start() -> None:
    assert trip_tag("Zante", START) == "Vacanza Zante - 2026"
    assert trip_tag("vacanza Zante - 2025", START) == "vacanza Zante - 2025"  # used as is
    assert trip_tag("Vacanze di Natale", START) == "Vacanza Vacanze di Natale - 2026"


def test_a_given_year_replaces_the_start_year() -> None:
    assert trip_tag("Parigi", START, 2024) == "Vacanza Parigi - 2024"


def test_new_year_s_eve_in_rome_is_already_the_next_year() -> None:
    late = datetime(2026, 12, 31, 23, 30, tzinfo=UTC)  # 00:30 on 1/1/2027 in Rome
    assert trip_tag("Vienna", late) == "Vacanza Vienna - 2027"


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        ("Zante", TripArgs("Zante", DEFAULT_DAYS)),
        ("Zante 5", TripArgs("Zante", 5)),
        ("  Costa   Azzurra  10 ", TripArgs("Costa Azzurra", 10)),
        ("Parigi 2024", TripArgs("Parigi", DEFAULT_DAYS, 2024)),  # a year, not a length
        ("Parigi - 2024", TripArgs("Parigi", DEFAULT_DAYS, 2024)),
        ("Parigi 2024 5", TripArgs("Parigi", 5, 2024)),
        ("Parigi 300", TripArgs("Parigi", 300)),
        ("5", None),  # no name
        ("2024", None),
        ("---", None),  # no letters
        ("", None),
    ],
)
def test_the_command_takes_a_name_and_optional_days(args: str, expected: TripArgs | None) -> None:
    assert parse_trip_args(args) == expected


def test_a_trip_expires_after_its_days() -> None:
    trip = start_trip("Vacanza Zante - 2026", START, 14)
    assert trip.expires_at == START + timedelta(days=14)
    assert active_trip([trip], START) == trip
    assert active_trip([trip], START + timedelta(days=13, hours=23)) == trip
    assert active_trip([trip], START + timedelta(days=14)) is None
    assert active_trip([trip], START - timedelta(minutes=1)) is None


def test_an_ended_trip_stops_at_its_end() -> None:
    trip = start_trip("Vacanza Zante - 2026", START, 14)
    ended = Trip(trip.tag, trip.started_at, trip.expires_at, START + timedelta(days=3))
    assert active_trip([ended], START + timedelta(days=2)) == ended
    assert active_trip([ended], START + timedelta(days=3)) is None


def test_the_newest_trip_wins_when_two_overlap() -> None:
    first = start_trip("Vacanza A - 2026", START, 14)
    second = start_trip("Vacanza B - 2026", START + timedelta(days=2), 14)
    assert active_trip([first, second], START + timedelta(days=3)) == second
    assert active_trip([first, second], START + timedelta(days=1)) == first


def test_only_trips_that_expired_by_themselves_are_announced() -> None:
    expired = start_trip("Vacanza A - 2026", START, 1)
    later = START + timedelta(days=2)
    assert needs_announcement(expired, later)
    assert not needs_announcement(expired, START + timedelta(hours=1))  # still active
    ended = Trip(expired.tag, expired.started_at, expired.expires_at, START + timedelta(hours=2))
    assert not needs_announcement(ended, later)  # /fine or replaced
    announced = Trip(expired.tag, expired.started_at, expired.expires_at, announced_at=later)
    assert not needs_announcement(announced, later)
