"""Receipt photos kept under `data/receipts/` (#141): one JPEG per Telegram message, named by
its update id, shrunk to what the OCR model reads (ADR 0027, the user's choice of 06/12/2026).
Backups copy the folder next to the database copies."""

import shutil
from pathlib import Path

from lodestar.adapters.images import as_jpeg

FOLDER = "receipts"


class ReceiptStore:
    def __init__(self, folder: Path) -> None:
        self.folder = folder

    def save(self, stem: str, data: bytes) -> str | None:
        """Keep the photo as `<stem>.jpg`; None when the bytes are no image."""
        jpeg = as_jpeg(data)
        if jpeg is None:
            return None
        self.folder.mkdir(parents=True, exist_ok=True)
        name = f"{stem}.jpg"
        partial = self.folder / f"{name}.partial"
        partial.write_bytes(jpeg)
        partial.replace(self.folder / name)
        return name

    def path(self, name: str) -> Path:
        return self.folder / Path(name).name  # never outside the folder

    def remove(self, name: str) -> None:
        self.path(name).unlink(missing_ok=True)

    def load(self, name: str) -> bytes | None:
        path = self.path(name)
        return path.read_bytes() if path.is_file() else None


def copy_missing(source: Path, target: Path) -> int:
    """Copy the photos `target` doesn't have yet (backup and restore); returns how many."""
    if not source.is_dir():
        return 0
    target.mkdir(parents=True, exist_ok=True)
    copied = 0
    for photo in sorted(source.glob("*.jpg")):
        if not (target / photo.name).exists():
            shutil.copy2(photo, target / photo.name)
            copied += 1
    return copied
