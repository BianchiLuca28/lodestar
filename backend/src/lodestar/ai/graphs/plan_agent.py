"""The plan agent: "Cosa devo fare questo mese?" (design §6.3 and §6.4, ADR 0021, #170).

A hand-written ReAct loop:

    agent ──tool calls──▶ tools ──▶ agent          (ToolNode; errors come back as tool messages)
      │  └─over budget──▶ wrap_up ──▶ agent        (no more tools: answer with what you have)
      └──answer──▶ check ──fix once──▶ agent
                     └──▶ END

Budgets (guideline 3): at most `max_tool_calls` tool calls and `answer_timeout_s` per answer;
each tool call has its own timeout (agent_tools). Checks in code (guidelines 4 and 5): every
figure must come from a tool result and no market-timing language is allowed; a failing answer
is sent back once with what to fix, and a second failure is never shown (invariants 2 and 3).
The disclaimer is added by code to every answer shown.
"""

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Annotated, Any, Literal, TypedDict

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    AnyMessage,
    HumanMessage,
    RemoveMessage,
    SystemMessage,
    ToolMessage,
)
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode

from lodestar.ai.agent_checks import citations, market_timing, plain_text, ungrounded
from lodestar.ai.agent_tools import PlanSources, StepLog, ToolRun, plan_tools

PROMPT_PATH = Path(__file__).parents[1] / "prompts" / "plan_agent.md"


def _prompt() -> tuple[str, str]:
    first, _, body = PROMPT_PATH.read_text(encoding="utf-8").partition("\n")
    return first.removeprefix("version:").strip(), body.strip()


PROMPT_VERSION, PROMPT_TEMPLATE = _prompt()

Limit = Literal["tool_calls", "time"]
Problem = Literal["ungrounded", "market_timing", "context"]


class ModelUnavailable(Exception):
    """The chat model did not answer (server down, timeout, no tool calling)."""


@dataclass(frozen=True)
class AgentLimits:
    max_tool_calls: int = 8
    tool_timeout_s: float = 15.0
    answer_timeout_s: float = 180.0


@dataclass(frozen=True)
class AgentAnswer:
    text: str  # with the disclaimer; "" when the answer could not be verified
    verified: bool
    problem: Problem | None = None  # why an answer was withheld
    rules: list[str] = field(default_factory=list)  # rule kinds cited, as tools returned them
    sections: list[str] = field(default_factory=list)  # plan sections cited
    tools: list[str] = field(default_factory=list)  # tools called, in order
    limit: Limit | None = None  # the budget that cut the work short
    prompt_version: str = PROMPT_VERSION


class State(TypedDict, total=False):
    messages: Annotated[list[AnyMessage], add_messages]
    limit: Limit | None
    retried: bool
    problem: Problem | None
    final: str | None


def _text(message: AnyMessage) -> str:
    content = message.content
    if isinstance(content, str):
        return content
    return "".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in content)


def _with_facts(question: str, facts: str | None) -> str:
    if not facts:
        return question
    return f'{question}\n\n<tool_result name="monthly_digest">\n{facts}\n</tool_result>'


