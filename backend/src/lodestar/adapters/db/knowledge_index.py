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
from lodestar.adapters.llm import model_unreachable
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
    # The last read failed (#260): its message, the failures in a row, the next try (UTC)
    failure: str | None = None
    attempts: int = 0
    retry_at: dt.datetime | None = None


@dataclass
class SyncReport:
    indexed: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    waiting: list[str] = field(default_factory=list)  # failed before, retried later (#260)
    # The folder is missing, or has no file while the index has some (an unmounted volume,
    # #260): nothing was removed. To empty the index on purpose there's `clear()`.
    folder_missing: bool = False


FAILED = "failed"  # the error key of a read that raised: an OCR timeout, a render error (#260)
FIRST_WAIT = dt.timedelta(hours=1)
LONGEST_WAIT = dt.timedelta(hours=24)


def retry_wait(attempts: int) -> dt.timedelta:
    """1 h after the first failure, doubling each time, a day at most (#260)."""
    doubled: dt.timedelta = FIRST_WAIT * (2 ** min(attempts - 1, 10))
    return min(doubled, LONGEST_WAIT)


def _utc(value: dt.datetime | None) -> dt.datetime:
    return (value or dt.datetime.now(dt.UTC)).astimezone(dt.UTC)


def _stamp(value: dt.datetime) -> str:
    return value.astimezone(dt.UTC).replace(tzinfo=None).strftime(_TIME)


def _parse(value: str | None) -> dt.datetime | None:
    return None if value is None else dt.datetime.strptime(value, _TIME).replace(tzinfo=dt.UTC)


@dataclass(frozen=True)
class _Stored:
    sha: str
    model: str
    error: str | None
    unread: int
    attempts: int
    retry_at: dt.datetime | None


class _Pages:
    """The OCR page cache of one file's content, committed page by page (#260)."""

    def __init__(self, conn: sqlite3.Connection, sha: str) -> None:
        self._conn, self._sha = conn, sha

    def get(self, page: int) -> str | None:
        row = self._conn.execute(
            "SELECT text FROM knowledge_ocr_pages WHERE sha256 = ? AND page = ?", (self._sha, page)
        ).fetchone()
        return None if row is None else str(row[0])

    def put(self, page: int, text: str) -> None:
        self._conn.execute(
            "INSERT OR REPLACE INTO knowledge_ocr_pages (sha256, page, text) VALUES (?, ?, ?)",
            (self._sha, page, text),
        )
        self._conn.commit()  # reading writes nothing else: only this page is committed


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

    def _stored(self, conn: sqlite3.Connection) -> dict[str, _Stored]:
        rows = conn.execute(
            "SELECT path, sha256, model, error, unread_pages, attempts, retry_at"
            " FROM knowledge_files WHERE source = ?",
            (self.source,),
        )
        return {
            path: _Stored(sha, model, error, unread, attempts, _parse(retry_at))
            for path, sha, model, error, unread, attempts, retry_at in rows
        }

    def sync(
        self, folder: Path, ocr: Ocr | None = None, now: dt.datetime | None = None
    ) -> SyncReport:
        """The index brought in step with `folder`. One file failing is recorded and retried
        later; the others go on (#260). The model being unreachable stops the run, uncounted."""
        report = SyncReport()
        when = _utc(now)
        on_disk = knowledge_files(folder)
        with self._connect() as conn:
            stored = self._stored(conn)
            if stored and not on_disk:  # missing or emptied: most likely not mounted (#260)
                report.folder_missing = True
                return report
            for path in sorted(set(stored) - set(on_disk)):
                conn.execute(
                    "DELETE FROM knowledge_files WHERE source = ? AND path = ?", (self.source, path)
                )
                report.removed.append(path)
            conn.commit()
            for path, file in on_disk.items():
                before = stored.get(path)
                try:
                    sha = _sha256(file)
                    same = before is not None and (before.sha, before.model) == (sha, self._tag)
                    if before is not None and same:
                        if before.retry_at is not None and when < before.retry_at:
                            report.waiting.append(path)
                            continue
                        retry = before.error is not None or (before.unread > 0 and ocr is not None)
                        if not retry:
                            continue
                    self._index(conn, path, file, sha, ocr, when, report)
                except Exception as exc:
                    if model_unreachable(exc):
                        raise  # nothing the file did: the whole run waits for the model
                    conn.rollback()
                    attempts = (before.attempts if before is not None and same else 0) + 1
                    self._failed(conn, path, sha, same, attempts, exc, when)
                    report.failed.append(path)
                conn.commit()  # a later failure keeps the files already indexed
            conn.execute(  # pages of contents no file has any more
                "DELETE FROM knowledge_ocr_pages"
                " WHERE sha256 NOT IN (SELECT sha256 FROM knowledge_files)"
            )
        return report

    def _failed(
        self,
        conn: sqlite3.Connection,
        path: str,
        sha: str,
        same: bool,
        attempts: int,
        exc: Exception,
        when: dt.datetime,
    ) -> None:
        """Records why `path` failed and when to try again. A file read before keeps its
        passages; a new or changed one is recorded with none."""
        message = f"{type(exc).__name__}: {exc}"[:500]
        retry_at = _stamp(when + retry_wait(attempts))
        if same:
            conn.execute(
                "UPDATE knowledge_files SET error = ?, failure = ?, attempts = ?, retry_at = ?"
                " WHERE source = ? AND path = ?",
                (FAILED, message, attempts, retry_at, self.source, path),
            )
            return
        conn.execute(
            "DELETE FROM knowledge_files WHERE source = ? AND path = ?", (self.source, path)
        )
        conn.execute(
            "INSERT INTO knowledge_files (source, path, sha256, model, pages, unread_pages, chunks,"
            " error, indexed_at, failure, attempts, retry_at)"
            " VALUES (?, ?, ?, ?, NULL, 0, 0, ?, ?, ?, ?, ?)",
            (self.source, path, sha, self._tag, FAILED, _stamp(when), message, attempts, retry_at),
        )

    def clear(self) -> None:
        """Empties this index on purpose; `sync` never does for a missing or empty folder."""
        with self._connect() as conn:
            conn.execute("DELETE FROM knowledge_files WHERE source = ?", (self.source,))

    def _index(
        self,
        conn: sqlite3.Connection,
        path: str,
        file: Path,
        sha: str,
        ocr: Ocr | None,
        when: dt.datetime,
        report: SyncReport,
    ) -> None:
        problem: str | None = None
        try:
            reading = read_chunks(file, ocr, _Pages(conn, sha))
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
                _stamp(when),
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
                    "SELECT path, sha256, model, pages, unread_pages, chunks, error, indexed_at,"
                    " failure, attempts, retry_at FROM knowledge_files WHERE source = ?",
                    (self.source,),
                )
            }
        out = []
        for path, file in on_disk.items():
            row = rows.get(path)
            if row is None:
                out.append(KnowledgeFile(path, None, 0, 0, None, None, pending=True))
                continue
            _, sha, model, pages, unread, chunks, error, indexed_at, failure, attempts, retry = row
            when = _parse(indexed_at)
            changed = sha != _sha256(file) or model != self._tag
            out.append(
                KnowledgeFile(path, pages, unread, chunks, error, when, pending=changed,
                              failure=failure, attempts=attempts, retry_at=_parse(retry))
            )  # fmt: skip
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
