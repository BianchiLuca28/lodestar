"""The chat agent: any question about the ledger, the plan, the portfolio or the course material
(design §6.4, ADR 0021, #187).

The ReAct loop, its budgets and its checks are the plan agent's (graphs/react.py); the tools are
the plan agent's seven plus search_knowledge. The answer is streamed as a draft (on_token,
on_reset) and given whole once checked: citations resolved in code (chat_citations), an answer
citing nothing labelled as general knowledge, and the disclaimer added when it used the user's
data or the course. No web search (ADR 0031): nothing leaves the PC.
"""

import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, SystemMessage

from lodestar.ai.agent_checks import plain_text
from lodestar.ai.agent_tools import (
    KnowledgeSearch,
    PlanSources,
    StepLog,
    ToolRun,
    knowledge_tool,
    manual_tool,
    plan_tools,
)
from lodestar.ai.chat_citations import GENERAL_LABEL, chat_citations
from lodestar.ai.conversation import complete_steps, tool_outputs
from lodestar.ai.graphs.react import AgentLimits, Limit, Problem, run_loop

PROMPT_PATH = Path(__file__).parents[1] / "prompts" / "chat.md"


def _prompt() -> tuple[str, str]:
    first, _, body = PROMPT_PATH.read_text(encoding="utf-8").partition("\n")
    return first.removeprefix("version:").strip(), body.strip()


PROMPT_VERSION, PROMPT_TEMPLATE = _prompt()


@dataclass(frozen=True)
class ChatAnswer:
    text: str  # as shown, label and disclaimer included; "" when withheld
    verified: bool
    problem: Problem | None = None  # why an answer was withheld
    # passages cited: n, file, pages, section, text, source ("knowledge" or "manual")
    sources: list[dict[str, Any]] = field(default_factory=list)
    transactions: list[dict[str, Any]] = field(default_factory=list)  # ledger rows cited
    rules: list[str] = field(default_factory=list)
    sections: list[str] = field(default_factory=list)
    tools: list[str] = field(default_factory=list)  # tools called, in order
    limit: Limit | None = None
    general: bool = False  # cites nothing: general knowledge, labelled
    prompt_version: str = PROMPT_VERSION
    # What the thread keeps of this turn for the model (#188): the question, the tool calls with
    # their results, the final answer as written; nothing when withheld.
    messages: list[AnyMessage] = field(default_factory=list)
    passages: dict[str, Any] = field(default_factory=dict)  # every passage read in the thread
    ledger: list[dict[str, Any]] = field(default_factory=list)  # ledger queries cited (#203)


class ChatAgent:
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
        search: KnowledgeSearch,
        today: date,
        plan_sections: Sequence[str],
        progress: Callable[[str], None] = lambda name: None,
        on_token: Callable[[str], None] | None = None,
        on_reset: Callable[[], None] = lambda: None,
        history: Sequence[AnyMessage] = (),
        passages: Mapping[str, Any] | None = None,
        manual: KnowledgeSearch | None = None,
        cancel: threading.Event | None = None,
    ) -> ChatAnswer:
        """Answer a question; `history` is the thread's earlier turns, already trimmed, and
        `passages` the course passages read in it, so their ids go on and still resolve."""
        run = ToolRun(progress=progress, log=self.log, timeout_s=self.limits.tool_timeout_s)
        run.passages.update(passages or {})
        run.outputs.extend(tool_outputs(history))  # earlier results still in view ground too
        tools = [*plan_tools(sources, run), knowledge_tool(search, run)]
        if manual is not None:  # the app's own manual (#194)
            tools.append(manual_tool(manual, run))
        system = PROMPT_TEMPLATE.format(
            today=today.strftime("%d/%m/%Y"), sections=", ".join(plan_sections) or "none"
        )
        started = time.monotonic()
        self.log({"step": "question", "question": question, "prompt": PROMPT_VERSION})

        def answered(verified: bool, problem: str | None) -> None:
            self.log({"step": "answer", "verified": verified, "problem": problem,
                      "ms": round((time.monotonic() - started) * 1000)})  # fmt: skip

        asked = HumanMessage(question)
        messages: list[AnyMessage] = [SystemMessage(system), *history, asked]
        result = run_loop(
            self.model,
            tools,
            run,
            messages,
            self.limits,
            self.log,
            on_token,
            on_reset,
            cancel,
            today=today,
        )
        if result.final is None:
            answered(False, result.problem)
            return ChatAnswer("", False, result.problem, tools=run.called, limit=result.limit,
                              passages=dict(run.passages))  # fmt: skip
        new = result.messages[len(messages) :]
        kept = [asked, *complete_steps(new), AIMessage(result.final)]
        cited = chat_citations(
            plain_text(result.final), run.outputs, run.passages, set(plan_sections)
        )
        # General knowledge: nothing of the user's was read, and nothing earlier is cited (#203).
        # A search that found nothing read nothing (#212).
        read = list(run.called)
        for name in run.empty:
            read.remove(name)
        general = cited.general and not read
        text = f"{GENERAL_LABEL}\n\n{cited.text}" if general else cited.text
        # The disclaimer goes with what used the user's data or the course; an answer about the
        # app alone, from the manual, gives no financial indication (#194).
        if self.disclaimer and set(read) - {"search_manual"}:
            text = f"{text}\n\n{self.disclaimer}"
        answered(True, None)
        return ChatAnswer(
            text, True, None, cited.sources, cited.transactions, cited.rules, cited.sections,
            run.called, result.limit, general, PROMPT_VERSION, kept, dict(run.passages),
            cited.ledger,
        )  # fmt: skip
