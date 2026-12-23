"""Config files are always consistent (#258): every file or none, a dated backup per save,
fsync before rename, one writer at a time, and an all-or-nothing first start."""

import os
import shutil
import threading
from pathlib import Path
from typing import Any

import pytest

from lodestar.adapters import config_store
from lodestar.adapters.config_store import (
    BACKUPS,
    KEEP,
    MARKER,
    recover_config,
    write_config,
)
from lodestar.config import first_start
from lodestar.config.first_start import ensure_config
from lodestar.config.loader import load_config

EXAMPLE = Path(__file__).parents[3] / "config.example"
SEVEN = ("plan.md", "accounts.yaml", "buckets.yaml", "rules.yaml", "instrument_policy.yaml",
         "categories.yaml", "settings.yaml")  # fmt: skip


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    copy = tmp_path / "config"
    shutil.copytree(EXAMPLE, copy)
    return copy


def text(path: Path) -> str:
    return path.read_bytes().decode("utf-8")  # line endings as they are


def contents(folder: Path) -> dict[str, bytes]:
    return {name: (folder / name).read_bytes() for name in SEVEN}


def changed(folder: Path) -> dict[str, str]:
    """Every file with a comment added: all seven change."""
    marks = {"plan.md": "\n<!-- changed -->\n"}
    return {name: text(folder / name) + marks.get(name, "\n# changed\n")
            for name in SEVEN}  # fmt: skip


class Killed(BaseException):
    """The app stopping mid-write: nothing runs after it (not even the rollback)."""


def test_every_file_is_written_and_one_backup_holds_the_old_ones(folder: Path) -> None:
    before = contents(folder)
    texts = changed(folder)

    written = write_config(folder, texts)

    assert written == list(SEVEN)
    assert all(text(folder / n) == texts[n] for n in SEVEN)
    backups = sorted((folder / BACKUPS).iterdir())
    assert len(backups) == 1
    assert {p.name: p.read_bytes() for p in backups[0].iterdir()} == before
    assert not (folder / MARKER).exists()
    assert not list(folder.glob("*.bak")) and not list(folder.glob("*.tmp"))


def test_unchanged_files_are_not_written_or_backed_up(folder: Path) -> None:
    texts = {n: text(folder / n) for n in SEVEN}
    texts["rules.yaml"] += "\n# changed\n"
    assert write_config(folder, texts) == ["rules.yaml"]
    (backup,) = (folder / BACKUPS).iterdir()
    assert [p.name for p in backup.iterdir()] == ["rules.yaml"]