class PlanAgent:
    def __init__(
        self,
        model: BaseChatModel,
        limits: AgentLimits | None = None,
        disclaimer: str = "",
        log: StepLog = lambda step: None,
    ) -> None:
        self.model = model
        self.limits = limits or AgentLimits()
        self.disclaimer = disclaimer
        self.log = log

    def ask(
        self,
        question: str,
        sources: PlanSources,
        today: date,
        plan_sections: Sequence[str],
        progress: Callable[[str], None] = lambda name: None,
        facts: str | None = None,
    ) -> AgentAnswer:
        """Answer a question. `facts` are figures code already computed (the monthly digest):
        sent with the question as a tool result, so they are data and ground the answer."""
        run = ToolRun(progress=progress, log=self.log, timeout_s=self.limits.tool_timeout_s)
        if facts:
            run.outputs.append(facts)
        tools = plan_tools(sources, run)
        deadline = time.monotonic() + self.limits.answer_timeout_s
        try:
            bound = self.model.bind_tools(tools)
        except Exception as exc:  # a model without tool calling cannot run the agent
            raise ModelUnavailable(f"{type(exc).__name__}: {exc}") from exc

        def call(model: Any, messages: list[AnyMessage]) -> AIMessage:
            started = time.monotonic()
            try:
                reply: AIMessage = model.invoke(messages)
            except Exception as exc:
                self.log({"step": "model", "error": type(exc).__name__,
                          "ms": round((time.monotonic() - started) * 1000)})  # fmt: skip
                raise ModelUnavailable(f"{type(exc).__name__}: {exc}") from exc
            usage = getattr(reply, "usage_metadata", None) or {}
            self.log({"step": "model", "tool_calls": [c["name"] for c in reply.tool_calls],
                      "chars": len(_text(reply)), "tokens": usage.get("total_tokens"),
                      "finish": reply.response_metadata.get("finish_reason"),
                      "ms": round((time.monotonic() - started) * 1000)})  # fmt: skip
            return reply

        def agent(state: State) -> dict[str, Any]:
            # After a budget is hit the model gets no tools: it can only answer.
            model = self.model if state.get("limit") else bound
            return {"messages": [call(model, state["messages"])]}

        def tools_done(state: State) -> int:
            return sum(isinstance(m, ToolMessage) for m in state["messages"])

        def after_agent(state: State) -> str:
            last = state["messages"][-1]
            assert isinstance(last, AIMessage)
            if not last.tool_calls:
                return "check"
            if state.get("limit"):  # asked to answer, called a tool anyway
                return "check"
            over = tools_done(state) + len(last.tool_calls) > self.limits.max_tool_calls
            if over or time.monotonic() >= deadline:
                return "wrap_up"
            return "tools"

        def wrap_up(state: State) -> dict[str, Any]:
            last = state["messages"][-1]
            assert isinstance(last, AIMessage)
            limit: Limit = "time" if time.monotonic() >= deadline else "tool_calls"
            wanted = ", ".join(c["name"] for c in last.tool_calls)
            self.log({"step": "limit", "limit": limit, "unrun": wanted})
            note = (
                f"Limit reached ({'time' if limit == 'time' else 'tool calls'}): no more tools. "
                f"Answer now with what the tool results above give you, and say plainly what "
                f"is missing because these were not read: {wanted}."
            )
            removed = [RemoveMessage(id=last.id)] if last.id else []
            return {"messages": [*removed, HumanMessage(note)], "limit": limit}

        def check(state: State) -> dict[str, Any]:
            last = state["messages"][-1]
            text = _text(last).strip()
            if not text:  # nothing to show (e.g. still asking for tools after the limit)
                # Cut off by the model's context window (Ollama's default is small).
                cut = last.response_metadata.get("finish_reason") == "length"
                self.log({"step": "check", "empty": True, "context_full": cut})
                return {"final": None, "problem": "context" if cut else None}
            invented = ungrounded(text, run.outputs)
            timing = market_timing(text)
            problem: Problem | None = (
                "ungrounded" if invented else "market_timing" if timing else None
            )
            self.log({"step": "check", "ungrounded": invented, "market_timing": timing})
            if problem is None:
                return {"final": text, "problem": None}
            if state.get("retried") or time.monotonic() >= deadline:
                return {"final": None, "problem": problem}
            fix = []
            if invented:
                fix.append(
                    "These figures are not in any tool result: " + ", ".join(invented)
                    + ". Use only figures copied from the tool results, or say they are missing."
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

        system = PROMPT_TEMPLATE.format(
            today=today.strftime("%d/%m/%Y"), sections=", ".join(plan_sections) or "none"
        )
        self.log({"step": "question", "question": question, "prompt": PROMPT_VERSION})
        state = graph.compile().invoke(
            {"messages": [SystemMessage(system), HumanMessage(_with_facts(question, facts))]},
            {"recursion_limit": 4 * self.limits.max_tool_calls + 12},
        )
        final = state.get("final")
        if final is None:
            return AgentAnswer("", False, state.get("problem"), tools=run.called,
                               limit=state.get("limit"))  # fmt: skip
        text, rules, sections = citations(plain_text(final), run.outputs, set(plan_sections))
        if self.disclaimer:
            text = f"{text}\n\n{self.disclaimer}"
        return AgentAnswer(text, True, None, rules, sections, run.called, state.get("limit"))
