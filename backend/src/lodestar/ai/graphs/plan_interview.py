"""The plan interview on Piano (#196, ADR 0033): a fixed workflow, not an agent (ADR 0021).

    START ─┬─ answer ─→ interpret ─→ record ─→ advance ─→ END
           ├─ accept / skip ───────→ record ─┘
           ├─ back ─→ back ──────────────────┘
           └─ start ─────────────────────────→ advance

The next question without an answer drives the turn (config/interview.py). The model only
interprets the user's answer (interpret); code reads the values and checks them against the
user's words (record), and code computes each suggestion (advance). When every question that
applies has an answer, code builds the plan proposal and submits it, as #195 does; nothing is
written until "Applica". The state lives in the app's checkpointer, so the interview resumes.
"""

import json
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, TypedDict

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError

from lodestar.config.interview import (
    BY_ID,
    Figures,
    Interpretation,
    Problem,
    Suggestion,
    build_proposal,
    next_question,
    read_answer,
    suggest,
)
from lodestar.config.proposal import PlanProposal

THREAD = "plan-interview"
PROMPT_PATH = Path(__file__).parents[1] / "prompts" / "plan_interview.md"
Action = Literal["start", "answer", "accept", "skip", "back"]


def _prompt() -> tuple[str, str]:
    first, _, body = PROMPT_PATH.read_text(encoding="utf-8").partition("\n")
    return first.removeprefix("version:").strip(), body.strip()


PROMPT_VERSION, SYSTEM_PROMPT = _prompt()


class InterviewState(TypedDict, total=False):
    answers: dict[str, dict[str, Any]]
    order: list[str]  # question ids in the order answered, for "Indietro"
    current: dict[str, Any] | None  # id, suggestion, retry
    transcript: list[dict[str, Any]]
    status: str  # asking | done
    proposal_id: int | None
    reply: dict[str, Any]  # action, text
    interpretation: dict[str, Any] | None


@dataclass
class Turn:
    """What one reply needs from the app."""

    figures: Figures
    submit: Callable[[PlanProposal], int]  # stores the proposal; its id
    model: BaseChatModel | None = None  # only an answer in words calls it


def _suggestion(current: dict[str, Any]) -> Suggestion | None:
    s = current.get("suggestion")
    return Suggestion(s["values"], s["why"], s["params"]) if s else None


def _request(current: dict[str, Any], text: str, figures: Figures) -> str:
    q = BY_ID[current["id"]]
    request: dict[str, Any] = {
        "question": q.meaning,
        "slots": [{"name": s.name, "kind": s.kind, "several": s.many, "required": s.required}
                  for s in q.slots],
        "takes_a_list_of_items": q.items,
        "suggestion": (current.get("suggestion") or {}).get("values"),
        "answer": text,
    }  # fmt: skip
    if q.slots[0].kind == "account":
        request["accounts"] = [name for name, *_ in figures.accounts]
    if q.slots[0].kind == "category":
        request["categories"] = list(figures.categories)
    return json.dumps(request, ensure_ascii=False)


def _parse(content: str) -> Interpretation:
    start, end = content.find("{"), content.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("the reply is not JSON")
    return Interpretation.model_validate(json.loads(content[start : end + 1]))


def interpret(model: BaseChatModel, current: dict[str, Any], text: str,
              figures: Figures) -> Interpretation | None:  # fmt: skip
    """The model's reading of the answer; one retry with the error, then None."""
    messages: list[BaseMessage] = [SystemMessage(SYSTEM_PROMPT),
                                   HumanMessage(_request(current, text, figures))]  # fmt: skip
    for attempt in range(2):
        content = str(model.invoke(messages).content)
        try:
            return _parse(content)
        except (ValueError, ValidationError) as exc:
            if attempt == 0:
                fix = f"That is not valid: {exc}. Reply with the JSON only."
                messages += [AIMessage(content), HumanMessage(fix)]
    return None


class Moved(Exception):
    """A step for a question that is no longer the current one (#257)."""


