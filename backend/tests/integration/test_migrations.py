import sqlite3
from pathlib import Path

import pytest

from lodestar.adapters.db.engine import current_revision, downgrade_all, downgrade_to, migrate

TABLES = {
    "transactions",
    "balance_checks",
    "planned_expenses",
    "instruments",
    "trades",
    "drafts",
    "draft_versions",
    "inbound_messages",
    "app_state",
    "trips",
    "transaction_embeddings",
    "prices",
}
HEAD = "0016"


def tables(db: Path) -> set[str]:
    with sqlite3.connect(db) as conn:
        rows = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    return {r[0] for r in rows} - {"alembic_version"}


def insert(db: Path, amount: int, from_account: str | None, to_account: str | None) -> None:
    with sqlite3.connect(db) as conn:
        conn.execute(
            "INSERT INTO transactions (date, amount_cents, from_account, to_account, category,"
            " exclude_from_stats, source, created_at)"
            " VALUES ('2026-03-14', ?, ?, ?, 'X', 0, 'manual', '2026-03-14T10:00:00')",
            (amount, from_account, to_account),
        )


def test_upgrade_creates_tables_in_wal_mode(tmp_path: Path) -> None:
    db = tmp_path / "lodestar.db"
    migrate(db)
    assert tables(db) == TABLES
    assert current_revision(db) == HEAD
    with sqlite3.connect(db) as conn:
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"


def test_upgrade_is_idempotent(tmp_path: Path) -> None:
    db = tmp_path / "lodestar.db"
    migrate(db)
    migrate(db)
    assert current_revision(db) == HEAD


def test_valid_transaction_accepted(tmp_path: Path) -> None:
    db = tmp_path / "lodestar.db"
    migrate(db)
    insert(db, 1250, "Banca Aurora", None)


@pytest.mark.parametrize(
    ("amount", "from_account", "to_account"),
    [(0, "Banca Aurora", None), (-5, "Banca Aurora", None), (100, None, None)],
)
def test_check_constraints(
    tmp_path: Path, amount: int, from_account: str | None, to_account: str | None
) -> None:
    db = tmp_path / "lodestar.db"
    migrate(db)
    with pytest.raises(sqlite3.IntegrityError):
        insert(db, amount, from_account, to_account)


def test_downgrade_removes_everything(tmp_path: Path) -> None:
    db = tmp_path / "lodestar.db"
    migrate(db)
    downgrade_all(db)
    assert tables(db) == set()
    assert current_revision(db) is None


def test_models_match_migrations(tmp_path: Path) -> None:
    from alembic.autogenerate import compare_metadata
    from alembic.runtime.migration import MigrationContext
    from sqlmodel import SQLModel

    import lodestar.adapters.db.tables  # noqa: F401
    from lodestar.adapters.db.engine import make_engine

    db = tmp_path / "lodestar.db"
    migrate(db)
    engine = make_engine(db)
    with engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), SQLModel.metadata)
    engine.dispose()
    assert diff == [], "SQLModel tables and migrations disagree; add a migration"


def test_0013_makes_imported_instruments_manual_and_keeps_them(tmp_path: Path) -> None:
    db = tmp_path / "lodestar.db"
    migrate(db)
    downgrade_to(db, "0015")  # 0016: trades' own lines
    with sqlite3.connect(db) as conn:  # an instrument as the initial import left it, before 0013
        conn.execute("DROP TABLE prices")
        conn.execute("ALTER TABLE instruments DROP COLUMN price_symbol")
        conn.execute(
            "INSERT INTO instruments (ticker, isin, name, asset_class, tax_rate, bucket)"
            " VALUES ('VWCE', 'IE00BK5BQT80', 'Vanguard FTSE All-World', 'equity_etf',"
            " '0.26', 'P4')"
        )
        conn.execute("UPDATE alembic_version SET version_num = '0012'")
    migrate(db)
    with sqlite3.connect(db) as conn:
        row = conn.execute(
            "SELECT ticker, isin, name, asset_class, tax_rate, bucket, price_provider, price_symbol"
            " FROM instruments"
        ).fetchone()
    assert row == (
        "VWCE",
        "IE00BK5BQT80",
        "Vanguard FTSE All-World",
        "equity_etf",
        "0.26",
        "P4",
        "manual",
        None,
    )


def test_0015_moves_tradegate_instruments_to_borsa_italiana(tmp_path: Path) -> None:
    db = tmp_path / "lodestar.db"
    migrate(db)
    downgrade_to(db, "0015")
    with sqlite3.connect(db) as conn:  # set to Tradegate in #97, before 0015
        conn.execute(
            "INSERT INTO instruments (ticker, isin, name, asset_class, tax_rate, bucket,"
            " price_provider) VALUES ('BTP', 'IT0005494239', 'BTP', 'govt_bond', '0.125', 'P3',"
            " 'tradegate')"
        )
        conn.execute("UPDATE alembic_version SET version_num = '0014'")
    migrate(db)
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT price_provider FROM instruments").fetchone() == (
            "borsa_italiana",
        )


def test_0016_imported_trades_own_none_of_their_lines(tmp_path: Path) -> None:
    db = tmp_path / "lodestar.db"
    migrate(db)
    downgrade_to(db, "0015")
    with sqlite3.connect(db) as conn:  # a trade as the initial import left it
        conn.execute(
            "INSERT INTO instruments (isin, name, asset_class, tax_rate, bucket)"
            " VALUES ('IE00BK5BQT80', 'VWCE', 'equity_etf', '0.26', 'P4')"
        )
        conn.execute(
            "INSERT INTO trades (date, instrument_id, side, quantity, price,"
            " accrued_interest_cents, fees_cents, account)"
            " VALUES ('2026-07-29', 1, 'buy', '3', '120', 0, 295, 'Fineco')"
        )
    migrate(db)
    with sqlite3.connect(db) as conn:
        row = conn.execute(
            "SELECT fees_cents, taxes_cents, fees_transaction_id, taxes_transaction_id,"
            " owns_lines FROM trades"
        ).fetchone()
    assert row == (295, 0, None, None, 0)
