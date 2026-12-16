"""Knowledge index: the files of knowledge/ chunked and embedded with sqlite-vec (design §6.4).

`sync` reads a file again only when it is new, its content changed, the embedding model changed,
it gave no text last time, or it has scanned pages left unread and an OCR model is now there.
Each file is written in one transaction once all its chunks are embedded: a model that goes down
halfway leaves the file as it was, and the next run takes it up again. A file that gives no
text is recorded with its error and never stops the others.

One index per source (#194): "knowledge", the user's folder, and "manual", Lodestar's own
manual (docs/manual). They share the tables, keyed by source, and never mix: a sync or a search
sees only its own source's files.
"""

import datetime as dt
import hashlib
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

import sqlite_vec  # type: ignore[import-untyped]

from lodestar.adapters.db.engine import connect
from lodestar.adapters.embeddings import Embedder
from lodestar.adapters.knowledge_files import SUFFIXES, Ocr, UnreadableFile, read_chunks
from lodestar.domain.knowledge import CHUNKING_VERSION, Chunk, Passage

BATCH = 32
SKIPPED = {"readme.md"}  # the folder's own README, at its top
_TIME = "%Y-%m-%d %H:%M:%S.%f"  # as SQLAlchemy writes a DateTime in SQLite
MAX_PASSAGE_CHARS = 2400  # a passage handed to the model, at most (about 600 tokens)


@dataclass(frozen=True)
class KnowledgeFile:
    path: str
    pages: int | None
    unread_pages: int
    chunks: int
    error: str | None
    indexed_at: dt.datetime | None  # None: not indexed yet
    pending: bool  # new or changed since it was last read


@dataclass
class SyncReport:
    indexed: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)


def knowledge_files(folder: Path) -> dict[str, Path]:
    """The PDF and Markdown files under `folder`, by path relative to it."""
    if not folder.is_dir():
        return {}
    found = {}
    for path in sorted(folder.rglob("*")):
        relative = path.relative_to(folder).as_posix()
        if (
            path.is_file()
            and path.suffix.lower() in SUFFIXES
            and relative.lower() not in SKIPPED
            and not any(part.startswith(".") for part in path.relative_to(folder).parts)
        ):
            found[relative] = path
    return found


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def embedded_text(chunk: Chunk) -> str:
    """What is embedded: the section's title, then the passage."""
    return f"{chunk.section}\n\n{chunk.text}" if chunk.section else chunk.text


