from datetime import UTC, datetime, timedelta

from fastapi import FastAPI

from lodestar.adapters.db.trips_repo import TripRepository

START = datetime(2026, 8, 10, 9, 0, tzinfo=UTC)


def test_start_end_and_lookup_by_time(app: FastAPI) -> None:
    trips = TripRepository(app.state.engine)
    assert trips.current(START) is None

    started = trips.start("Vacanza Zante - 2026", START, 14)
    assert started.expires_at == START + timedelta(days=14)
    assert trips.tag_at(START + timedelta(days=1)) == "Vacanza Zante - 2026"

    ended = trips.end(START + timedelta(days=3))
    assert ended is not None and ended.tag == "Vacanza Zante - 2026"
    assert trips.tag_at(START + timedelta(days=2)) == "Vacanza Zante - 2026"  # still, before /fine
    assert trips.tag_at(START + timedelta(days=4)) is None
    assert trips.end(START + timedelta(days=5)) is None  # nothing to end


def test_a_new_trip_closes_the_active_one(app: FastAPI) -> None:
    trips = TripRepository(app.state.engine)
    trips.start("Vacanza A - 2026", START, 14)
    trips.start("Vacanza B - 2026", START + timedelta(days=2), 14)
    assert trips.tag_at(START + timedelta(days=1)) == "Vacanza A - 2026"
    assert trips.tag_at(START + timedelta(days=5)) == "Vacanza B - 2026"
    assert trips.tag_at(START + timedelta(days=15)) == "Vacanza B - 2026"  # A ended at B's start
