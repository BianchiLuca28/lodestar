import sqlite3
from pathlib import Path

import pytest

from lodestar.adapters.db.engine import (
    MigrationFailed,
    current_revision,
    downgrade_all,
    downgrade_to,
    migrate,
    upgrade_to,
)

TABLES = {
    "transactions",
    "balance_checks",
    "planned_expenses",
    "instruments",
    "trades",
    "digests",
    "drafts",
    "sent_alerts",
    "knowledge_files",
    "knowledge_ocr_pages",
    "knowledge_chunks",
    "chat_threads",
    "plan_proposals",
    "draft_versions",
    "idempotency_keys",
    "inbound_messages",
    "app_state",
    "trips",
    "transaction_embeddings",
    "prices",
    "bank_imports",
    "bank_formats",
}
HEAD = "0038"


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


def test_the_checkpointer_tables_are_left_alone_by_migrations(tmp_path: Path) -> None:
    import sqlite3

    from alembic.autogenerate import compare_metadata
    from alembic.runtime.migration import MigrationContext
    from langgraph.checkpoint.sqlite import SqliteSaver
    from sqlmodel import SQLModel

    import lodestar.adapters.db.tables  # noqa: F401
    from lodestar.adapters.db.engine import include_object, make_engine

    db = tmp_path / "lodestar.db"
    migrate(db)
    conn = sqlite3.connect(db)
    SqliteSaver(conn).setup()
    conn.close()
    migrate(db)  # again: nothing to do, nothing dropped
    engine = make_engine(db)
    with engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"include_object": include_object})
        diff = compare_metadata(context, SQLModel.metadata)
    engine.dispose()
    assert diff == []
    assert {"checkpoints", "writes"} <= tables(db)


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
    upgrade_to(db, "0016")
    with sqlite3.connect(db) as conn:
        row = conn.execute(
            "SELECT fees_cents, taxes_cents, fees_transaction_id, taxes_transaction_id,"
            " owns_lines FROM trades"
        ).fetchone()
    assert row == (295, 0, None, None, 0)


def trade_at_0016(tmp_path: Path, owns_lines: bool) -> Path:
    """A database at 0016 holding one trade, converted by `make own-trades` (#122) or not."""
    db = tmp_path / "lodestar.db"
    upgrade_to(db, "0016")
    with sqlite3.connect(db) as conn:
        conn.execute(
            "INSERT INTO instruments (isin, name, asset_class, tax_rate, bucket)"
            " VALUES ('IE00BK5BQT80', 'VWCE', 'equity_etf', '0.26', 'P4')"
        )
        conn.execute(
            "INSERT INTO trades (date, instrument_id, side, quantity, price,"
            " accrued_interest_cents, fees_cents, account, owns_lines)"
            f" VALUES ('2026-07-29', 1, 'buy', '3', '120', 0, 295, 'Fineco', {int(owns_lines)})"
        )
    return db


def trade_columns(db: Path) -> list[str]:
    with sqlite3.connect(db) as conn:
        return [row[1] for row in conn.execute("PRAGMA table_info(trades)")]


def test_0017_drops_owns_lines_once_every_trade_owns_its_lines(tmp_path: Path) -> None:
    db = trade_at_0016(tmp_path, owns_lines=True)
    upgrade_to(db, "0017")
    assert current_revision(db) == "0017"
    assert "owns_lines" not in trade_columns(db)
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT fees_cents FROM trades").fetchall() == [(295,)]


def test_0017_refuses_while_a_trade_does_not_own_its_lines(tmp_path: Path) -> None:
    db = trade_at_0016(tmp_path, owns_lines=False)
    with pytest.raises(MigrationFailed, match="make own-trades"):
        migrate(db)
    assert current_revision(db) == "0016"
    assert "owns_lines" in trade_columns(db)


def test_0017_downgrade_marks_every_trade_as_owning_its_lines(tmp_path: Path) -> None:
    db = trade_at_0016(tmp_path, owns_lines=True)
    upgrade_to(db, "0017")
    downgrade_to(db, "0016")
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT owns_lines FROM trades").fetchall() == [(1,)]