def test_an_error_after_the_third_file_puts_every_file_back(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = contents(folder)
    real = os.replace
    done: list[str] = []

    def failing(src: Any, dst: Any) -> None:
        if len(done) == 3:
            done.append("failed")  # once: the rollback's own renames go through
            raise OSError("disk full")
        real(src, dst)
        done.append(str(dst))

    monkeypatch.setattr(config_store.os, "replace", failing)
    with pytest.raises(OSError):
        write_config(folder, changed(folder))
    monkeypatch.setattr(config_store.os, "replace", real)

    assert contents(folder) == before
    assert not (folder / MARKER).exists()
    load_config(folder)


def test_a_stop_after_the_third_file_is_undone_at_the_next_start(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = contents(folder)
    real = os.replace
    done: list[str] = []

    def killed(src: Any, dst: Any) -> None:
        if len(done) == 3:
            raise Killed
        real(src, dst)
        done.append(str(dst))

    monkeypatch.setattr(config_store.os, "replace", killed)
    with pytest.raises(Killed):
        write_config(folder, changed(folder))
    monkeypatch.setattr(config_store.os, "replace", real)
    assert (folder / MARKER).exists() and contents(folder) != before

    assert recover_config(folder) is True

    assert contents(folder) == before
    assert not (folder / MARKER).exists()
    load_config(folder)
    assert recover_config(folder) is False  # nothing left to undo


def test_a_file_the_apply_created_is_removed_when_it_is_undone(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = (folder / "rules.yaml").read_bytes()
    real = os.replace
    done: list[str] = []

    def killed(src: Any, dst: Any) -> None:
        if len(done) == 1:
            raise Killed
        real(src, dst)
        done.append(str(dst))

    monkeypatch.setattr(config_store.os, "replace", killed)
    texts = {"notes.md": "nuovo\n", "rules.yaml": before.decode() + "\n# x\n"}
    with pytest.raises(Killed):
        write_config(folder, texts)
    monkeypatch.setattr(config_store.os, "replace", real)
    assert (folder / "notes.md").exists()

    assert recover_config(folder) is True
    assert not (folder / "notes.md").exists()
    assert (folder / "rules.yaml").read_bytes() == before


def test_the_backups_keep_the_last_twenty(folder: Path) -> None:
    for i in range(KEEP + 2):
        new = text(folder / "rules.yaml") + f"\n# save {i}\n"
        write_config(folder, {"rules.yaml": new})
    backups = sorted(p.name for p in (folder / BACKUPS).iterdir())
    assert len(backups) == KEEP
    newest = text(folder / BACKUPS / backups[-1] / "rules.yaml")
    assert newest.endswith(f"# save {KEEP}\n")  # what save KEEP+1 replaced


def test_each_file_is_flushed_to_disk_before_its_rename(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    events: list[str] = []
    real_fsync, real_replace = os.fsync, os.replace
    monkeypatch.setattr(config_store.os, "fsync", lambda fd: (events.append("fsync"),
                                                             real_fsync(fd))[1])  # fmt: skip
    monkeypatch.setattr(config_store.os, "replace",
                        lambda s, d: (events.append(f"replace {Path(d).name}"),
                                      real_replace(s, d))[1])  # fmt: skip
    new = text(folder / "rules.yaml") + "\n# x\n"
    write_config(folder, {"rules.yaml": new})
    i = events.index("replace rules.yaml")
    assert "fsync" in events[:i]


def test_two_writers_at_once_take_turns(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    inside = threading.Event()
    release = threading.Event()
    real = config_store._write_one
    order: list[str] = []

    def slow(path: Path, text: str) -> None:
        order.append(f"start {text.strip()[-1]}")
        if text.strip().endswith("1"):
            inside.set()
            release.wait(5)
        real(path, text)
        order.append(f"end {text.strip()[-1]}")

    monkeypatch.setattr(config_store, "_write_one", slow)
    base = text(folder / "rules.yaml")
    first = threading.Thread(target=write_config, args=(folder, {"rules.yaml": base + "# 1"}))
    first.start()
    assert inside.wait(5)
    second = threading.Thread(target=write_config, args=(folder, {"rules.yaml": base + "# 2"}))
    second.start()
    second.join(0.2)
    release.set()
    first.join(5)
    second.join(5)
    assert order == ["start 1", "end 1", "start 2", "end 2"]
    assert text(folder / "rules.yaml").endswith("# 2")


# The first start


def test_a_first_start_copies_the_whole_example(tmp_path: Path) -> None:
    target = tmp_path / "config"
    assert ensure_config(target, EXAMPLE) is True
    assert sorted(p.name for p in target.iterdir() if p.name != first_start.MARKER) == sorted(
        p.name for p in EXAMPLE.iterdir()
    )
    load_config(target)


def test_a_first_start_stopped_halfway_is_redone_at_the_next_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "config"
    target.mkdir()  # a mounted, empty folder (Docker)
    real = first_start.os.replace
    moved: list[str] = []

    def killed(src: Any, dst: Any) -> None:
        if len(moved) == 2:
            raise Killed
        real(src, dst)
        moved.append(Path(dst).name)

    monkeypatch.setattr(first_start.os, "replace", killed)
    with pytest.raises(Killed):
        ensure_config(target, EXAMPLE)
    monkeypatch.setattr(first_start.os, "replace", real)
    assert not (target / "settings.yaml").exists()  # moved last: the copy doesn't count yet

    assert ensure_config(target, EXAMPLE) is True
    load_config(target)
    assert not (target / first_start.PARTIAL).exists()


def test_a_first_start_never_overwrites_a_file_already_there(tmp_path: Path) -> None:
    target = tmp_path / "config"
    target.mkdir()
    (target / "accounts.yaml").write_text("# mine\n", encoding="utf-8")
    ensure_config(target, EXAMPLE)
    assert (target / "accounts.yaml").read_text(encoding="utf-8") == "# mine\n"
