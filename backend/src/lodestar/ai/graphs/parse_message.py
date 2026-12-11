"""One inbound message → proposed ledger lines (design §6.1).

context → retrieve examples → extract → resolve → validate → (retry once) → finish.
The LLM copies the date words; `resolve` turns them into a date (domain/dates.py) and applies
the subcategory rule (no specific subcategory → "Altro", when the category has one).
The LLM only extracts; every check is code. A second failure still yields lines, with a
review note, so the user decides in the Inbox (drafts first, invariant 1).
"""

import json
import logging
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import TypedDict
from zoneinfo import ZoneInfo

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError

from lodestar.adapters.db.examples_index import Example
from lodestar.ai.retrieval import search_text
from lodestar.ai.schemas import Extraction, ProposedLine
from lodestar.config.catalog import catalog_of
from lodestar.config.models import AppConfig
from lodestar.domain.dates import resolve_date
from lodestar.domain.errors import FieldError
from lodestar.domain.ledger import Catalog, LineInput, default_subcategory, validate_line
from lodestar.domain.money import written_amounts
from lodestar.domain.review_notes import ReviewNote, encode, english, note

PROMPTS = Path(__file__).parents[1] / "prompts"
PROMPT_PATH = PROMPTS / "parse_message.md"
CORRECTION_PATH = PROMPTS / "correct_message.md"
MAX_ATTEMPTS = 2
EXAMPLES = 5

log = logging.getLogger(__name__)

Retriever = Callable[[str], Sequence[Example]]


def _prompt(path: Path = PROMPT_PATH) -> tuple[str, str]:
    first, _, body = path.read_text(encoding="utf-8").partition("\n")
    return first.removeprefix("version:").strip(), body.strip()


PROMPT_VERSION, PROMPT_TEMPLATE = _prompt()
CORRECTION_VERSION, CORRECTION_TEMPLATE = _prompt(CORRECTION_PATH)


@dataclass(frozen=True)
class ParseContext:
    catalog: Catalog
    accounts: Sequence[tuple[str, str]]  # (name, type)
    categories: Sequence[tuple[str, Sequence[str]]]
    default_account: str
    cash_account: str
    timezone: str = "Europe/Rome"
    trip_tag: str | None = None

    @classmethod
    def from_config(cls, config: AppConfig, trip_tag: str | None = None) -> "ParseContext":
        accounts = config.accounts
        default = next((a for a in accounts if a.is_default), accounts[0]).name
        cash = next((a.name for a in accounts if a.type == "cash"), default)
        return cls(
            catalog=catalog_of(config),
            accounts=[(a.name, a.type) for a in accounts],
            categories=[(c.name, c.subcategories) for c in config.categories],
            default_account=default,
            cash_account=cash,
            timezone=config.settings.timezone,
            trip_tag=trip_tag,
        )

    def with_subcategories(self, used: Mapping[str, Sequence[str]]) -> "ParseContext":
        """Show the model the user's own subcategory names: past ones first, then config's."""
        merged = []
        for name, configured in self.categories:
            past = list(used.get(name, []))
            merged.append((name, past + [s for s in configured if s not in past]))
        return replace(self, categories=merged)


@dataclass(frozen=True)
class ParseResult:
    lines: list[LineInput]
    review_note: str | None
    attempts: int
    prompt_version: str = field(default=PROMPT_VERSION)


class State(TypedDict, total=False):
    text: str  # what the user wrote: searched for examples, and the amounts it may contain
    request: str  # what the model is asked, when it is not `text` itself (a correction)
    search: str  # the example search, when it is not `text` cleaned (a correction)
    known_amounts: list[Decimal]  # amounts already in the draft being corrected
    correcting: bool  # a correction may remove the trip tag, so it is not re-applied
    examples: list[Example]
    messages: list[BaseMessage]
    today: date
    lines: list[ProposedLine]
    errors: list[ReviewNote]  # sent back to the model in English, and kept for the user
    date_notes: list[ReviewNote]  # unclear date words: flagged for the user, never retried
    attempts: int


def examples_block(examples: Sequence[Example], catalog: Catalog) -> str:
    if not examples:
        return "No past examples are available."
    rows = [
        f'- "{e.note}" → category "{e.category}", subcategory '
        + (
            f'"{sub}"'
            if (sub := default_subcategory(e.category, e.subcategory, catalog))
            else "null"
        )
        + f", from {e.from_account or 'null'}, to {e.to_account or 'null'}"
        for e in examples
    ]
    return "\n".join(rows)