class KnowledgeIndex:
    def __init__(self, db: Path, embedder: Embedder, model: str, source: str = "knowledge") -> None:
        self._db = db
        self.source = source
        self._embedder = embedder
        self._embed_model = model

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = connect(self._db)
        try:
            conn.enable_load_extension(True)
            sqlite_vec.load(conn)
            conn.enable_load_extension(False)
            conn.execute("PRAGMA foreign_keys=ON")
            yield conn
            conn.commit()
        finally:
            conn.close()

    @property
    def _tag(self) -> str:
        """What a file's chunks were made with: new rules or a new model mean reading it again."""
        return f"{self._embed_model} chunks-{CHUNKING_VERSION}"

    def _stored(self, conn: sqlite3.Connection) -> dict[str, tuple[str, str, str | None, int]]:
        rows = conn.execute(
            "SELECT path, sha256, model, error, unread_pages FROM knowledge_files WHERE source = ?",
            (self.source,),
        )
        return {path: (sha, model, error, unread) for path, sha, model, error, unread in rows}

    def sync(
        self, folder: Path, ocr: Ocr | None = None, now: dt.datetime | None = None
    ) -> SyncReport:
        report = SyncReport()
        on_disk = knowledge_files(folder)
        with self._connect() as conn:
            stored = self._stored(conn)
            for path in sorted(set(stored) - set(on_disk)):
                conn.execute(
                    "DELETE FROM knowledge_files WHERE source = ? AND path = ?", (self.source, path)
                )
                report.removed.append(path)
            conn.commit()
            for path, file in on_disk.items():
                sha = _sha256(file)
                before = stored.get(path)
                if before is not None:
                    old_sha, old_model, error, unread = before
                    retry = error is not None or (unread > 0 and ocr is not None)
                    if old_sha == sha and old_model == self._tag and not retry:
                        continue
                self._index(conn, path, file, sha, ocr, now, report)
                conn.commit()  # a later failure keeps the files already indexed
        return report

    def _index(
        self,
        conn: sqlite3.Connection,
        path: str,
        file: Path,
        sha: str,
        ocr: Ocr | None,
        now: dt.datetime | None,
        report: SyncReport,
    ) -> None:
        problem: str | None = None
        try:
            reading = read_chunks(file, ocr)
        except UnreadableFile as error:
            chunks: list[Chunk] = []
            vectors: list[list[float]] = []
            pages, unread, problem = None, 0, str(error)
            report.failed.append(path)
        else:
            chunks = reading.chunks
            vectors = []
            for start in range(0, len(chunks), BATCH):  # the model down: raises, nothing written
                batch = chunks[start : start + BATCH]
                vectors += self._embedder.embed([embedded_text(c) for c in batch])
            pages, unread = reading.pages, reading.unread_pages
            report.indexed.append(path)
        when = (now or dt.datetime.now(dt.UTC)).astimezone(dt.UTC).replace(tzinfo=None)
        conn.execute(  # its chunks cascade
            "DELETE FROM knowledge_files WHERE source = ? AND path = ?", (self.source, path)
        )
        conn.execute(
            "INSERT INTO knowledge_files (source, path, sha256, model, pages, unread_pages, chunks,"
            " error, indexed_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                self.source,
                path,
                sha,
                self._tag,
                pages,
                unread,
                len(chunks),
                problem,
                when.strftime(_TIME),
            ),
        )
        conn.executemany(
            "INSERT INTO knowledge_chunks (source, path, ordinal, section, page_from, page_to,"
            " text, embedding) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    self.source,
                    path,
                    c.ordinal,
                    c.section,
                    c.page_from,
                    c.page_to,
                    c.text,
                    sqlite_vec.serialize_float32(v),
                )
                for c, v in zip(chunks, vectors, strict=True)
            ],  # fmt: skip
        )

    def files(self, folder: Path) -> list[KnowledgeFile]:
        """The files of `folder` with what the index knows of each, by path."""
        on_disk = knowledge_files(folder)
        with self._connect() as conn:
            rows = {
                row[0]: row
                for row in conn.execute(
                    "SELECT path, sha256, model, pages, unread_pages, chunks, error, indexed_at"
                    " FROM knowledge_files WHERE source = ?",
                    (self.source,),
                )
            }
        out = []
        for path, file in on_disk.items():
            row = rows.get(path)
            if row is None:
                out.append(KnowledgeFile(path, None, 0, 0, None, None, pending=True))
                continue
            _, sha, model, pages, unread, chunks, error, indexed_at = row
            when = dt.datetime.strptime(indexed_at, _TIME).replace(tzinfo=dt.UTC)
            changed = sha != _sha256(file) or model != self._tag
            out.append(KnowledgeFile(path, pages, unread, chunks, error, when, pending=changed))
        return out

    def chunk_texts(self) -> list[str]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT text FROM knowledge_chunks WHERE source = ? ORDER BY id", (self.source,)
            )
            return [t for (t,) in rows]

    def search(self, query: str, k: int = 5) -> list[Passage]:
        """The k passages closest to `query` (cosine), embedded with this index's model."""
        [vector] = self._embedder.embed([query])
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT c.path, c.page_from, c.page_to, c.section, c.text FROM knowledge_chunks c"
                " JOIN knowledge_files f ON f.source = c.source AND f.path = c.path"
                " WHERE f.source = ? AND f.model = ?"
                " ORDER BY vec_distance_cosine(c.embedding, ?), c.path, c.ordinal LIMIT ?",
                (self.source, self._tag, sqlite_vec.serialize_float32(vector), k),
            ).fetchall()
        return [
            Passage(path, page_from, page_to, section, _capped(text))
            for path, page_from, page_to, section, text in rows
        ]


def _capped(text: str) -> str:
    if len(text) <= MAX_PASSAGE_CHARS:
        return text
    return text[: MAX_PASSAGE_CHARS - 1].rsplit(" ", 1)[0] + "…"
