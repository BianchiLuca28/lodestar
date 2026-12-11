"""One imported bank line → a suggested category and subcategory (issue #137, design §6.1).

prompt → extract → validate → (retry once) → finish.
The amount, date and accounts were read by code from the statement; the model only picks from the
configured categories, given the bank's description, its own category as a hint, the amount, the
direction and the most similar past lines. A pick that fails validation twice is dropped: the
category stays empty with a review note, never an invented one (invariants 1 and 2).
A model that does not answer raises: the caller keeps the line queued and retries later.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TypedDict

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError

from lodestar.adapters.db.examples_index import Example
from lodestar.ai.graphs.parse_message import ParseContext, examples_block, store_rules
from lodestar.ai.schemas import CategoryPick
from lodestar.domain.errors import FieldError
from lodestar.domain.ledger import LineInput, default_subcategory, validate_line
from lodestar.domain.review_notes import encode, note

PROMPT_PATH = Path(__file__).parents[1] / "prompts" / "suggest_category.md"
MAX_ATTEMPTS = 2


def _prompt() -> tuple[str, str]:
    first, _, body = PROMPT_PATH.read_text(encoding="utf-8").partition("\n")
    return first.removeprefix("version:").strip(), body.strip()


PROMPT_VERSION, PROMPT_TEMPLATE = _prompt()


@dataclass(frozen=True)
class BankMovement:
    """An imported line still to categorise, with what the bank said about it."""

    line: LineInput  # date, amount, accounts and note, as read from the statement
    details: str | None = None
    hint: str | None = None  # the bank's own category


@dataclass(frozen=True)
class Suggestion:
    category: str  # "" when nothing valid was suggested
    subcategory: str | None
    review_note: str | None
    attempts: int
    prompt_version: str = field(default=PROMPT_VERSION)


class State(TypedDict, total=False):
    messages: list[BaseMessage]
    pick: CategoryPick | None
    errors: list[str]
    attempts: int


def _system_prompt(ctx: ParseContext, examples: Sequence[Example]) -> str:
    return PROMPT_TEMPLATE.format(
        categories="\n".join(
            f"- {name}: {', '.join(subs) if subs else '(no subcategories)'}"
            for name, subs in ctx.categories
        ),
        store_rules=store_rules(ctx),
        examples=examples_block(examples, ctx.catalog),
    )


def _request(movement: BankMovement) -> str:
    line = movement.line
    direction = (
        f"money out of {line.from_account}"
        if line.from_account
        else f"money into {line.to_account}"
    )
    return "\n".join(
        [
            f"Description: {line.note or 'none'}",
            f"Details: {movement.details or 'none'}",
            f"Bank's category: {movement.hint or 'none'}",
            f"Amount: {line.amount} EUR, {direction}",
            f"Date: {line.date.isoformat()}",
        ]
    )


def _parse_answer(content: str) -> CategoryPick:
    text = content.strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("the answer is not JSON")
    return CategoryPick.model_validate(json.loads(text[start : end + 1]))


def _picked_line(movement: BankMovement, pick: CategoryPick, ctx: ParseContext) -> LineInput:
    category = pick.category or ""
    sub = default_subcategory(category, pick.subcategory, ctx.catalog)
    return replace(movement.line, category=category, subcategory=sub)


def build_graph(  # type: ignore[no-untyped-def]
    model: BaseChatModel, ctx: ParseContext, movement: BankMovement
):
    def extract(state: State) -> State:
        reply = model.invoke(state["messages"])  # a model that is down raises to the caller
        content = str(reply.content)
        messages = [*state["messages"], AIMessage(content=content)]
        attempts = state.get("attempts", 0) + 1
        try:
            pick = _parse_answer(content)
        except (ValueError, ValidationError) as exc:
            return {
                "messages": messages,
                "pick": None,
                "errors": [f"invalid JSON: {exc}"],
                "attempts": attempts,
            }
        return {"messages": messages, "pick": pick, "errors": [], "attempts": attempts}

    def validate(state: State) -> State:
        pick = state.get("pick")
        if state["errors"] or pick is None or pick.category is None:
            return {}  # bad JSON keeps its error; "nothing fits" is an answer, not an error
        try:
            validate_line(_picked_line(movement, pick, ctx), ctx.catalog)
        except FieldError as exc:
            return {"errors": [str(exc)]}
        return {"errors": []}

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


def suggest_category(
    model: BaseChatModel,
    ctx: ParseContext,
    movement: BankMovement,
    examples: Sequence[Example],
) -> Suggestion:
    """The category and subcategory for one bank line, or an empty category with the reason."""
    messages: list[BaseMessage] = [
        SystemMessage(content=_system_prompt(ctx, examples)),
        HumanMessage(content=_request(movement)),
    ]
    final = build_graph(model, ctx, movement).invoke({"messages": messages})
    attempts = final.get("attempts", 0)
    pick, errors = final.get("pick"), final.get("errors", [])
    if errors or pick is None:
        why = encode([note("category_not_suggested", detail="; ".join(errors))])
        return Suggestion("", None, why, attempts)
    if pick.category is None:
        why = encode([note("category_not_suggested", detail="no category fits this movement")])
        return Suggestion("", None, why, attempts)
    line = _picked_line(movement, pick, ctx)
    return Suggestion(line.category, line.subcategory, None, attempts)
