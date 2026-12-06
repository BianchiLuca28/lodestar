"""An unknown bank export's header and first rows → a guess at which column holds what (#144).

prompt → extract → validate → (retry once) → finish.
One call per file, never per row (ADR 0024): the model names columns, code reads every amount
and date with them, and the user confirms the guess before anything is saved. A guess still
invalid after the retry is dropped: the user's form starts empty. A model that does not answer
raises to the caller.
"""

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import TypedDict

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError

from lodestar.adapters.bank_xlsx import Table
from lodestar.ai.schemas import ColumnGuess
from lodestar.domain.bank_formats import Columns, column_problems

PROMPT_PATH = Path(__file__).parents[1] / "prompts" / "guess_columns.md"
MAX_ATTEMPTS = 2
ROWS_SHOWN = 5


def _prompt() -> tuple[str, str]:
    first, _, body = PROMPT_PATH.read_text(encoding="utf-8").partition("\n")
    return first.removeprefix("version:").strip(), body.strip()


PROMPT_VERSION, PROMPT = _prompt()


@dataclass(frozen=True)
class Guess:
    columns: Columns | None  # None: no valid guess, the form starts empty
    attempts: int
    prompt_version: str = field(default=PROMPT_VERSION)


class State(TypedDict, total=False):
    messages: list[BaseMessage]
    guess: ColumnGuess | None
    errors: list[str]
    attempts: int


def _request(table: Table) -> str:
    lines = ["Columns (name: kind of values; data = a date cell, numero = a number cell):"]
    lines += [f"- {c.name}: {c.kind}" for c in table.columns]
    lines.append("\nFirst rows, one cell per column, separated by ' | ':")
    lines.append(" | ".join(c.name for c in table.columns))
    lines += [" | ".join(cell or "" for cell in row) for row in table.rows[:ROWS_SHOWN]]
    if table.values:
        lines.append("\nEvery value of the columns with few different values:")
        lines += [f"- {name}: {', '.join(values)}" for name, values in table.values.items()]
    return "\n".join(lines)


def _parse_answer(content: str) -> ColumnGuess:
    text = content.strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("the answer is not JSON")
    return ColumnGuess.model_validate(json.loads(text[start : end + 1]))


def _columns(guess: ColumnGuess) -> Columns:
    return Columns(
        date=guess.date or "",
        note=guess.note or "",
        amount=guess.amount,
        money_in=guess.money_in,
        money_out=guess.money_out,
        details=guess.details,
        hint=guess.hint,
        status=guess.status,
        skip=tuple(guess.skip),
        date_format=guess.date_format,
        decimal=guess.decimal,
    )


def _problems(guess: ColumnGuess, table: Table) -> list[str]:
    titles = [c.name for c in table.columns]
    problems = []
    if not guess.date:
        problems.append("date: name the column with the movement's date")
    if not guess.note:
        problems.append("note: name the column with the movement's description")
    problems += [
        p for p in column_problems(_columns(guess), titles)
        if not p.startswith(("date: '' ", "note: '' "))
    ]  # fmt: skip
    seen = table.values.get(guess.status or "", [])
    problems += [f"skip: {v!r} is not a value of {guess.status!r}" for v in guess.skip
                 if guess.status and v not in seen]  # fmt: skip
    return problems


def build_graph(model: BaseChatModel, table: Table):  # type: ignore[no-untyped-def]
    def extract(state: State) -> State:
        reply = model.invoke(state["messages"])  # a model that is down raises to the caller
        content = str(reply.content)
        messages = [*state["messages"], AIMessage(content=content)]
        attempts = state.get("attempts", 0) + 1
        try:
            guess = _parse_answer(content)
        except (ValueError, ValidationError) as exc:
            return {"messages": messages, "guess": None, "errors": [f"invalid JSON: {exc}"],
                    "attempts": attempts}  # fmt: skip
        return {"messages": messages, "guess": guess, "errors": [], "attempts": attempts}

    def validate(state: State) -> State:
        guess = state.get("guess")
        if guess is None:
            return {}  # bad JSON keeps its error
        return {"errors": _problems(guess, table)}

    def retry(state: State) -> State:
        feedback = "Your answer has these problems:\n" + "\n".join(
            f"- {e}" for e in state["errors"]
        )
        feedback += "\nAnswer again with the corrected JSON only."
        return {"messages": [*state["messages"], HumanMessage(content=feedback)]}

    def route(state: State) -> str:
        if not state["errors"] or state["attempts"] >= MAX_ATTEMPTS:
            return END
        return "retry"

    graph = StateGraph(State)
    graph.add_node("extract", extract)
    graph.add_node("validate", validate)
    graph.add_node("retry", retry)
    graph.add_edge(START, "extract")
    graph.add_edge("extract", "validate")
    graph.add_conditional_edges("validate", route, {"retry": "retry", END: END})
    graph.add_edge("retry", "extract")
    return graph.compile()


def guess_columns(model: BaseChatModel, table: Table) -> Guess:
    """The model's guess at `table`'s columns, valid for the file, or none."""
    messages: list[BaseMessage] = [SystemMessage(content=PROMPT),
                                   HumanMessage(content=_request(table))]  # fmt: skip
    final = build_graph(model, table).invoke({"messages": messages, "attempts": 0})
    guess, errors = final.get("guess"), final.get("errors", [])
    if guess is None or errors:
        return Guess(None, final.get("attempts", 0))
    return Guess(_columns(guess), final["attempts"])
