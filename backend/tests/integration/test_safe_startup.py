"""Safe startup (#259): a copy of the database before a schema update, foreign keys off while
tables are rebuilt, and an invalid config opening the app in error mode instead of not starting."""

import shutil
import sqlite3
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection

from lodestar.adapters.db import engine as db_engine
from lodestar.adapters.db.engine import (
    MigrationFailed,
    downgrade_to,
    head_revision,
    migrate,
)
from lodestar.adapters.embeddings import HashingEmbedder
from lodestar.config.settings import Settings
from lodestar.main import create_app

EXAMPLE = Path(__file__).parents[3] / "config.example"


def older_database(tmp_path: Path) -> Path:
    db = tmp_path / "data" / "lodestar.db"
    migrate(db)
    downgrade_to(db, "0034")
    with sqlite3.connect(db) as conn:
        conn.execute("INSERT INTO app_state (key, value) VALUES ('marker', 'old')")
    return db


def copies(folder: Path) -> list[Path]:
    return sorted(folder.glob("lodestar-pre-migration-*.db")) if folder.is_dir() else []


def test_an_update_first_copies_the_database_as_it_was(tmp_path: Path) -> None:
    db = older_database(tmp_path)
    backups = tmp_path / "backups"

    made = migrate(db, backups)

    assert made is not None and copies(backups) == [made]
    assert made.name.startswith("lodestar-pre-migration-0034-")
    with sqlite3.connect(made) as conn:
        revision = conn.execute("SELECT version_num FROM alembic_version").fetchone()[0]
        marker = conn.execute("SELECT value FROM app_state WHERE key = 'marker'").fetchone()[0]
    assert (revision, marker) == ("0034", "old")
    assert not list(backups.glob("*.partial"))


def test_no_copy_when_there_is_nothing_to_update(tmp_path: Path) -> None:
    backups = tmp_path / "backups"
    db = tmp_path / "data" / "lodestar.db"
    assert migrate(db, backups) is None  # a new database
    assert migrate(db, backups) is None  # already at the latest
    assert copies(backups) == []


def test_tables_are_rebuilt_with_foreign_keys_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = older_database(tmp_path)
    seen: list[int] = []
    real = db_engine.after_migration

    def record(connection: Connection) -> None:
        seen.append(connection.exec_driver_sql("PRAGMA foreign_keys").scalar_one())
        real(connection)

    monkeypatch.setattr(db_engine, "after_migration", record)
    migrate(db, tmp_path / "backups")
    assert seen == [0]


def test_a_failed_update_keeps_the_copy_and_says_where_it_is(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = older_database(tmp_path)
    backups = tmp_path / "backups"

    def broken(connection: Connection) -> None:
        raise RuntimeError("the update left rows pointing to nothing in drafts")

    monkeypatch.setattr(db_engine, "after_migration", broken)
    with pytest.raises(MigrationFailed) as failed:
        migrate(db, backups)

    (copy,) = copies(backups)
    assert str(copy) in str(failed.value) and "drafts" in str(failed.value)


# Error mode


def config_copy(tmp_path: Path) -> Path:
    folder = tmp_path / "config"
    shutil.copytree(EXAMPLE, folder)
    return folder


def started(folder: Path, settings: Settings) -> Any:
    return create_app(None, settings, HashingEmbedder(), {}, config_dir=folder)


def test_an_invalid_config_opens_the_app_with_the_error(tmp_path: Path, settings: Settings) -> None:
    folder = config_copy(tmp_path)
    rules = folder / "rules.yaml"
    rules.write_bytes(rules.read_bytes().replace(b"limit: 550", b"limit: -5", 1))

    app = started(folder, settings)
    with TestClient(app) as client:
        health = client.get("/api/health").json()
        other = client.get("/api/transactions")

    assert health["status"] == "error"
    (problem,) = health["problems"]
    assert problem["file"] == "rules.yaml"
    assert problem["field"].startswith("rules[0]")
    assert problem["message"]
    assert other.status_code == 503 and other.json()["key"] == "error.startupFailed"
    assert not hasattr(app.state, "engine")  # no database, no jobs, no Telegram


def test_a_half_written_config_file_is_named(tmp_path: Path, settings: Settings) -> None:
    folder = config_copy(tmp_path)
    (folder / "settings.yaml").write_text("models: [unclosed\n", encoding="utf-8")
    with TestClient(started(folder, settings)) as client:
        (problem,) = client.get("/api/health").json()["problems"]
    assert problem["file"] == "settings.yaml" and problem["field"] is None
    assert "invalid YAML" in problem["message"]


def test_fixing_the_file_and_restarting_brings_the_app_back(
    tmp_path: Path, settings: Settings
) -> None:
    folder = config_copy(tmp_path)
    good = (folder / "rules.yaml").read_bytes()
    (folder / "rules.yaml").write_bytes(good.replace(b"limit: 550", b"limit: -5", 1))
    with TestClient(started(folder, settings)) as client:
        assert client.get("/api/health").json()["status"] == "error"
    (folder / "rules.yaml").write_bytes(good)
    with TestClient(started(folder, settings)) as client:
        assert client.get("/api/health").json()["status"] == "ok"
        assert client.get("/api/transactions").status_code == 200


def test_a_failed_update_opens_the_app_with_where_the_copy_is(
    tmp_path: Path, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    older_database(tmp_path)  # settings.data_dir is tmp_path / "data"

    def broken(connection: Connection) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr(db_engine, "after_migration", broken)
    with TestClient(started(config_copy(tmp_path), settings)) as client:
        health = client.get("/api/health").json()
    assert health["status"] == "error"
    (problem,) = health["problems"]
    assert problem["file"] == "lodestar.db"
    assert "lodestar-pre-migration-0034-" in problem["message"]
    assert head_revision() != "0034"