class PlanInterview:
    """The interview's single thread, kept by the app's checkpointer."""

    def __init__(self, checkpointer: BaseCheckpointSaver[Any], lock: threading.Lock) -> None:
        self._saver = checkpointer
        self._lock = lock
        self._turn: Turn | None = None
        self._graph = self._build().compile(checkpointer=checkpointer)

    @staticmethod
    def _config() -> RunnableConfig:
        return {"configurable": {"thread_id": THREAD}}

    def state(self) -> InterviewState:
        values: InterviewState = self._graph.get_state(self._config()).values  # type: ignore[assignment]
        return values

    def reply(
        self, action: Action, text: str | None, turn: Turn, question_id: object = ...
    ) -> InterviewState:
        """`question_id`: the question the user was shown (#257). If another one is current now
        (a request that outlived the page, a second tab), nothing changes: `Moved` is raised."""
        with self._lock:
            if question_id is not ...:
                current = self.state().get("current")
                now = current["id"] if current else None
                if question_id != now:
                    raise Moved(f"answer to {question_id!r}, but {now!r} is current")
            self._turn = turn
            try:
                self._graph.invoke({"reply": {"action": action, "text": text}}, self._config())
            finally:
                self._turn = None
        return self.state()

    def restart(self) -> None:
        with self._lock:
            self._saver.delete_thread(THREAD)

    def _build(self) -> StateGraph[InterviewState]:
        def turn() -> Turn:
            assert self._turn is not None
            return self._turn

        def route(state: InterviewState) -> str:
            action = state["reply"]["action"]
            if action == "back":
                return "back"
            if not state.get("current") or action == "start":
                return "advance"
            return "interpret" if action == "answer" else "record"

        def interpret_node(state: InterviewState) -> InterviewState:
            t = turn()
            if t.model is None:
                raise RuntimeError("no model for an answer in words")
            current, text = state["current"], state["reply"].get("text") or ""
            assert current is not None
            found = interpret(t.model, current, text, t.figures)
            return {"interpretation": found.model_dump() if found else None}

        def record(state: InterviewState) -> InterviewState:
            current = state["current"]
            assert current is not None
            action, text = state["reply"]["action"], state["reply"].get("text")
            q = BY_ID[current["id"]]
            if action in ("accept", "skip"):
                found: Interpretation | None = Interpretation(outcome=action)
            else:
                raw = state.get("interpretation")
                found = Interpretation.model_validate(raw) if raw else None
            answers = dict(state.get("answers", {}))
            value = read_answer(q, found, text or "", _suggestion(current), answers,
                                turn().figures)  # fmt: skip
            transcript = list(state.get("transcript", []))
            if isinstance(value, Problem):
                retry = {"reason": value.reason, "params": value.params}
                transcript.append({"question": q.id, "answer": text, "outcome": "retry",
                                   "reason": value.reason})  # fmt: skip
                return {"current": current | {"retry": retry}, "transcript": transcript,
                        "interpretation": None}  # fmt: skip
            answers[q.id] = value
            outcome = {"accept": "accepted", "skip": "skipped"}.get(action, "answered")
            if found is not None and found.outcome in ("accept", "skip"):
                outcome = "accepted" if found.outcome == "accept" else "skipped"
            transcript.append({"question": q.id, "answer": text, "outcome": outcome,
                               "value": value})  # fmt: skip
            return {"answers": answers, "order": [*state.get("order", []), q.id],
                    "current": None, "transcript": transcript, "interpretation": None}  # fmt: skip

        def back(state: InterviewState) -> InterviewState:
            order = list(state.get("order", []))
            if not order:
                return {"current": None}
            last = order.pop()
            answers = {k: v for k, v in state.get("answers", {}).items() if k != last}
            transcript = [*state.get("transcript", []), {"question": last, "outcome": "back"}]
            return {"answers": answers, "order": order, "current": None, "status": "asking",
                    "proposal_id": None, "transcript": transcript}  # fmt: skip

        def advance(state: InterviewState) -> InterviewState:
            if state.get("current") or state.get("status") == "done":
                return {}
            t = turn()
            answers = state.get("answers", {})
            q = next_question(answers)
            if q is None:
                proposal_id = t.submit(build_proposal(answers, t.figures))
                return {"status": "done", "proposal_id": proposal_id, "current": None}
            s = suggest(q, answers, t.figures)
            suggestion = {"values": s.values, "why": s.why, "params": s.params} if s else None
            return {"status": "asking", "current": {"id": q.id, "suggestion": suggestion,
                                                    "retry": None}}  # fmt: skip

        graph = StateGraph(InterviewState)
        graph.add_node("interpret", interpret_node)
        graph.add_node("record", record)
        graph.add_node("back", back)
        graph.add_node("advance", advance)
        graph.add_conditional_edges(START, route, ["interpret", "record", "back", "advance"])
        graph.add_edge("interpret", "record")
        graph.add_edge("record", "advance")
        graph.add_edge("back", "advance")
        graph.add_edge("advance", END)
        return graph
