"""The plan agent's steps, one JSON line each, in data/logs/ (design §6.4 guideline 9, #170).

Local only: no cloud tracing. Each line has the time, the question's id and the step (the
question, a model call, a tool with its arguments, result size and latency, a check, a limit).
Tool results are never written. The chat's lines also carry their thread (#190): the Chat page
reads one answer's steps, and deleting a conversation removes its lines.
"""

import json
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

MAX_BYTES = 10 * 1024 * 1024  # a log past this is rotated (#261)
KEEP = 5  # files in all: the current one and four rotated ones, oldest dropped


class AgentLog:
    def __init__(self, path: Path, max_bytes: int = MAX_BYTES, keep: int = KEEP) -> None:
        self.path = path
        self._max_bytes = max_bytes
        self._keep = keep
        self._lock = threading.Lock()

    def _rotated(self, n: int) -> Path:
        """plan_agent.jsonl → plan_agent.1.jsonl (the newest rotated), .2, …"""
        return self.path.with_name(f"{self.path.stem}.{n}{self.path.suffix}")

    def _files(self) -> list[Path]:
        """Oldest first, so steps come out in the order they happened."""
        rotated = [self._rotated(n) for n in range(self._keep - 1, 0, -1)]
        return [p for p in [*rotated, self.path] if p.exists()]

    def _rotate(self) -> None:
        if not self.path.exists() or self.path.stat().st_size < self._max_bytes:
            return
        self._rotated(self._keep - 1).unlink(missing_ok=True)
        for n in range(self._keep - 2, 0, -1):
            if self._rotated(n).exists():
                self._rotated(n).replace(self._rotated(n + 1))
        self.path.replace(self._rotated(1))

    def for_question(self, question_id: str, **context: str) -> "QuestionLog":
        """A question's log; `context` (the thread) goes on every line."""
        return QuestionLog(self, question_id, context)

    def _lines(self) -> list[str]:
        return [line for p in self._files() for line in p.read_text(encoding="utf-8").splitlines()]

    def steps(self, thread_id: str, question_id: str) -> list[dict[str, Any]]:
        """One answer's steps, in the order they happened."""
        found = []
        with self._lock:
            lines = self._lines()
        for line in lines:
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if entry.get("thread_id") == thread_id and entry.get("question_id") == question_id:
                found.append(entry)
        return found

    def forget(self, thread_id: str) -> None:
        """Remove a thread's lines (its conversation was deleted)."""
        with self._lock:
            for path in self._files():
                kept = []
                for line in path.read_text(encoding="utf-8").splitlines():
                    try:
                        entry = json.loads(line)
                    except ValueError:
                        kept.append(line)
                        continue
                    if entry.get("thread_id") != thread_id:
                        kept.append(line)
                partial = path.with_name(path.name + ".partial")
                partial.write_text("".join(f"{line}\n" for line in kept), encoding="utf-8")
                partial.replace(path)

    def write(self, entry: dict[str, Any]) -> None:
        line = json.dumps(entry, ensure_ascii=False, default=str)
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._rotate()
            with self.path.open("a", encoding="utf-8") as out:
                out.write(line + "\n")


class QuestionLog:
    def __init__(
        self, log: AgentLog, question_id: str, context: dict[str, str] | None = None
    ) -> None:
        self.log = log
        self.question_id = question_id
        self.context = context or {}

    def __call__(self, step: dict[str, Any]) -> None:
        at = datetime.now(UTC).isoformat(timespec="milliseconds")
        self.log.write({"at": at, **self.context, "question_id": self.question_id, **step})