def test_0018_bonds_with_a_rate_become_fixed_the_rest_stay_to_complete(tmp_path: Path) -> None:
    db = tmp_path / "lodestar.db"
    upgrade_to(db, "0017")
    with sqlite3.connect(db) as conn:
        conn.executemany(
            "INSERT INTO instruments (isin, name, asset_class, tax_rate, bucket, maturity,"
            " coupon_rate, coupon_dates) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                ("IT0005494239", "BTP", "govt_bond", "0.125", "P3", "2032-11-15", "0.025",
                 "05-15,11-15"),
                ("DE0001102580", "Bund", "govt_bond", "0.125", "P3", "2032-02-15", None, None),
                ("IE00BK5BQT80", "VWCE", "equity_etf", "0.26", "P4", None, None, None),
            ],
        )  # fmt: skip
    migrate(db)
    with sqlite3.connect(db) as conn:
        rows = conn.execute(
            "SELECT name, coupon_kind, coupon_steps FROM instruments ORDER BY id"
        ).fetchall()
    assert rows == [("BTP", "fixed", None), ("Bund", None, None), ("VWCE", None, None)]


def test_0019_drafts_belong_to_a_bank_import(tmp_path: Path) -> None:
    db = tmp_path / "lodestar.db"
    upgrade_to(db, "0018")
    with sqlite3.connect(db) as conn:  # a draft and its version, as a real database has them
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute(
            "INSERT INTO drafts (status, version, source, created_at)"
            " VALUES ('pending', 1, 'telegram', '2026-11-30 10:00:00')"
        )
        conn.execute(
            "INSERT INTO draft_versions (draft_id, version, lines, author, created_at)"
            " VALUES (1, 1, '[]', 'ai', '2026-11-30 10:00:00')"
        )
    migrate(db)
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT id, bank_import_id FROM drafts").fetchall() == [(1, None)]
        columns = {row[1] for row in conn.execute("PRAGMA table_info(drafts)")}
        imports = {row[1] for row in conn.execute("PRAGMA table_info(bank_imports)")}
    assert "bank_import_id" in columns
    assert {"account", "format", "file_name", "created_at", "rows_read", "skipped"} <= imports
    downgrade_to(db, "0018")
    with sqlite3.connect(db) as conn:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(drafts)")}
        assert conn.execute("SELECT COUNT(*) FROM draft_versions").fetchone() == (1,)
    assert "bank_import_id" not in columns
    assert "bank_imports" not in tables(db)


def test_0020_drafts_can_wait_for_a_category_suggestion(tmp_path: Path) -> None:
    db = tmp_path / "lodestar.db"
    upgrade_to(db, "0019")
    # Drafts from before #137: (status, source, author of the current version)
    drafts = [
        ("pending", "bank_xlsx", "ai"),  # imported, untouched: gets a suggestion
        ("pending", "bank_xlsx", "user"),  # imported, edited by the user: left alone
        ("approved", "bank_xlsx", "ai"),  # decided
        ("pending", "telegram", "ai"),  # not imported
    ]
    with sqlite3.connect(db) as conn:
        conn.execute("PRAGMA foreign_keys=ON")
        for number, (status, source, author) in enumerate(drafts, start=1):
            conn.execute(
                "INSERT INTO drafts (id, status, version, source, created_at)"
                " VALUES (?, ?, 1, ?, '2026-11-30 10:00:00')",
                (number, status, source),
            )
            conn.execute(
                "INSERT INTO draft_versions (draft_id, version, lines, author, created_at)"
                " VALUES (?, 1, '[]', ?, '2026-11-30 10:00:00')",
                (number, author),
            )
    migrate(db)
    with sqlite3.connect(db) as conn:
        rows = conn.execute("SELECT id, suggestion, bank_category FROM drafts").fetchall()
    assert rows == [(1, "queued", None), (2, None, None), (3, None, None), (4, None, None)]
    downgrade_to(db, "0019")
    with sqlite3.connect(db) as conn:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(drafts)")}
        assert conn.execute("SELECT COUNT(*) FROM draft_versions").fetchone() == (4,)
    assert not {"suggestion", "bank_category"} & columns


