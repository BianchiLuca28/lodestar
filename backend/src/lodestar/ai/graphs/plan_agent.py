"""The plan agent: "Cosa devo fare questo mese?" (design §6.3 and §6.4, ADR 0021, #170).

The ReAct loop, its budgets and its checks are shared with the chat agent (graphs/react.py).
The disclaimer is added by code to every answer shown.
"""

import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AnyMessage, HumanMessage, SystemMessage

from lodestar.ai.agent_checks import citations, plain_text
from lodestar.ai.agent_tools import PlanSources, StepLog, ToolRun, plan_tools
from lodestar.ai.graphs.react import (
    AgentLimits,
    Limit,
    ModelUnavailable,
    Problem,
    run_loop,
)

__all__ = ["AgentAnswer", "AgentLimits", "ModelUnavailable", "PlanAgent", "PROMPT_VERSION"]

PROMPT_PATH = Path(__file__).parents[1] / "prompts" / "plan_agent.md"


def _prompt() -> tuple[str, str]:
    first, _, body = PROMPT_PATH.read_text(encoding="utf-8").partition("\n")
    return first.removeprefix("version:").strip(), body.strip()


PROMPT_VERSION, PROMPT_TEMPLATE = _prompt()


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
        cancel: threading.Event | None = None,
    ) -> AgentAnswer:
        """Answer a question. `facts` are figures code already computed (the monthly digest):
        sent with the question as a tool result, so they are data and ground the answer."""
        run = ToolRun(progress=progress, log=self.log, timeout_s=self.limits.tool_timeout_s)
        if facts:
            run.outputs.append(facts)
        tools = plan_tools(sources, run)
        system = PROMPT_TEMPLATE.format(
            today=today.strftime("%d/%m/%Y"), sections=", ".join(plan_sections) or "none"
        )
        self.log({"step": "question", "question": question, "prompt": PROMPT_VERSION})
        messages: list[AnyMessage] = [
            SystemMessage(system),
            HumanMessage(_with_facts(question, facts)),
        ]
        result = run_loop(self.model, tools, run, messages, self.limits, self.log, cancel=cancel,
                          today=today)  # fmt: skip
        if result.final is None:
            return AgentAnswer("", False, result.problem, tools=run.called, limit=result.limit)
        text, rules, sections = citations(plain_text(result.final), run.outputs, set(plan_sections))
        if self.disclaimer:
            text = f"{text}\n\n{self.disclaimer}"
        return AgentAnswer(text, True, None, rules, sections, run.called, result.limit)
