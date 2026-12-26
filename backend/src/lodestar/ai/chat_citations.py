"""Citations in a chat answer, resolved in code (design §6.4, #187).

The model cites what it relied on with markers; only what a tool returned in this question is
kept, so it cannot cite what it never read:

- `[fonte: K2]` a course passage from search_knowledge, `[fonte: M1]` a manual passage from
  search_manual (#194): becomes `[1]`, `[2]` in the text, numbered
  by first use, with the file, pages and section listed in `sources`;
- `[movimento: 41]` a ledger row from query_ledger: leaves the text, listed in `transactions`;
- `[regola: kind]` and `[§6.4]` as for the plan agent (agent_checks.citations).

A total needs no marker: a query_ledger result whose totals (or a row's amount) the answer gives
is cited by code,
as the filters it applied (the period, the category…), listed in `ledger` (#203). Any other
`[word: …]` tag the model invents is removed.

An answer that cites no source at all is general knowledge, and is labelled as such by the caller.
"""

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from lodestar.ai.agent_checks import citations, figures, markers

GENERAL_LABEL = (
    "ℹ️ Risposta di conoscenza generale: non viene dal tuo piano, dal registro, dal materiale "
    "del corso né dal manuale."
)

_SOURCE = re.compile(r"\[fonte:\s*(?P<ids>[^\]\n]*)\]", re.I)
_ROW = re.compile(r"\s*\[movimento:\s*(?P<id>[^\]\n]*)\]", re.I)
_ROW_FIELDS = ("id", "date", "amount", "note")
# [totale: …], [periodo: …], [totals]: tags the model invents; [1] (a passage) is not one.
_INVENTED = re.compile(r"[^\S\n]*\[[^\W\d_][\w ]*(?::[^\]\n]*)?\]")


@dataclass(frozen=True)
class ChatCitations:
    text: str
    sources: list[dict[str, Any]] = field(default_factory=list)  # n, file, pages, section
    transactions: list[dict[str, Any]] = field(default_factory=list)  # id, date, amount, note
    rules: list[str] = field(default_factory=list)
    sections: list[str] = field(default_factory=list)
    ledger: list[dict[str, Any]] = field(default_factory=list)  # filters, count: queries used

    @property
    def general(self) -> bool:
        """Nothing cited: the answer comes from the model's general knowledge."""
        return not (self.sources or self.transactions or self.rules or self.sections or self.ledger)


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


def _decimal(value: Any) -> Decimal | None:
    try:
        return Decimal(str(value))
    except InvalidOperation:
        return None


def _ledger_queries(answer: str, outputs: Sequence[str]) -> list[dict[str, Any]]:
    """The query_ledger results whose non-zero totals or row amounts the answer gives, once each."""
    given = {value for _, value in figures(answer)}
    used: list[dict[str, Any]] = []
    for output in outputs:
        try:
            data = json.loads(output)
        except ValueError:
            continue
        if not (isinstance(data, dict) and isinstance(data.get("totals"), dict)):
            continue
        totals = {_decimal(v) for v in data["totals"].values()}
        rows = data.get("rows")
        rows = rows if isinstance(rows, list) else []
        totals |= {_decimal(r.get("amount")) for r in rows if isinstance(r, dict)}
        totals -= {None, Decimal(0)}
        query = {"filters": data.get("filters") or {}, "count": data.get("count")}
        if totals & given and query not in used:
            used.append(query)
    return used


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

    text = _SOURCE.sub(source, markers(answer))  # prose citations as markers first (#263)
    text = _ROW.sub(row, text)
    text, rules, sections = citations(text, outputs, plan_sections, normalise=False)
    text = _INVENTED.sub("", text)
    text = re.sub(r"[^\S\n]+([.,;:!?])", r"\1", text)
    ledger = _ledger_queries(text, outputs)
    return ChatCitations(text.strip(), sources, transactions, rules, sections, ledger)
