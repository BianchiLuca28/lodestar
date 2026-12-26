"""The ReAct loop the plan agent and the chat agent share (design §6.4, ADR 0021).

    agent ──tool calls──▶ tools ──▶ agent          (ToolNode; errors come back as tool messages)
      │  └─over budget──▶ wrap_up ──▶ agent        (no more tools: answer with what you have)
      └──answer──▶ check ──fix once──▶ agent
                     └──▶ END

Budgets (guideline 3): at most `max_tool_calls` tool calls and `answer_timeout_s` per answer;
each tool call has its own timeout (agent_tools). Checks in code (guidelines 4 and 5): every
figure must come from a tool result and no market-timing language is allowed; a failing answer
is sent back once with what to fix, and a second failure is never shown (invariants 2 and 3).

With `on_token` the model is streamed (guideline 10): each piece of text goes out as it comes.
What was streamed is only a draft: `on_reset` says to drop it when the turn turns out to be tool
calls, or when the answer failed a check and is rewritten. The caller shows the final text only.
"""

import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Annotated, Any, Literal, TypedDict

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    AIMessageChunk,
    AnyMessage,
    BaseMessage,
    HumanMessage,
    RemoveMessage,
    ToolMessage,
    message_chunk_to_message,
)
from langchain_core.tools import BaseTool
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode

from lodestar.adapters.llm import model_unreachable
from lodestar.ai.agent_checks import market_timing, stale_dates, tidy_dates, ungrounded
from lodestar.ai.agent_tools import StepLog, ToolRun

Limit = Literal["tool_calls", "time"]
Problem = Literal["ungrounded", "stale_date", "market_timing", "context"]

# Past the deadline, the final "answer with what you have" call still gets this long before
# its stream is cut (#262): a hard stop at the deadline would cut it every time.
WRAP_UP_GRACE_S = 60.0


class ModelUnavailable(Exception):
    """The chat model did not answer (server down, timeout, no tool calling)."""


@dataclass(frozen=True)
class AgentLimits:
    max_tool_calls: int = 8
    tool_timeout_s: float = 15.0
    answer_timeout_s: float = 180.0


@dataclass(frozen=True)
class LoopResult:
    final: str | None  # the checked answer; None when withheld
    problem: Problem | None
    limit: Limit | None
    messages: list[AnyMessage] = field(default_factory=list)  # the whole exchange, as it ended


class State(TypedDict, total=False):
    messages: Annotated[list[AnyMessage], add_messages]
    limit: Limit | None
    retried: bool
    problem: Problem | None
    final: str | None


def text_of(message: BaseMessage) -> str:
    content = message.content
    if isinstance(content, str):
        return content
    return "".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in content)


class Cancelled(Exception):
    """The user stopped the answer, or closed the page (#256): nothing is kept."""


