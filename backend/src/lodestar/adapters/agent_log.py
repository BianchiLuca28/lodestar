"""The plan agent's steps, one JSON line each, in data/logs/ (design §6.4 guideline 9, #170).

Local only: no cloud tracing. Each line has the time, the question's id and the step (the
question, a model call, a tool with its arguments, result size and latency, a check, a limit).
"""

import json
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


class AgentLog:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()

    def for_question(self, question_id: str) -> "QuestionLog":
        return QuestionLog(self, question_id)

    def write(self, entry: dict[str, Any]) -> None:
        line = json.dumps(entry, ensure_ascii=False, default=str)
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as out:
                out.write(line + "\n")


class QuestionLog:
    def __init__(self, log: AgentLog, question_id: str) -> None:
        self.log = log
        self.question_id = question_id

    def __call__(self, step: dict[str, Any]) -> None:
        at = datetime.now(UTC).isoformat(timespec="milliseconds")
        self.log.write({"at": at, "question_id": self.question_id, **step})
