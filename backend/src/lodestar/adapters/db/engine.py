"""SQLite engine (WAL, foreign keys) and Alembic migrations, configured in code."""

import sqlite3
from pathlib import Path
from typing import Any

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from sqlalchemy import Engine, create_engine, event

MIGRATIONS_DIR = Path(__file__).parent / "migrations"
DB_FILE = "lodestar.db"


# Tables other code creates in the database: LangGraph's checkpointer keeps the chat threads
# there (#188), so they are backed up and restored with everything else. Migrations never touch
# them.
FOREIGN_TABLES = frozenset({"checkpoints", "writes"})


def include_object(
    obj: Any, name: str | None, type_: str, reflected: bool, compare_to: Any
) -> bool:
    """For Alembic: leave the tables other code owns alone."""
    return not (type_ == "table" and name in FOREIGN_TABLES)


def db_path(data_dir: Path) -> Path:
    return data_dir / DB_FILE


# How long a connection waits for another writer before "database is locked" (#251). Writes are
# short, so a wait this long only happens when something is wrong, and failing then is fine.
BUSY_TIMEOUT_S = 30


def connect(db: Path, check_same_thread: bool = True) -> sqlite3.Connection:
    """A raw connection to the app's database that waits for a busy database like the engine."""
    return sqlite3.connect(db, timeout=BUSY_TIMEOUT_S, check_same_thread=check_same_thread)


def make_engine(db: Path) -> Engine:
    engine = create_engine(f"sqlite:///{db.as_posix()}", connect_args={"timeout": BUSY_TIMEOUT_S})

    @event.listens_for(engine, "connect")
    def _pragmas(dbapi_conn: Any, _record: Any) -> None:
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    return engine


def _alembic_config(db: Path) -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db.as_posix()}")
    return cfg


def migrate(db: Path) -> None:
    """Bring the database at `db` to the latest revision, creating the file if needed."""
    db.parent.mkdir(parents=True, exist_ok=True)
    command.upgrade(_alembic_config(db), "head")


def downgrade_all(db: Path) -> None:
    command.downgrade(_alembic_config(db), "base")


def upgrade_to(db: Path, revision: str) -> None:
    """Bring the database up to `revision` only (tests that stop before a later migration)."""
    db.parent.mkdir(parents=True, exist_ok=True)
    command.upgrade(_alembic_config(db), revision)


def downgrade_to(db: Path, revision: str) -> None:
    """Step the database back to `revision` (tests that rebuild an older database)."""
    command.downgrade(_alembic_config(db), revision)


def current_revision(db: Path) -> str | None:
    engine = make_engine(db)
    try:
        with engine.connect() as conn:
            return MigrationContext.configure(conn).get_current_revision()
    finally:
        engine.dispose()
