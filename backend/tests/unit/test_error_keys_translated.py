"""Every error the backend can send has its text in both UI languages (#209)."""

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / "backend" / "src" / "lodestar"


def _raised_keys() -> list[str]:
    keys = set()
    for path in SOURCE.rglob("*.py"):
        keys |= set(re.findall(r'"error\.(\w+)"', path.read_text(encoding="utf-8")))
    return sorted(keys)


@pytest.mark.parametrize("language", ["it", "en"])
def test_every_error_key_the_backend_raises_has_a_text(language: str) -> None:
    keys = _raised_keys()
    assert len(keys) > 30
    texts = json.loads((ROOT / "frontend" / "src" / "i18n" / f"{language}.json").read_text("utf-8"))
    assert [k for k in keys if k not in texts["error"]] == []


@pytest.mark.parametrize("language", ["it", "en"])
def test_every_reason_the_interview_asks_again_has_its_text(language: str) -> None:
    source = (SOURCE / "config" / "interview.py").read_text(encoding="utf-8")
    reasons = set(re.findall(r'Problem\("(\w+)"', source))
    path = ROOT / "frontend" / "src" / "i18n" / f"{language}.json"
    texts = json.loads(path.read_text(encoding="utf-8"))["piano"]["interview"]["retry"]
    assert sorted(r for r in reasons if r not in texts) == []
