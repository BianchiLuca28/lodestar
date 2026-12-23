"""Logging is configured at startup and agent step logs rotate (#261)."""

import json
import logging
import re
from pathlib import Path

import yaml

from lodestar.adapters.agent_log import AgentLog
from lodestar.logging_setup import configure_logging

ROOT = Path(__file__).parents[3]


def test_each_line_has_a_time_a_level_and_the_logger() -> None:
    configure_logging()
    configure_logging()  # idempotent
    handlers = [h for h in logging.getLogger("lodestar").handlers if h.get_name() == "lodestar"]
    assert len(handlers) == 1
    record = logging.LogRecord("lodestar.jobs.backup", logging.WARNING, "", 0, "job failed",
                               None, None)  # fmt: skip
    line = handlers[0].format(record)
    assert re.match(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d WARNING lodestar\.jobs\.backup: job failed$",
                    line)  # fmt: skip


def test_an_agent_log_rotates_by_size_and_keeps_reading_old_steps(tmp_path: Path) -> None:
    log = AgentLog(tmp_path / "chat_agent.jsonl", max_bytes=200, keep=3)
    for i in range(12):
        log.write({"thread_id": "t1", "question_id": f"q{i % 3}", "step": i, "pad": "x" * 40})
    files = sorted(p.name for p in tmp_path.iterdir())
    assert files == ["chat_agent.1.jsonl", "chat_agent.2.jsonl", "chat_agent.jsonl"]
    assert all(p.stat().st_size < 400 for p in tmp_path.iterdir())
    steps = [s["step"] for s in log.steps("t1", "q0")]
    assert steps == sorted(steps) and steps[-1] == 9  # in order, across files

    log.forget("t1")
    assert all(
        json.loads(line).get("thread_id") != "t1"
        for p in tmp_path.iterdir()
        for line in p.read_text(encoding="utf-8").splitlines()
    )


def test_docker_logs_are_capped() -> None:
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    for name, service in compose["services"].items():
        options = service.get("logging", {}).get("options", {})
        assert options.get("max-size") and options.get("max-file"), name
