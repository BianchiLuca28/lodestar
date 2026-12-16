"""Chat conversations kept between questions (design §6.4 guideline 8, #188).

Each thread's state is kept by LangGraph's SQLite checkpointer, in the app's database:

- `messages`: what the model sees of earlier turns: each question, the tool calls with their
  results, and the final answer as the model wrote it (retry prompts and failed drafts are not
  kept; a withheld answer keeps nothing);
- `passages`: every course passage read in the thread, by id (K1, K2… run across the thread);
- `turns`: what the Chat page shows: each question with its checked answer.

Before a question the history is trimmed in code to a token budget, so a long thread still fits
the model's context: first the tool results of the oldest turns, turn by turn, then whole oldest
turns. The current question is not part of the history, so it is never dropped.
"""

import json
import math
import operator
import re
import threading
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Any, TypedDict

from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages

from lodestar.adapters.db.engine import connect
from lodestar.ai.graphs.react import text_of

CHARS_PER_TOKEN = 3.5  # on the safe side: Italian and JSON cut into more tokens than English
_RESULT = re.compile(r"<tool_result[^>]*>\n?(.*?)\n?</tool_result>", re.S)


def _merge(old: dict[str, Any], new: dict[str, Any]) -> dict[str, Any]:
    return {**(old or {}), **(new or {})}


class ConversationState(TypedDict, total=False):
    messages: Annotated[list[AnyMessage], add_messages]
    passages: Annotated[dict[str, Any], _merge]
    turns: Annotated[list[dict[str, Any]], operator.add]


@dataclass(frozen=True)
class Thread:
    messages: list[AnyMessage] = field(default_factory=list)
    passages: dict[str, Any] = field(default_factory=dict)
    turns: list[dict[str, Any]] = field(default_factory=list)


def estimate_tokens(message: AnyMessage) -> int:
    size = len(text_of(message))
    if isinstance(message, AIMessage) and message.tool_calls:
        size += len(json.dumps(message.tool_calls, ensure_ascii=False))
    return math.ceil(size / CHARS_PER_TOKEN) + 4  # a few tokens of framing per message


def _turns(messages: Sequence[AnyMessage]) -> list[list[AnyMessage]]:
    """The history cut into turns, each starting at a question."""
    turns: list[list[AnyMessage]] = []
    for message in messages:
        if isinstance(message, HumanMessage) or not turns:
            turns.append([])
        turns[-1].append(message)
    return turns


def _is_tool_step(message: AnyMessage) -> bool:
    return isinstance(message, ToolMessage) or (
        isinstance(message, AIMessage) and bool(message.tool_calls)
    )


def trim(messages: Sequence[AnyMessage], budget: int) -> list[AnyMessage]:
    """The history cut to `budget` tokens: old tool results first, then old turns."""
    turns = _turns(messages)

    def size() -> int:
        return sum(estimate_tokens(m) for turn in turns for m in turn)

    for i in range(len(turns)):
        if size() <= budget:
            break
        turns[i] = [m for m in turns[i] if not _is_tool_step(m)]
    while turns and size() > budget:
        turns.pop(0)
    return [m for turn in turns for m in turn]


def tool_outputs(messages: Sequence[AnyMessage]) -> list[str]:
    """The data inside the tool results still in the history (they ground a follow-up)."""
    return [
        match
        for m in messages
        if isinstance(m, ToolMessage)
        for match in _RESULT.findall(text_of(m))
    ]


def complete_steps(messages: Sequence[AnyMessage]) -> list[AnyMessage]:
    """The tool calls whose every result is there, with those results: what may be kept."""
    answered = {m.tool_call_id for m in messages if isinstance(m, ToolMessage)}
    kept: list[AnyMessage] = []
    calls: set[str] = set()
    for m in messages:
        if isinstance(m, AIMessage) and m.tool_calls:
            ids = {str(c["id"]) for c in m.tool_calls if c.get("id")}
            if ids and ids <= answered:
                kept.append(AIMessage("", tool_calls=m.tool_calls))
                calls |= ids
        elif isinstance(m, ToolMessage) and m.tool_call_id in calls:
            kept.append(ToolMessage(m.content, tool_call_id=m.tool_call_id, name=m.name))
    return kept


class Conversations:
    """The threads' state, in the app's SQLite database through LangGraph's checkpointer."""

    def __init__(self, db: Path) -> None:
        self._conn = connect(db, check_same_thread=False)
        self._saver = SqliteSaver(self._conn)
        self._saver.setup()
        self._lock = threading.Lock()
        graph = StateGraph(ConversationState)
        graph.add_node("keep", lambda state: {})
        graph.add_edge(START, "keep")
        graph.add_edge("keep", END)
        self._graph = graph.compile(checkpointer=self._saver)

    @staticmethod
    def _config(thread_id: str) -> RunnableConfig:
        return {"configurable": {"thread_id": thread_id}}

    @property
    def checkpointer(self) -> SqliteSaver:
        """The saver, shared with the plan interview (#196) so it lives in the same database."""
        return self._saver

    @property
    def lock(self) -> threading.Lock:
        return self._lock

    def get(self, thread_id: str) -> Thread:
        values = self._graph.get_state(self._config(thread_id)).values
        return Thread(list(values.get("messages", [])), dict(values.get("passages", {})),
                      list(values.get("turns", [])))  # fmt: skip

    def append(
        self,
        thread_id: str,
        messages: Sequence[AnyMessage],
        passages: dict[str, Any],
        turn: dict[str, Any],
    ) -> None:
        with self._lock:
            self._graph.invoke(
                {"messages": list(messages), "passages": passages, "turns": [turn]},
                self._config(thread_id),
            )

    def delete(self, thread_id: str) -> None:
        with self._lock:
            self._saver.delete_thread(thread_id)

    def close(self) -> None:
        self._conn.close()