def test_0024_a_receipt_draft_keeps_its_photo_and_text(tmp_path: Path) -> None:
    db = tmp_path / "lodestar.db"
    upgrade_to(db, "0023")
    with sqlite3.connect(db) as conn:  # a Telegram receipt as #141 and #156 stored it
        conn.execute(
            "INSERT INTO inbound_messages (telegram_update_id, kind, chat_id, file_path, ocr_text,"
            " sent_at, received_at, raw) VALUES (9, 'photo', 42, '9.jpg', 'TOTALE 4,48',"
            " '2026-12-05 21:00:00', '2026-12-05 21:00:01', '{}')"
        )
        for source, inbound in (("receipt", 1), ("telegram", None)):
            conn.execute(
                "INSERT INTO drafts (status, version, source, inbound_message_id, created_at)"
                " VALUES ('pending', 1, ?, ?, '2026-12-05 21:01:00')",
                (source, inbound),
            )
    migrate(db)
    with sqlite3.connect(db) as conn:
        rows = conn.execute("SELECT source, photo_file, photo_text FROM drafts ORDER BY id")
        assert rows.fetchall() == [("receipt", "9.jpg", "TOTALE 4,48"), ("telegram", None, None)]
        inbound = {row[1] for row in conn.execute("PRAGMA table_info(inbound_messages)")}
    assert "ocr_text" not in inbound and "file_path" in inbound
    downgrade_to(db, "0023")
    with sqlite3.connect(db) as conn:
        texts = conn.execute("SELECT ocr_text FROM inbound_messages").fetchall()
    assert texts == [("TOTALE 4,48",)]


def test_0030_keeps_the_indexed_course_files_as_source_knowledge(tmp_path: Path) -> None:
    db = tmp_path / "lodestar.db"
    upgrade_to(db, "0029")
    with sqlite3.connect(db) as conn:  # a course file already indexed, with one chunk
        conn.execute(
            "INSERT INTO knowledge_files (path, sha256, model, pages, unread_pages, chunks,"
            " indexed_at) VALUES ('corso.pdf', 'abc', 'bge-m3', 3, 0, 1, '2026-12-01 10:00:00')"
        )
        conn.execute(
            "INSERT INTO knowledge_chunks (path, ordinal, text, embedding)"
            " VALUES ('corso.pdf', 0, 'Il fondo emergenza', x'00')"
        )
    migrate(db)
    with sqlite3.connect(db) as conn:
        conn.execute("PRAGMA foreign_keys=ON")
        assert conn.execute("SELECT source, path FROM knowledge_files").fetchall() == [
            ("knowledge", "corso.pdf")
        ]
        assert conn.execute("SELECT source, text FROM knowledge_chunks").fetchall() == [
            ("knowledge", "Il fondo emergenza")
        ]
        # the same path in the manual is another file; deleting one leaves the other's chunks
        conn.execute(
            "INSERT INTO knowledge_files (source, path, sha256, model, unread_pages, chunks,"
            " indexed_at) VALUES ('manual', 'corso.pdf', 'def', 'bge-m3', 0, 0,"
            " '2026-12-01 10:00:00')"
        )
        conn.execute("DELETE FROM knowledge_files WHERE source = 'manual'")
        assert conn.execute("SELECT COUNT(*) FROM knowledge_chunks").fetchone() == (1,)
        conn.execute("DELETE FROM knowledge_files WHERE source = 'knowledge'")
        assert conn.execute("SELECT COUNT(*) FROM knowledge_chunks").fetchone() == (0,)
    downgrade_to(db, "0029")
    with sqlite3.connect(db) as conn:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(knowledge_files)")}
    assert "source" not in columns


def test_0033_duplicate_drafts_of_one_message_keep_everything_but_the_extra_links(
    tmp_path: Path,
) -> None:
    db = tmp_path / "lodestar.db"
    upgrade_to(db, "0032")
    with sqlite3.connect(db) as conn:  # an earlier stop made two drafts of one message
        conn.execute(
            "INSERT INTO inbound_messages (telegram_update_id, kind, chat_id, text, sent_at,"
            " received_at, raw) VALUES (9, 'text', 42, 'pizza 12', '2026-12-05 21:00:00',"
            " '2026-12-05 21:00:01', '{}')"
        )
        for _ in range(2):
            conn.execute(
                "INSERT INTO drafts (status, version, source, inbound_message_id, created_at)"
                " VALUES ('pending', 1, 'telegram', 1, '2026-12-05 21:01:00')"
            )
    migrate(db)
    with sqlite3.connect(db) as conn:
        rows = conn.execute("SELECT id, inbound_message_id FROM drafts ORDER BY id").fetchall()
        assert rows == [(1, 1), (2, None)]
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO drafts (status, version, source, inbound_message_id, created_at)"
                " VALUES ('pending', 1, 'telegram', 1, '2026-12-05 21:02:00')"
            )
    downgrade_to(db, "0032")