def run_loop(
    model: BaseChatModel,
    tools: Sequence[BaseTool],
    run: ToolRun,
    messages: list[AnyMessage],
    limits: AgentLimits,
    log: StepLog,
    on_token: Callable[[str], None] | None = None,
    on_reset: Callable[[], None] = lambda: None,
    cancel: threading.Event | None = None,
    today: date | None = None,  # for the date check: a past deadline written as one ahead
) -> LoopResult:
    deadline = time.monotonic() + limits.answer_timeout_s

    def stop_if_cancelled() -> None:
        if cancel is not None and cancel.is_set():
            log({"step": "cancelled"})
            raise Cancelled

    # What the user wrote: repeating their own figures ("crollato del 13%") is not inventing.
    said = [text_of(m) for m in messages if isinstance(m, HumanMessage)]
    stop_if_cancelled()
    try:
        bound = model.bind_tools(tools)
    except Exception as exc:  # a model without tool calling cannot run the agent
        raise ModelUnavailable(f"{type(exc).__name__}: {exc}") from exc

    def streamed(chat: Any, history: list[AnyMessage]) -> AIMessage:
        assert on_token is not None
        total: AIMessageChunk | None = None
        sent = False
        for chunk in chat.stream(history):  # leaving the loop closes the model's stream too
            stop_if_cancelled()
            if time.monotonic() >= deadline + WRAP_UP_GRACE_S:  # checked per piece (#262)
                log({"step": "limit", "limit": "time", "unrun": ""})
                raise ModelUnavailable("the answer went past the time limit (answer_timeout_s)")
            piece = text_of(chunk)
            if piece:
                on_token(piece)
                sent = True
            total = chunk if total is None else total + chunk
        if total is None:
            raise ModelUnavailable("the model streamed nothing")
        reply = message_chunk_to_message(total)
        assert isinstance(reply, AIMessage)
        if sent and reply.tool_calls:  # thinking aloud before calling tools: not the answer
            on_reset()
        return reply

    def call(chat: Any, history: list[AnyMessage]) -> AIMessage:
        started = time.monotonic()
        try:
            if on_token is None:
                reply: AIMessage = chat.invoke(history)
            else:
                try:
                    reply = streamed(chat, history)
                except (Cancelled, ModelUnavailable):
                    raise
                except Exception as exc:  # no streaming with tools here: one plain call instead
                    if model_unreachable(exc):  # nobody to make the plain call to (#262)
                        raise
                    log({"step": "stream", "error": type(exc).__name__})
                    on_reset()
                    reply = chat.invoke(history)
        except (ModelUnavailable, Cancelled):
            raise
        except Exception as exc:
            log({"step": "model", "error": type(exc).__name__,
                 "ms": round((time.monotonic() - started) * 1000)})  # fmt: skip
            raise ModelUnavailable(f"{type(exc).__name__}: {exc}") from exc
        usage = getattr(reply, "usage_metadata", None) or {}
        log({"step": "model", "tool_calls": [c["name"] for c in reply.tool_calls],
             "chars": len(text_of(reply)), "tokens": usage.get("total_tokens"),
             "input_tokens": usage.get("input_tokens"),
             "output_tokens": usage.get("output_tokens"),
             "finish": reply.response_metadata.get("finish_reason"),
             "ms": round((time.monotonic() - started) * 1000)})  # fmt: skip
        return reply

    def agent(state: State) -> dict[str, Any]:
        # After a budget is hit the model gets no tools: it can only answer.
        chat = model if state.get("limit") else bound
        stop_if_cancelled()
        reply = call(chat, state["messages"])
        stop_if_cancelled()  # pressed while the model answered: no tool runs, nothing is kept
        return {"messages": [reply]}

    def tools_done(state: State) -> int:
        return sum(isinstance(m, ToolMessage) for m in state["messages"])

    def after_agent(state: State) -> str:
        last = state["messages"][-1]
        assert isinstance(last, AIMessage)
        if not last.tool_calls:
            return "check"
        if state.get("limit"):  # asked to answer, called a tool anyway
            return "check"
        over = tools_done(state) + len(last.tool_calls) > limits.max_tool_calls
        if over or time.monotonic() >= deadline:
            return "wrap_up"
        return "tools"

    def wrap_up(state: State) -> dict[str, Any]:
        last = state["messages"][-1]
        assert isinstance(last, AIMessage)
        limit: Limit = "time" if time.monotonic() >= deadline else "tool_calls"
        wanted = ", ".join(c["name"] for c in last.tool_calls)
        log({"step": "limit", "limit": limit, "unrun": wanted})
        note = (
            f"Limit reached ({'time' if limit == 'time' else 'tool calls'}): no more tools. "
            f"Answer now with what the tool results above give you, and say plainly what "
            f"is missing because these were not read: {wanted}."
        )
        removed = [RemoveMessage(id=last.id)] if last.id else []
        return {"messages": [*removed, HumanMessage(note)], "limit": limit}

    def check(state: State) -> dict[str, Any]:
        last = state["messages"][-1]
        text = tidy_dates(text_of(last).strip())  # "15 / 12 / 2026" → 15/12/2026
        if not text:  # nothing to show (e.g. still asking for tools after the limit)
            # Cut off by the model's context window (Ollama's default is small).
            cut = last.response_metadata.get("finish_reason") == "length"
            log({"step": "check", "empty": True, "context_full": cut})
            return {"final": None, "problem": "context" if cut else None}
        invented = ungrounded(text, [*run.outputs, *said])
        stale = stale_dates(text, today) if today is not None else []
        timing = market_timing(text)
        problem: Problem | None = (
            "ungrounded" if invented else "stale_date" if stale
            else "market_timing" if timing else None
        )  # fmt: skip
        log({"step": "check", "ungrounded": invented, "stale_dates": stale,
             "market_timing": timing})  # fmt: skip
        if problem is None:
            return {"final": text, "problem": None}
        if on_token is not None:
            on_reset()  # the draft shown failed a check: drop it
        if state.get("retried") or time.monotonic() >= deadline:
            return {"final": None, "problem": problem}
        fix = []
        if invented:
            fix.append(
                "These figures are not in any tool result: " + ", ".join(invented)
                + ". Use only figures copied from the tool results, or say they are missing."
            )  # fmt: skip
        if stale:
            fix.append(
                "These dates have already passed: " + ", ".join(stale) + f" (today is "
                f"{today:%d/%m/%Y}). Never write them as a deadline still to meet: say what was "
                "due then and that it is overdue (\"era dovuto il …\", \"è in ritardo\")."
            )  # fmt: skip
        if timing:
            fix.append(
                "Remove market-timing language (" + "; ".join(timing) + "): never mention "
                "price movements, trends or news. Follow the plan's rules only."
            )  # fmt: skip
        return {"messages": [HumanMessage("Rewrite your answer. " + " ".join(fix))],
                "retried": True}  # fmt: skip

    def after_check(state: State) -> str:
        return END if "final" in state else "agent"

    graph = StateGraph(State)
    graph.add_node("agent", agent)
    graph.add_node("tools", ToolNode(tools, handle_tool_errors=True))
    graph.add_node("wrap_up", wrap_up)
    graph.add_node("check", check)
    graph.add_edge(START, "agent")
    graph.add_conditional_edges("agent", after_agent, ["tools", "wrap_up", "check"])
    graph.add_edge("tools", "agent")
    graph.add_edge("wrap_up", "agent")
    graph.add_conditional_edges("check", after_check, ["agent", END])

    state = graph.compile().invoke(
        {"messages": messages}, {"recursion_limit": 4 * limits.max_tool_calls + 12}
    )
    return LoopResult(
        state.get("final"), state.get("problem"), state.get("limit"), state["messages"]
    )
