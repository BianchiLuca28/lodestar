"""Citations in a chat answer, resolved in code (design §6.4, #187).

The model cites what it relied on with markers; only what a tool returned in this question is
kept, so it cannot cite what it never read:

- `[fonte: K2]` a course passage from search_knowledge: becomes `[1]`, `[2]` in the text, numbered
  by first use, with the file, pages and section listed in `sources`;
- `[movimento: 41]` a ledger row from query_ledger: leaves the text, listed in `transactions`;
- `[regola: kind]` and `[§6.4]` as for the plan agent (agent_checks.citations).

An answer that cites no source at all is general knowledge, and is labelled as such by the caller.
"""

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from lodestar.ai.agent_checks import citations

GENERAL_LABEL = (
    "ℹ️ Risposta di conoscenza generale: non viene dal tuo piano, dal registro né dal materiale "
    "del corso."
)

_SOURCE = re.compile(r"\[fonte:\s*(?P<ids>[^\]\n]*)\]", re.I)
_ROW = re.compile(r"\s*\[movimento:\s*(?P<id>[^\]\n]*)\]", re.I)
_ROW_FIELDS = ("id", "date", "amount", "note")


@dataclass(frozen=True)
class ChatCitations:
    text: str
    sources: list[dict[str, Any]] = field(default_factory=list)  # n, file, pages, section
    transactions: list[dict[str, Any]] = field(default_factory=list)  # id, date, amount, note
    rules: list[str] = field(default_factory=list)
    sections: list[str] = field(default_factory=list)

    @property
    def general(self) -> bool:
        """Nothing cited: the answer comes from the model's general knowledge."""
        return not (self.sources or self.transactions or self.rules or self.sections)


def _ledger_rows(outputs: Sequence[str]) -> dict[str, dict[str, Any]]:
    rows: dict[str, dict[str, Any]] = {}
    for output in outputs:
        try:
            data = json.loads(output)
        except ValueError:
            continue
        if isinstance(data, dict) and isinstance(data.get("rows"), list):
            for row in data["rows"]:
                if isinstance(row, dict) and "id" in row:
                    rows[str(row["id"])] = {k: row.get(k) for k in _ROW_FIELDS}
    return rows


def chat_citations(
    answer: str,
    outputs: Sequence[str],
    passages: Mapping[str, Mapping[str, str | None]],
    plan_sections: set[str],
) -> ChatCitations:
    numbers: dict[str, int] = {}
    sources: list[dict[str, Any]] = []

    def source(match: re.Match[str]) -> str:
        refs = ""
        for key in (k.strip().upper() for k in match.group("ids").split(",")):
            if key not in passages:
                continue
            if key not in numbers:
                numbers[key] = len(numbers) + 1
                sources.append({"n": numbers[key], **passages[key]})
            refs += f"[{numbers[key]}]"
        return refs

    rows = _ledger_rows(outputs)
    transactions: list[dict[str, Any]] = []

    def row(match: re.Match[str]) -> str:
        found = rows.get(match.group("id").strip())
        if found is not None and found not in transactions:
            transactions.append(found)
        return ""

    text = _SOURCE.sub(source, answer)
    text = _ROW.sub(row, text)
    text, rules, sections = citations(text, outputs, plan_sections)
    text = re.sub(r"[^\S\n]+([.,;:!?])", r"\1", text)
    return ChatCitations(text.strip(), sources, transactions, rules, sections)
