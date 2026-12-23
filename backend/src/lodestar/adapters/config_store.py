"""Writing config/ (#258): every file of a save or none, a dated backup per save, each file
flushed to disk before it replaces the old one, and one writer at a time.

A save (`write_config`):
1. copies the files it will replace into `config/.backups/<timestamp>/`;
2. writes `config/.applying`, naming that backup and every file it will write;
3. writes each file to a temporary copy, flushes it to disk, and renames it over the old one;
4. removes the marker, then prunes the backups to the last `KEEP`.

An error in step 3 puts the old files back at once. If the app is stopped in step 3, the marker is
still there at the next start, and `recover_config` (run before the config is loaded) puts the old
files back from the backup it names and removes the files that save created.
"""

import json
import logging
import os
import shutil
import threading
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path

log = logging.getLogger(__name__)

BACKUPS = ".backups"
MARKER = ".applying"
KEEP = 20

# Every config write takes it: "Applica", the Regole form. Re-entrant, so a route can hold it from
# reading the current config to switching the app to the new one, with the write inside.
CONFIG_LOCK = threading.RLock()


def _fsync_folder(folder: Path) -> None:
    """Make a rename in `folder` durable; Windows can't open a folder for that, and needn't."""
    if os.name == "nt":
        return
    fd = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _write_durably(path: Path, data: bytes) -> None:
    with path.open("wb") as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())


def _write_one(path: Path, text: str) -> None:
    """One file: a temporary copy in the same folder, flushed to disk, then renamed over it."""
    temporary = path.with_name(path.name + ".tmp")
    _write_durably(temporary, text.encode("utf-8"))
    os.replace(temporary, path)


def _read(path: Path) -> str | None:
    # bytes, then decoded: line endings stay as they are (a CRLF file is not "changed")
    return path.read_bytes().decode("utf-8") if path.is_file() else None


def _stamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%d-%H%M%S-%f")


def _prune(backups: Path) -> None:
    folders = sorted(p for p in backups.iterdir() if p.is_dir())
    for old in folders[:-KEEP]:
        shutil.rmtree(old, ignore_errors=True)


def _restore(config_dir: Path, backup: Path, files: list[str]) -> None:
    """Put back what a save replaced; remove what it created."""
    for name in files:
        kept = backup / name
        if kept.is_file():
            _write_one(config_dir / name, kept.read_bytes().decode("utf-8"))
        else:  # the save created it
            (config_dir / name).unlink(missing_ok=True)
        (config_dir / f"{name}.tmp").unlink(missing_ok=True)
    _fsync_folder(config_dir)


def write_config(config_dir: Path, texts: Mapping[str, str]) -> list[str]:
    """Write the files whose text changes, all or none; the names written, in `texts` order."""
    with CONFIG_LOCK:
        files = [name for name, text in texts.items() if _read(config_dir / name) != text]
        if not files:
            return []
        backups = config_dir / BACKUPS
        backup = backups / _stamp()
        backup.mkdir(parents=True)
        for name in files:
            old = config_dir / name
            if old.is_file():
                _write_durably(backup / name, old.read_bytes())
        _fsync_folder(backup)
        marker = config_dir / MARKER
        _write_durably(marker, json.dumps({"backup": backup.name, "files": files}).encode())
        _fsync_folder(config_dir)
        try:
            for name in files:
                _write_one(config_dir / name, texts[name])
            _fsync_folder(config_dir)
        except Exception:
            log.exception("writing config/ failed: putting the previous files back")
            _restore(config_dir, backup, files)
            marker.unlink(missing_ok=True)
            raise
        marker.unlink()
        _prune(backups)
        return files


def recover_config(config_dir: Path) -> bool:
    """Undo a save the app was stopped in the middle of; whether there was one."""
    marker = config_dir / MARKER
    if not marker.is_file():
        return False
    with CONFIG_LOCK:
        record = json.loads(marker.read_text(encoding="utf-8"))
        backup = config_dir / BACKUPS / str(record["backup"])
        files = [str(name) for name in record["files"]]
        _restore(config_dir, backup, files)
        marker.unlink()
    log.warning("the last change to config/ was interrupted: restored %s from %s",
                ", ".join(files), backup)  # fmt: skip
    return True
