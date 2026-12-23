"""Receipt photos kept under `data/receipts/` (#141): one JPEG per Telegram message, named by
its update id, shrunk to what the OCR model reads (ADR 0027, the user's choice of 06/12/2026).
A PDF (an invoice or a bill, #157) is kept as it is. Backups copy the folder next to the
database copies."""

import hashlib
import shutil
import time
from collections.abc import Collection
from pathlib import Path

from lodestar.adapters.documents import is_pdf, read_document
from lodestar.adapters.images import as_jpeg

FOLDER = "receipts"
KINDS = ("*.jpg", "*.pdf")
PARTIAL = ".partial"  # a copy being written; removed by the next backup when left over
UPLOAD = "upload-"
ORPHAN_AFTER_S = 24 * 3600


def upload_stem(data: bytes) -> str:
    """An uploaded file's name, from its content (#257): the same receipt gets the same name,
    which is how a second upload of it is recognised."""
    return UPLOAD + hashlib.sha256(data).hexdigest()[:16]


def names_for(stem: str) -> list[str]:
    """The files a stem can be kept as: a photo or a PDF."""
    return [f"{stem}.jpg", f"{stem}.pdf"]


class ReceiptStore:
    def __init__(self, folder: Path) -> None:
        self.folder = folder

    def save(self, stem: str, data: bytes) -> str | None:
        """Keep the photo as `<stem>.jpg`, a PDF as `<stem>.pdf`; None when the bytes are
        neither an image nor a PDF that opens."""
        if is_pdf(data):
            kept, name = (data if read_document(data) else None), f"{stem}.pdf"
        else:
            kept, name = as_jpeg(data), f"{stem}.jpg"
        if kept is None:
            return None
        self.folder.mkdir(parents=True, exist_ok=True)
        partial = self.folder / f"{name}.partial"
        partial.write_bytes(kept)
        partial.replace(self.folder / name)
        return name

    def path(self, name: str) -> Path:
        return self.folder / Path(name).name  # never outside the folder

    def remove(self, name: str) -> None:
        self.path(name).unlink(missing_ok=True)

    def load(self, name: str) -> bytes | None:
        path = self.path(name)
        return path.read_bytes() if path.is_file() else None

    def sweep_uploads(self, kept: Collection[str], now: float | None = None) -> list[str]:
        """Remove uploaded photos no draft points to, over a day old: a read the app stopped in
        the middle of (#257). Telegram photos are not touched. Returns the names removed."""
        if not self.folder.is_dir():
            return []
        cutoff = (time.time() if now is None else now) - ORPHAN_AFTER_S
        removed = []
        for path in self.folder.glob(f"{UPLOAD}*"):
            if path.name in kept or not path.is_file() or path.stat().st_mtime > cutoff:
                continue
            path.unlink(missing_ok=True)
            removed.append(path.name)
        return removed


def copy_missing(source: Path, target: Path) -> int:
    """Copy the photos `target` doesn't have yet (backup and restore); returns how many."""
    if not source.is_dir():
        return 0
    target.mkdir(parents=True, exist_ok=True)
    copied = 0
    for photo in sorted(p for kind in KINDS for p in source.glob(kind)):
        final = target / photo.name
        if not final.exists():
            partial = final.with_name(final.name + PARTIAL)
            shutil.copy2(photo, partial)
            partial.replace(final)  # a copy cut short never looks like a photo (#260)
            copied += 1
    return copied