def store_rules(ctx: ParseContext) -> str:
    """The user's rule (14/11/2026): whatever is bought on Amazon goes under the Amazon category."""
    amazon = next((name for name, _ in ctx.categories if "amazon" in name.lower()), None)
    if amazon is None:
        return ""
    return (
        f'Anything bought on Amazon goes under "{amazon}", whatever the item (a cable, clothes,'
        ' a gift); the message usually says "amazon". A subscription such as Amazon Prime'
        " is not a purchase and keeps its subscription category."
    )


def _system_prompt(ctx: ParseContext, today: date, examples: Sequence[Example] = ()) -> str:
    trip = (
        f'A trip is active: set tag "{ctx.trip_tag}" on every line'
        " unless the message says otherwise."
        if ctx.trip_tag
        else "No trip is active: leave tag null unless the message gives one."
    )
    return PROMPT_TEMPLATE.format(
        today=f"{today.isoformat()} ({today.strftime('%A')})",
        accounts="\n".join(f"- {name} ({kind})" for name, kind in ctx.accounts),
        default_account=ctx.default_account,
        cash_account=ctx.cash_account,
        categories="\n".join(
            f"- {name}: {', '.join(subs) if subs else '(no subcategories)'}"
            for name, subs in ctx.categories
        ),
        trip=trip,
        examples=examples_block(examples, ctx.catalog),
        store_rules=store_rules(ctx),
    )


def to_line_input(line: ProposedLine) -> LineInput:
    return LineInput(
        date=line.date or date.min,  # always set by `resolve` before this runs
        amount=line.amount,
        from_account=line.from_account or None,
        to_account=line.to_account or None,
        category=line.category,
        subcategory=line.subcategory or None,
        note=line.note or None,
        tag=line.tag or None,
        exclude_from_stats=False,
    )


def check(
    lines: Sequence[ProposedLine],
    catalog: Catalog,
    today: date,
    message: str | None = None,
    known_amounts: Collection[Decimal] = (),
) -> list[ReviewNote]:
    """Every problem with the proposed lines: the model reads them in English, the user in
    Italian (#209); both can act on them.

    With the message, every amount must be written in it or already be in the draft being
    corrected: the user always types each line's amount (28/11/2026), so any other number
    was made up by the model (invariant 2).
    """
    if not lines:
        return [note("no_lines")]
    errors = []
    written = written_amounts(message) | set(known_amounts) if message is not None else None
    for number, line in enumerate(lines, start=1):
        if written is not None and line.amount not in written:
            errors.append(note("amount_not_written", line=number, amount=line.amount))
        if line.date is not None and line.date > today:
            errors.append(note("future_date", line=number, date=line.date, today=today))
        try:
            validate_line(to_line_input(line), catalog)
        except FieldError as exc:
            errors.append(note("invalid_line", line=number, error=exc.key, detail=exc))
    return errors


def _parse_answer(content: str) -> list[ProposedLine]:
    text = content.strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("the answer is not JSON")
    return Extraction.model_validate(json.loads(text[start : end + 1])).lines


