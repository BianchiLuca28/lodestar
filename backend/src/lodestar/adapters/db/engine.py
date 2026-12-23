"""SQLite engine (WAL, foreign keys) and Alembic migrations, configured in code."""

import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Connection, Engine, create_engine, event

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


class MigrationFailed(Exception):
    """A schema update failed (#259); the message says where the copy from before it is."""


PRE_MIGRATION = "lodestar-pre-migration-{revision}-{stamp}.db"


def head_revision() -> str:
    head = ScriptDirectory.from_config(_alembic_config(Path("unused.db"))).get_current_head()
    assert head is not None
    return head


def copy_before_migration(db: Path, folder: Path) -> Path | None:
    """A copy of an existing database that is behind the latest revision, before it is updated
    (#259); None when there is nothing to update (a new database, or already at the latest)."""
    if not db.is_file():
        return None
    revision = current_revision(db)
    if revision is None or revision == head_revision():
        return None
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    target = folder / PRE_MIGRATION.format(revision=revision, stamp=stamp)
    partial = target.with_name(target.name + ".partial")
    source, copy = sqlite3.connect(db), sqlite3.connect(partial)
    try:
        source.backup(copy)
    finally:
        copy.close()
        source.close()
    partial.replace(target)
    return target


def prepare_migration(connection: Connection) -> None:
    """Foreign keys off while tables are rebuilt (#259): a batch rebuild drops and recreates a
    table, which with foreign keys on would delete or refuse the rows that point to it. SQLite
    only changes this outside a transaction, so it runs before the migration's own."""
    connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
    connection.commit()  # end SQLAlchemy's implicit transaction: the migration opens its own


def after_migration(connection: Connection) -> None:
    """Every reference still points to a row, as foreign keys on would have kept it."""
    broken = connection.exec_driver_sql("PRAGMA foreign_key_check").fetchall()
    if broken:
        tables = sorted({str(row[0]) for row in broken})
        raise RuntimeError(f"the update left rows pointing to nothing in {', '.join(tables)}")


def migrate(db: Path, backups: Path | None = None) -> Path | None:
    """Bring the database at `db` to the latest revision, creating the file if needed. An
    existing database that is behind is first copied into `backups` (default: `backups/` next to
    it, #259); returns the copy, if one was made. A failure raises MigrationFailed naming it."""
    db.parent.mkdir(parents=True, exist_ok=True)
    copy = copy_before_migration(db, backups or db.parent / "backups")
    try:
        command.upgrade(_alembic_config(db), "head")
    except Exception as exc:
        where = f"the database from before it is saved as {copy}" if copy else "no copy was needed"
        raise MigrationFailed(f"the database update failed ({exc}); {where}") from exc
    return copy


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
