"""POST /api/chat/ask: a question to the chat agent, answered as a stream (design §6.4, #187).

The response is newline-delimited JSON, one event per line:

    {"type": "progress", "tool": "search_knowledge"}     while the agent reads
    {"type": "token", "text": "Da tre "}                 the draft, as the model writes it
    {"type": "reset"}                                    drop the draft shown so far
    {"type": "answer", "text": …, "verified": …, …}       the checked answer: it replaces the draft
    {"type": "error", "key": "error.modelUnavailable"}   when the model did not answer

A draft is unchecked: it is reset when the turn turns out to be tool calls or when the answer
fails a check, and the `answer` event always replaces it, empty when the answer was withheld.
The tools read the same code as the Piano page (`ApiSources`) and the knowledge index.
"""

import logging
import queue
import threading
import uuid
from collections.abc import Iterator
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from lodestar.adapters.agent_log import AgentLog
from lodestar.adapters.db.transactions_repo import TransactionRepository
from lodestar.ai.graphs.chat import ChatAgent
from lodestar.ai.graphs.react import AgentLimits, ModelUnavailable
from lodestar.api.ask import ApiSources, ordered_sections
from lodestar.api.instruments import Prices, Repo, Today
from lodestar.api.overview import get_config, get_ledger
from lodestar.api.planned_expenses import Planned
from lodestar.api.positions import Trades
from lodestar.config.models import AppConfig

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/chat", tags=["chat"])


class ChatIn(BaseModel):
    question: str = Field(min_length=1, max_length=1000)


class ChatEvent(BaseModel):
    """One line of the stream (documented here for the API schema)."""

    type: str  # progress · token · reset · answer · error
    tool: str | None = None
    text: str | None = None
    verified: bool | None = None
    problem: str | None = None
    sources: list[dict[str, Any]] | None = None  # n, file, pages, section
    transactions: list[dict[str, Any]] | None = None  # id, date, amount, note
    rules: list[str] | None = None
    sections: list[str] | None = None
    tools: list[str] | None = None
    limit: str | None = None
    general: bool | None = None
    key: str | None = None


def _event(**fields: Any) -> bytes:
    return (ChatEvent(**fields).model_dump_json(exclude_none=True) + "\n").encode()


@router.post(
    "/ask",
    response_class=StreamingResponse,
    responses={200: {"content": {"application/x-ndjson": {}}, "model": ChatEvent}},
)
def ask_chat(
    body: ChatIn,
    request: Request,
    config: Annotated[AppConfig, Depends(get_config)],
    ledger: Annotated[TransactionRepository, Depends(get_ledger)],
    trades: Trades,
    repo: Repo,
    prices: Prices,
    planned: Planned,
    today: Today,
) -> StreamingResponse:
    """Ask the chat agent: progress, the draft's tokens, then the checked answer."""
    state = request.app.state
    budgets = config.settings.chat_agent
    limits = AgentLimits(budgets.max_tool_calls, budgets.tool_timeout_s, budgets.answer_timeout_s)
    chat_log: AgentLog = state.chat_log
    agent = ChatAgent(state.chat_model, limits, config.settings.plan_agent.disclaimer,
                      chat_log.for_question(uuid.uuid4().hex[:12]))  # fmt: skip
    sources = ApiSources(config, ledger, trades, repo, prices, planned, today)
    events: queue.Queue[bytes | None] = queue.Queue()

    def work() -> None:
        try:
            answer = agent.ask(
                body.question, sources, state.knowledge.search, today,
                ordered_sections(config.plan),
                progress=lambda tool: events.put(_event(type="progress", tool=tool)),
                on_token=lambda text: events.put(_event(type="token", text=text)),
                on_reset=lambda: events.put(_event(type="reset")),
            )  # fmt: skip
            events.put(_event(type="answer", text=answer.text, verified=answer.verified,
                              problem=answer.problem, sources=answer.sources,
                              transactions=answer.transactions, rules=answer.rules,
                              sections=answer.sections, tools=answer.tools,
                              limit=answer.limit, general=answer.general))  # fmt: skip
        except ModelUnavailable:
            log.warning("the chat agent's model did not answer", exc_info=True)
            events.put(_event(type="error", key="error.modelUnavailable"))
        except Exception:
            log.exception("the chat agent failed")
            events.put(_event(type="error", key="error.agentFailed"))
        finally:
            events.put(None)

    def stream() -> Iterator[bytes]:
        threading.Thread(target=work, name="chat-agent", daemon=True).start()
        while (item := events.get()) is not None:
            yield item

    return StreamingResponse(stream(), media_type="application/x-ndjson")