def build_graph(  # type: ignore[no-untyped-def]
    model: BaseChatModel,
    ctx: ParseContext,
    retriever: Retriever | None = None,
    latest: date | None = None,  # a bill's due date, when after the send day (#157)
):
    accounts = [name for name, _ in ctx.accounts]

    def retrieve(state: State) -> State:
        examples: list[Example] = []
        if retriever is not None:
            try:
                query = state.get("search") or search_text(state["text"], accounts)
                examples = list(retriever(query))[:EXAMPLES]
            except Exception:  # the parser still works without examples
                log.warning("example retrieval failed; parsing without examples", exc_info=True)
        system = SystemMessage(content=_system_prompt(ctx, state["today"], examples))
        request = HumanMessage(content=state.get("request") or state["text"])
        return {"examples": examples, "messages": [system, request]}

    def extract(state: State) -> State:
        reply = model.invoke(state["messages"])
        content = str(reply.content)
        messages = [*state["messages"], AIMessage(content=content)]
        attempts = state.get("attempts", 0) + 1
        try:
            lines = _parse_answer(content)
        except (ValueError, ValidationError) as exc:
            return {
                "messages": messages,
                "lines": [],
                "errors": [note("model_answer", detail=f"invalid JSON: {exc}")],
                "attempts": attempts,
            }
        return {"messages": messages, "lines": lines, "errors": [], "attempts": attempts}

    def resolve(state: State) -> State:
        today, notes = state["today"], []
        trip_tag = None if state.get("correcting") else ctx.trip_tag
        lines = []
        for number, line in enumerate(state["lines"], start=1):
            resolved = resolve_date(line.date_text, today)
            if resolved is None:  # do not guess: today as a placeholder, and say so
                notes.append(note("unreadable_date", line=number, words=line.date_text, date=today))
                resolved = today
            sub = default_subcategory(line.category, line.subcategory, ctx.catalog)
            update = {"date": resolved, "subcategory": sub}
            if trip_tag and not line.tag:  # the model often forgets it: code applies it
                update["tag"] = trip_tag
            lines.append(line.model_copy(update=update))
        return {"lines": lines, "date_notes": notes}

    def validate(state: State) -> State:
        if state["errors"]:
            return {}
        known = state.get("known_amounts", [])
        last = max(state["today"], latest or state["today"])
        return {"errors": check(state["lines"], ctx.catalog, last, state["text"], known)}

    def retry(state: State) -> State:
        feedback = "Your answer has these problems:\n" + "\n".join(
            f"- {english(e)}" for e in state["errors"]
        )
        feedback += "\nAnswer again with the corrected JSON only."
        return {"messages": [*state["messages"], HumanMessage(content=feedback)]}

    def route(state: State) -> str:
        if not state["errors"] or state["attempts"] >= MAX_ATTEMPTS:
            return END
        return "retry"

    graph = StateGraph(State)
    graph.add_node("retrieve", retrieve)
    graph.add_node("extract", extract)
    graph.add_node("resolve", resolve)
    graph.add_node("validate", validate)
    graph.add_node("retry", retry)
    graph.add_edge(START, "retrieve")
    graph.add_edge("retrieve", "extract")
    graph.add_edge("extract", "resolve")
    graph.add_edge("resolve", "validate")
    graph.add_conditional_edges("validate", route, {"retry": "retry", END: END})
    graph.add_edge("retry", "extract")
    return graph.compile()


def _run(
    model: BaseChatModel,
    ctx: ParseContext,
    state: State,
    sent_at: datetime,
    retriever: Retriever | None,
    prompt_version: str = PROMPT_VERSION,
    latest: date | None = None,
) -> ParseResult:
    today = sent_at.astimezone(ZoneInfo(ctx.timezone)).date()
    final = build_graph(model, ctx, retriever, latest).invoke(state | {"today": today})
    errors: list[ReviewNote] = [*final.get("errors", []), *final.get("date_notes", [])]
    return ParseResult(
        lines=[to_line_input(line) for line in final.get("lines", [])],
        review_note=encode(errors),
        attempts=final.get("attempts", 0),
        prompt_version=prompt_version,
    )


def parse_message(
    model: BaseChatModel,
    ctx: ParseContext,
    message: str,
    sent_at: datetime,
    retriever: Retriever | None = None,
    latest: date | None = None,
) -> ParseResult:
    """`latest`: the last day a line may fall on when after the send day, a bill's due date
    (#157); by default no line lies in the future."""
    return _run(model, ctx, {"text": message}, sent_at, retriever, latest=latest)


def _draft_json(lines: Sequence[LineInput]) -> str:
    """The draft in the shape the model answers in; dates as words the app reads back."""
    rows = [
        {
            "date_text": line.date.strftime("%d/%m/%Y"),
            "amount": str(line.amount),
            "from_account": line.from_account,
            "to_account": line.to_account,
            "category": line.category,
            "subcategory": line.subcategory,
            "note": line.note,
            "tag": line.tag,
        }
        for line in lines
    ]
    return json.dumps({"lines": rows}, ensure_ascii=False)


def correct_draft(
    model: BaseChatModel,
    ctx: ParseContext,
    original: str,
    previous: Sequence[LineInput],
    correction: str,
    sent_at: datetime,
    retriever: Retriever | None = None,
) -> ParseResult:
    """A Telegram reply to a draft (design §6.1 step 6): the same graph, shown the original
    message, the current lines and the correction. `sent_at` is the original message's, so
    its date words keep their meaning."""
    request = CORRECTION_TEMPLATE.format(
        original=original, draft=_draft_json(previous), correction=correction
    )
    accounts = [name for name, _ in ctx.accounts]
    state: State = {
        "text": f"{original}\n{correction}",
        "request": request,
        "search": " ".join(search_text(part, accounts) for part in (original, correction)),
        "known_amounts": [line.amount for line in previous],
        "correcting": True,
    }
    version = f"{PROMPT_VERSION}+correct-{CORRECTION_VERSION}"
    return _run(model, ctx, state, sent_at, retriever, version)
