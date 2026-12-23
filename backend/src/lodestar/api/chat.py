"""POST /api/chat/ask: a question to the chat agent, answered as a stream (design §6.4, #187).

The response is newline-delimited JSON, one event per line:

    {"type": "thread", "id": "…"}                       first: the thread the question is in
    {"type": "progress", "tool": "search_knowledge"}     while the agent reads
    {"type": "token", "text": "Da tre "}                 the draft, as the model writes it
    {"type": "reset"}                                    drop the draft shown so far
    {"type": "answer", "text": …, "verified": …, …}       the checked answer: it replaces the draft
    {"type": "error", "key": "error.modelUnavailable"}   when the model did not answer

A draft is unchecked: it is reset when the turn turns out to be tool calls or when the answer
fails a check, and the `answer` event always replaces it, empty when the answer was withheld.
The tools read the same code as the Piano page (`ApiSources`) and the knowledge index.

Threads (#188): a question goes into `thread_id`, or into a new thread titled by the question.
The thread's earlier turns, trimmed to `chat_agent.history_tokens`, go with it; the turn is kept
afterwards by the checkpointer (ai/conversation.py). /api/chat/threads lists, renames and deletes.
"""

import datetime as dt
import logging
import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from lodestar.adapters.agent_log import AgentLog
from lodestar.adapters.db.chat_threads_repo import ChatThread, ChatThreadRepository
from lodestar.adapters.db.transactions_repo import TransactionRepository
from lodestar.ai.conversation import Conversations, trim
from lodestar.ai.graphs.chat import ChatAgent
from lodestar.ai.graphs.react import AgentLimits, Cancelled, ModelUnavailable
from lodestar.api.ask import ApiSources, ordered_sections
from lodestar.api.instruments import Prices, Repo, Today
from lodestar.api.overview import get_config, get_ledger
from lodestar.api.planned_expenses import Planned
from lodestar.api.positions import Trades
from lodestar.api.streaming import AgentRuns, Put, agent_stream
from lodestar.config.models import AppConfig
from lodestar.domain.errors import NotFound

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/chat", tags=["chat"])


class ChatIn(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    thread_id: str | None = None  # None: a new thread


class ThreadOut(BaseModel):
    id: str
    title: str | None  # None: no question yet
    created_at: dt.datetime
    updated_at: dt.datetime  # the last question


class TurnOut(BaseModel):
    """One question and its checked answer, as the Chat page shows it."""

    question: str
    asked_at: dt.datetime
    question_id: str | None = None  # its steps in the chat log (#190); None before #190
    text: str  # "" when withheld
    verified: bool
    problem: str | None = None
    sources: list[dict[str, Any]] = []
    transactions: list[dict[str, Any]] = []
    rules: list[str] = []
    sections: list[str] = []
    ledger: list[dict[str, Any]] = []  # the ledger queries cited: filters, count (#203)
    general: bool = False
    limit: str | None = None


class PendingOut(BaseModel):
    """A question asked and not answered (#256): being answered, or interrupted (a restart, Stop,
    an error), when the page offers to ask it again."""

    question: str
    asked_at: dt.datetime
    running: bool


class ThreadDetail(ThreadOut):
    turns: list[TurnOut]
    pending: PendingOut | None = None


class RenameIn(BaseModel):
    title: str = Field(min_length=1, max_length=80)


def get_threads(request: Request) -> ChatThreadRepository:
    return ChatThreadRepository(request.app.state.engine)


def get_conversations(request: Request) -> Conversations:
    conversations: Conversations = request.app.state.conversations
    return conversations


Threads = Annotated[ChatThreadRepository, Depends(get_threads)]
Turns = Annotated[Conversations, Depends(get_conversations)]


def _thread_out(thread: ChatThread) -> ThreadOut:
    return ThreadOut(id=thread.id, title=thread.title, created_at=thread.created_at,
                     updated_at=thread.updated_at)  # fmt: skip


def _found(threads: ChatThreadRepository, thread_id: str) -> ChatThread:
    thread = threads.get(thread_id)
    if thread is None:
        raise NotFound(f"chat thread {thread_id} not found")
    return thread


class ChatEvent(BaseModel):
    """One line of the stream (documented here for the API schema)."""

    type: str  # thread · progress · token · reset · answer · error
    id: str | None = None  # thread: its id
    tool: str | None = None
    text: str | None = None
    verified: bool | None = None
    problem: str | None = None
    sources: list[dict[str, Any]] | None = None  # n, file, pages, section, text
    transactions: list[dict[str, Any]] | None = None  # id, date, amount, note
    rules: list[str] | None = None
    sections: list[str] | None = None
    tools: list[str] | None = None
    limit: str | None = None
    general: bool | None = None
    ledger: list[dict[str, Any]] | None = None  # filters, count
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
    threads: Threads,
    conversations: Turns,
) -> StreamingResponse:
    """Ask the chat agent: the thread, progress, the draft's tokens, then the checked answer."""
    state = request.app.state
    runs: AgentRuns = state.agent_runs
    now = dt.datetime.now(dt.UTC)
    if body.thread_id is None:
        thread_id = uuid.uuid4().hex
        threads.create(thread_id, now)
    else:
        thread_id = _found(threads, body.thread_id).id
    cancel = runs.start(thread_id)  # 409 while this thread is still answering (#256)
    threads.asked(thread_id, body.question, now)  # pending until the answer is stored
    thread = conversations.get(thread_id)
    budgets = config.settings.chat_agent
    limits = AgentLimits(budgets.max_tool_calls, budgets.tool_timeout_s, budgets.answer_timeout_s)
    chat_log: AgentLog = state.chat_log
    question_id = uuid.uuid4().hex[:12]
    agent = ChatAgent(state.chat_model, limits, config.settings.plan_agent.disclaimer,
                      chat_log.for_question(question_id, thread_id=thread_id))  # fmt: skip
    sources = ApiSources(config, ledger, trades, repo, prices, planned, today)

    def work(put: Put) -> None:
        try:
            answer = agent.ask(
                body.question, sources, state.knowledge.search, today,
                ordered_sections(config.plan),
                progress=lambda tool: put(_event(type="progress", tool=tool)),
                on_token=lambda text: put(_event(type="token", text=text)),
                on_reset=lambda: put(_event(type="reset")),
                history=trim(thread.messages, budgets.history_tokens),
                passages=thread.passages,
                manual=state.manual.search,
                cancel=cancel,
            )  # fmt: skip
            turn = TurnOut(question=body.question, asked_at=now, question_id=question_id,
                           text=answer.text,
                           verified=answer.verified, problem=answer.problem,
                           sources=answer.sources, transactions=answer.transactions,
                           rules=answer.rules, sections=answer.sections,
                           ledger=answer.ledger, general=answer.general,
                           limit=answer.limit)  # fmt: skip
            conversations.append(thread_id, answer.messages, answer.passages,
                                 turn.model_dump(mode="json"))  # fmt: skip
            threads.answered(thread_id)
            put(_event(type="answer", text=answer.text, verified=answer.verified,
                              problem=answer.problem, sources=answer.sources,
                              transactions=answer.transactions, rules=answer.rules,
                              sections=answer.sections, tools=answer.tools,
                              limit=answer.limit, general=answer.general,
                              ledger=answer.ledger))  # fmt: skip
        except Cancelled:  # Stop, or the page went away: the question stays, interrupted
            log.info("chat answer in thread %s stopped", thread_id)
        except ModelUnavailable:
            log.warning("the chat agent's model did not answer", exc_info=True)
            put(_event(type="error", key="error.modelUnavailable"))
        except Exception:
            log.exception("the chat agent failed")
            put(_event(type="error", key="error.agentFailed"))

    return agent_stream(work, cancel, first=_event(type="thread", id=thread_id),
                        done=lambda: runs.finish(thread_id, cancel))  # fmt: skip


