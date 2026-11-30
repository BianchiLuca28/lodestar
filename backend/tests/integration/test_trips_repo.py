from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi import FastAPI

from lodestar.adapters.db.trips_repo import TripRepository

START = datetime(2026, 8, 10, 9, 0, tzinfo=UTC)


def test_start_end_and_lookup_by_time(app: FastAPI) -> None:
    trips = TripRepository(app.state.engine)
    assert trips.current(START) is None

    started = trips.start("Vacanza Zante - 2026", START, 14)
    assert started.trip.expires_at == START + timedelta(days=14)
    assert started.replaced is None and not started.extended
    assert trips.tag_at(START + timedelta(days=1)) == "Vacanza Zante - 2026"

    ended = trips.end(START + timedelta(days=3))
    assert ended is not None and ended.tag == "Vacanza Zante - 2026"
    assert trips.tag_at(START + timedelta(days=2)) == "Vacanza Zante - 2026"  # still, before /fine
    assert trips.tag_at(START + timedelta(days=4)) is None
    assert trips.end(START + timedelta(days=5)) is None  # nothing to end


def test_a_new_trip_closes_the_active_one(app: FastAPI) -> None:
    trips = TripRepository(app.state.engine)
    trips.start("Vacanza A - 2026", START, 14)
    started = trips.start("Vacanza B - 2026", START + timedelta(days=2), 14)
    assert started.replaced is not None and started.replaced.tag == "Vacanza A - 2026"
    assert trips.tag_at(START + timedelta(days=1)) == "Vacanza A - 2026"
    assert trips.tag_at(START + timedelta(days=5)) == "Vacanza B - 2026"
    assert trips.tag_at(START + timedelta(days=15)) == "Vacanza B - 2026"  # A ended at B's start


def test_the_same_trip_again_is_extended(app: FastAPI) -> None:
    trips = TripRepository(app.state.engine)
    trips.start("Vacanza Zante - 2026", START, 14)
    again = trips.start("Vacanza Zante - 2026", START + timedelta(days=10), 7)
    assert again.extended and again.replaced is None
    assert again.trip.started_at == START  # the same trip
    assert again.trip.expires_at == START + timedelta(days=17)
    assert len(trips.all()) == 1
    assert trips.tag_at(START + timedelta(days=16)) == "Vacanza Zante - 2026"


def test_expired_trips_are_announced_once(app: FastAPI) -> None:
    trips = TripRepository(app.state.engine)
    trips.start("Vacanza A - 2026", START, 1)
    trips.start("Vacanza B - 2026", START + timedelta(days=3), 1)
    trips.end(START + timedelta(days=3, hours=1))  # /fine: never announced
    later = START + timedelta(days=10)
    [expired] = trips.expired_unannounced(later)
    assert expired.tag == "Vacanza A - 2026"
    assert expired.id is not None
    trips.mark_announced(expired.id, later)
    assert trips.expired_unannounced(later) == []


def test_trips_expired_before_the_upgrade_are_not_announced(tmp_path: Path) -> None:
    import sqlite3
    from contextlib import closing

    from lodestar.adapters.db.engine import downgrade_to, make_engine, migrate

    db = tmp_path / "lodestar.db"
    migrate(db)
    TripRepository(make_engine(db)).start("Vacanza Vecchia - 2026", START, 1)
    downgrade_to(db, "0015")  # 0016: trades' own lines
    with closing(sqlite3.connect(db)) as conn:  # the database before migration 0010
        conn.execute("ALTER TABLE trips DROP COLUMN announced_at")
        conn.execute("ALTER TABLE transactions DROP COLUMN updated_at")
        conn.execute("DROP TABLE prices")
        conn.execute("ALTER TABLE instruments DROP COLUMN price_symbol")
        conn.execute("UPDATE alembic_version SET version_num = '0009'")
        conn.commit()
    migrate(db)
    assert TripRepository(make_engine(db)).expired_unannounced(datetime.now(UTC)) == []