@router.get("/threads")
def list_threads(threads: Threads) -> list[ThreadOut]:
    """Every conversation, the one with the latest question first."""
    return [_thread_out(t) for t in threads.list()]


@router.post("/threads", status_code=201)
def create_thread(threads: Threads) -> ThreadOut:
    """A new, empty conversation; its first question gives it its title."""
    return _thread_out(threads.create(uuid.uuid4().hex, dt.datetime.now(dt.UTC)))


@router.get("/threads/{thread_id}")
def get_thread(
    thread_id: str, request: Request, threads: Threads, conversations: Turns
) -> ThreadDetail:
    """A conversation with every question and its checked answer, oldest first."""
    found = _found(threads, thread_id)
    turns = [TurnOut.model_validate(t) for t in conversations.get(thread_id).turns]
    pending = None
    if found.pending_question is not None and found.pending_at is not None:
        runs: AgentRuns = request.app.state.agent_runs
        pending = PendingOut(question=found.pending_question, asked_at=found.pending_at,
                             running=runs.running(thread_id))  # fmt: skip
    return ThreadDetail(**_thread_out(found).model_dump(), turns=turns, pending=pending)


@router.patch("/threads/{thread_id}")
def rename_thread(thread_id: str, body: RenameIn, threads: Threads) -> ThreadOut:
    renamed = threads.rename(thread_id, " ".join(body.title.split()))
    if renamed is None:
        raise NotFound(f"chat thread {thread_id} not found")
    return _thread_out(renamed)


@router.delete("/threads/{thread_id}", status_code=204)
def delete_thread(
    thread_id: str, request: Request, threads: Threads, conversations: Turns
) -> Response:
    """The conversation and everything kept of it (its checkpoints)."""
    if not threads.delete(thread_id):
        raise NotFound(f"chat thread {thread_id} not found")
    conversations.delete(thread_id)
    request.app.state.chat_log.forget(thread_id)  # its questions do not stay in data/logs
    return Response(status_code=204)


@router.get("/threads/{thread_id}/steps/{question_id}")
def get_steps(
    thread_id: str, question_id: str, request: Request, threads: Threads
) -> list[dict[str, Any]]:
    """One answer's steps, as logged (#190): model calls, tools with their arguments, result
    sizes and latency, checks, limits. Tool results are never logged."""
    _found(threads, thread_id)
    chat_log: AgentLog = request.app.state.chat_log
    return chat_log.steps(thread_id, question_id)
