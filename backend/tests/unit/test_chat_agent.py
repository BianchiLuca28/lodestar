"""The chat agent (#187): plan tools plus search_knowledge, cited, checked, streamed."""

import json
import re
import threading
from collections.abc import Iterator
from datetime import date
from typing import Any

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage, ToolMessage

from lodestar.ai.agent_tools import LedgerQuery
from lodestar.ai.chat_citations import GENERAL_LABEL
from lodestar.ai.graphs.chat import ChatAgent
from lodestar.ai.graphs.react import AgentLimits, Cancelled, ModelUnavailable
from lodestar.domain.knowledge import Passage

TODAY = date(2026, 12, 10)
DISCLAIMER = "Non è una consulenza finanziaria personalizzata."
PLAN = "# Piano\n\n## 2 Fondo emergenza\n\nSei mesi di spese.\n"


class Scripted(GenericFakeChatModel):
    """Replies with the scripted messages in order; streams them in words and tool-call chunks,
    as ChatOpenAI does, unless `streams` is False."""

    seen: list[list[BaseMessage]] = []
    bound: list[str] = []
    streams: bool = True

    def bind_tools(self, tools: Any, **kwargs: Any) -> Any:
        self.bound = [t.name for t in tools]
        return self

    def invoke(self, input: Any, *args: Any, **kwargs: Any) -> Any:  # noqa: A002
        self.seen.append(list(input))
        return next(self.messages)

    def stream(self, input: Any, *args: Any, **kwargs: Any) -> Iterator[Any]:  # noqa: A002
        if not self.streams:
            raise NotImplementedError("no streaming with tools")
        self.seen.append(list(input))
        message: AIMessage = next(self.messages)
        for word in re.findall(r"\S+\s*", str(message.content)):
            yield AIMessageChunk(content=word)
        chunks = [{"name": c["name"], "args": json.dumps(c["args"]), "id": c["id"], "index": i}
                  for i, c in enumerate(message.tool_calls)]  # fmt: skip
        yield AIMessageChunk(content="", tool_call_chunks=chunks)


def scripted(*replies: AIMessage, streams: bool = True) -> Scripted:
    return Scripted(messages=iter(replies), seen=[], streams=streams)


def calls(*names: str, args: dict[str, Any] | None = None, text: str = "") -> AIMessage:
    return AIMessage(text, tool_calls=[{"name": n, "args": args or {}, "id": f"c{i}-{n}"}
                                       for i, n in enumerate(names)])  # fmt: skip


class Sources:
    plan = PLAN

    def rule_status(self) -> Any:
        return {"rules": [{"kind": "emergency_fund", "status": "ok", "plan_section": ["2"],
                           "figures": {"months": "6.2"}}]}  # fmt: skip

    def next_p3_order(self) -> Any:
        return {}

    def ledger(self, query: LedgerQuery) -> Any:
        row = {"id": 41, "date": "2026-11-03", "amount": "12.50", "note": "Pizza"}
        return {"count": 1, "totals": {"expense": "12.50"}, "rows": [row]}

    def portfolio(self) -> Any:
        raise RuntimeError("database locked")

    def planned_expenses(self) -> Any:
        return []

    def instruments(self, query: str) -> Any:
        return []


def search(query: str, k: int) -> list[Passage]:
    return [Passage("corso.pdf", 2, 2, "2. Il fondo emergenza",
                    "Il fondo copre da tre a sei mensilità di spese essenziali.")][:k]  # fmt: skip


class Stream:
    def __init__(self) -> None:
        self.events: list[tuple[str, str]] = []

    def token(self, piece: str) -> None:
        self.events.append(("token", piece))

    def reset(self) -> None:
        self.events.append(("reset", ""))

    def progress(self, tool: str) -> None:
        self.events.append(("progress", tool))

    def shown(self) -> str:
        """The draft text on screen at the end: tokens since the last reset."""
        text = ""
        for kind, value in self.events:
            text = "" if kind == "reset" else text + value if kind == "token" else text
        return text


def ask(model: Scripted, stream: Stream | None = None, steps: list[Any] | None = None,
        **limits: Any) -> Any:  # fmt: skip
    agent = ChatAgent(model, AgentLimits(**limits), DISCLAIMER,
                      steps.append if steps is not None else (lambda s: None))  # fmt: skip
    s = stream or Stream()
    return agent.ask("Quanto deve essere grande il fondo emergenza?", Sources(), search, TODAY,
                     ["2"], progress=s.progress, on_token=s.token, on_reset=s.reset)  # fmt: skip


def test_the_tools_are_the_plan_tools_plus_search_knowledge() -> None:
    model = scripted(AIMessage("Ciao!"))
    ask(model)
    assert model.bound == [
        "get_rule_status", "get_next_p3_order", "query_ledger", "get_portfolio",
        "get_planned_expenses", "read_plan_section", "search_instruments", "search_knowledge",
    ]  # fmt: skip


def test_a_course_answer_is_streamed_then_given_with_its_numbered_sources() -> None:
    draft = "Da tre a sei mensilità di spese essenziali [fonte: K1]."
    model = scripted(calls("search_knowledge", args={"query": "fondo emergenza"}),
                     AIMessage(draft))  # fmt: skip
    stream = Stream()

    answer = ask(model, stream)

    assert answer.verified and answer.tools == ["search_knowledge"]
    assert answer.text == f"Da tre a sei mensilità di spese essenziali [1].\n\n{DISCLAIMER}"
    assert answer.sources == [{"n": 1, "file": "corso.pdf", "pages": "2",
                               "section": "2. Il fondo emergenza",
                               "text": search("", 1)[0].text, "source": "knowledge"}]  # fmt: skip
    assert ("progress", "search_knowledge") in stream.events
    assert stream.shown() == draft  # the raw draft streamed; the final answer replaces it
    assert not answer.general


def test_a_ledger_row_cited_comes_back_with_its_date() -> None:
    model = scripted(calls("query_ledger", args={"text": "pizza"}),
                     AIMessage("Hai speso 12,50 € [movimento: 41]."))  # fmt: skip
    answer = ask(model)
    assert answer.text.startswith("Hai speso 12,50 €.")
    assert answer.transactions == [{"id": 41, "date": "2026-11-03", "amount": "12.50",
                                    "note": "Pizza"}]  # fmt: skip


def test_an_invented_figure_resets_the_draft_and_the_rewrite_is_given() -> None:
    model = scripted(calls("search_knowledge", args={"query": "fondo"}),
                     AIMessage("Servono 9.000 € [fonte: K1]."),
                     AIMessage("Da tre a sei mensilità [fonte: K1]."))  # fmt: skip
    stream = Stream()

    answer = ask(model, stream)

    assert answer.verified and answer.text.startswith("Da tre a sei mensilità [1].")
    assert ("reset", "") in stream.events
    assert stream.shown() == "Da tre a sei mensilità [fonte: K1]."
    assert "9.000" in str(model.seen[-1][-1].content)  # told what to fix


def test_market_timing_twice_is_withheld_and_nothing_stays_on_screen() -> None:
    timing = AIMessage("Aspetta che il mercato scenda prima di comprare.")
    model = scripted(timing, timing)
    stream = Stream()

    answer = ask(model, stream)

    assert (answer.verified, answer.problem, answer.text) == (False, "market_timing", "")
    assert stream.shown() == ""


def test_the_tool_call_budget_stops_the_tools_and_says_what_is_missing() -> None:
    model = scripted(calls("get_rule_status", "query_ledger"), AIMessage("Il piano dice [§2]."))
    answer = ask(model, max_tool_calls=1)
    assert answer.limit == "tool_calls" and answer.verified
    assert "Limit reached" in str(model.seen[-1][-1].content)


def test_a_tool_error_comes_back_to_the_model_which_answers_anyway() -> None:
    model = scripted(calls("get_portfolio"), AIMessage("Non riesco a leggere il portafoglio."))
    answer = ask(model)
    assert answer.verified
    [error] = [m for m in model.seen[-1] if isinstance(m, ToolMessage)]
    assert "database locked" in str(error.content)


def test_an_answer_without_sources_is_labelled_general_knowledge_without_disclaimer() -> None:
    answer = ask(scripted(AIMessage("In generale, la duration misura il rischio di tasso.")))
    assert answer.general and answer.text == (
        f"{GENERAL_LABEL}\n\nIn generale, la duration misura il rischio di tasso."
    )


def test_text_before_a_tool_call_is_a_draft_that_is_reset() -> None:
    model = scripted(calls("search_knowledge", args={"query": "fondo"}, text="Controllo... "),
                     AIMessage("Sei mensilità [fonte: K1]."))  # fmt: skip
    stream = Stream()
    ask(model, stream)
    assert stream.events.index(("reset", "")) < stream.events.index(
        ("progress", "search_knowledge")
    )
    assert stream.shown() == "Sei mensilità [fonte: K1]."


def test_a_model_that_cannot_stream_with_tools_still_answers_without_tokens() -> None:
    model = scripted(calls("search_knowledge", args={"query": "fondo"}),
                     AIMessage("Sei mensilità [fonte: K1]."), streams=False)  # fmt: skip
    stream = Stream()
    answer = ask(model, stream)
    assert answer.verified and answer.sources
    assert not [e for e in stream.events if e[0] == "token"]


def test_a_model_that_is_down_is_reported() -> None:
    class Down(Scripted):
        def stream(self, input: Any, *args: Any, **kwargs: Any) -> Iterator[Any]:  # noqa: A002
            raise ConnectionError("refused")

        def invoke(self, input: Any, *args: Any, **kwargs: Any) -> Any:  # noqa: A002
            raise ConnectionError("refused")

    with pytest.raises(ModelUnavailable):
        ask(Down(messages=iter([])))


def test_the_question_and_every_step_are_logged() -> None:
    steps: list[Any] = []
    ask(scripted(calls("search_knowledge", args={"query": "fondo"}),
                 AIMessage("Sei mensilità [fonte: K1].")), steps=steps)  # fmt: skip
    assert steps[0] == {"step": "question", "question": "Quanto deve essere grande il fondo "
                        "emergenza?", "prompt": "chat-v4"}  # fmt: skip
    assert [s["step"] for s in steps[1:]] == ["model", "tool", "model", "check", "answer"]


def ask_in_thread(model: Scripted, question: str, history: Any = (), passages: Any = None) -> Any:
    agent = ChatAgent(model, AgentLimits(), DISCLAIMER)
    return agent.ask(question, Sources(), search, TODAY, ["2"], history=history,
                     passages=passages)  # fmt: skip


def test_a_turn_keeps_the_question_the_tool_steps_and_the_final_answer_only() -> None:
    model = scripted(calls("search_knowledge", args={"query": "fondo"}),
                     AIMessage("Servono 9.000 € [fonte: K1]."),
                     AIMessage("Sei mensilità [fonte: K1]."))  # fmt: skip
    answer = ask_in_thread(model, "Quanto è grande il fondo?")
    kinds = [(type(m).__name__, str(m.content)[:12]) for m in answer.messages]
    assert kinds == [("HumanMessage", "Quanto è gra"), ("AIMessage", ""),
                     ("ToolMessage", "<tool_result"), ("AIMessage", "Sei mensilit")]  # fmt: skip
    assert list(answer.passages) == ["K1"]


def test_a_follow_up_sees_the_earlier_turn_and_its_passages_keep_their_ids() -> None:
    first_model = scripted(calls("search_knowledge", args={"query": "fondo"}),
                           AIMessage("Sei mensilità [fonte: K1]."))  # fmt: skip
    first = ask_in_thread(first_model, "Il fondo?")
    reply = "Su un conto deposito [fonte: K2], sei mesi [fonte: K1]."
    model = scripted(calls("search_knowledge", args={"query": "conto"}), AIMessage(reply))

    second = ask_in_thread(model, "E dove lo tengo?", first.messages, first.passages)

    sent = [str(m.content) for m in model.seen[0]]
    assert "Il fondo?" in sent and "Sei mensilità [fonte: K1]." in sent
    assert '"id": "K2"' in str(model.seen[-1][-1].content)  # ids go on across the thread
    assert [s["n"] for s in second.sources] == [1, 2] and list(second.passages) == ["K1", "K2"]


def test_figures_and_rows_read_in_an_earlier_turn_ground_a_follow_up() -> None:
    first = ask_in_thread(scripted(calls("query_ledger", args={"text": "pizza"}),
                                   AIMessage("12,50 € [movimento: 41].")), "Pizza?")  # fmt: skip
    second = ask_in_thread(scripted(AIMessage("Erano 12,50 € [movimento: 41].")),
                           "Quanto era?", first.messages, first.passages)  # fmt: skip
    assert second.verified and second.transactions[0]["id"] == 41


def test_a_withheld_answer_keeps_nothing_for_the_model() -> None:
    timing = "Aspetta che il mercato scenda prima di comprare."
    answer = ask_in_thread(scripted(AIMessage(timing), AIMessage(timing)), "Compro?")
    assert not answer.verified and answer.messages == []


def test_a_total_from_the_ledger_is_cited_as_its_query_and_is_not_general_knowledge() -> None:
    model = scripted(calls("query_ledger", args={"date_from": "2026-11-01"}),
                     AIMessage("A novembre hai speso 12,50 € [totale: 12.50]."))  # fmt: skip
    answer = ask(model)
    assert answer.verified and not answer.general
    assert answer.text.startswith("A novembre hai speso 12,50 €.")
    assert answer.text.endswith(DISCLAIMER)
    assert answer.ledger == [{"filters": {}, "count": 1}]


def test_an_answer_after_reading_data_is_never_labelled_general_knowledge() -> None:
    model = scripted(calls("get_rule_status"), AIMessage("Il fondo emergenza è a posto."))
    answer = ask(model)
    assert not answer.general and GENERAL_LABEL not in answer.text


def test_an_answer_from_the_manual_alone_is_cited_with_no_financial_disclaimer() -> None:
    """#194: how to use the app is not financial advice; the manual is its own tool."""

    def manual(query: str, k: int) -> list[Passage]:
        return [Passage("pages/inbox.md", None, None, "Inbox › «Approva tutte»",
                        "Approva le bozze complete; lascia i possibili duplicati.")]  # fmt: skip

    model = scripted(calls("search_manual", args={"query": "approva tutte"}),
                     AIMessage("Lascia fuori i possibili duplicati [fonte: M1]."))  # fmt: skip
    agent = ChatAgent(model, AgentLimits(), DISCLAIMER)
    answer = agent.ask("Perché Approva tutte non approva tutto?", Sources(), search, TODAY, ["2"],
                       manual=manual)  # fmt: skip
    assert "search_manual" in model.bound
    assert answer.text == "Lascia fuori i possibili duplicati [1]."
    assert answer.sources[0]["source"] == "manual" and not answer.general


def nothing(query: str, k: int) -> list[Passage]:
    return []


def test_a_search_that_found_nothing_is_not_a_source_so_the_answer_is_labelled() -> None:
    """#212: the manual not indexed yet; whatever the model writes is its general knowledge."""
    model = scripted(calls("search_manual", args={"query": "filtrare movimenti"}),
                     AIMessage("Apri Movimenti e premi l'imbuto."))  # fmt: skip
    agent = ChatAgent(model, AgentLimits(), DISCLAIMER)
    answer = agent.ask("Come filtro i movimenti?", Sources(), nothing, TODAY, ["2"],
                       manual=nothing)  # fmt: skip
    assert answer.general and answer.text == (
        f"{GENERAL_LABEL}\n\nApri Movimenti e premi l'imbuto."
    )  # labelled, and no disclaimer: nothing of the user's was read
    [note] = [m for m in model.seen[-1] if isinstance(m, ToolMessage)]
    assert "ask again in a minute" in str(note.content)


def test_an_empty_search_next_to_a_tool_that_read_data_leaves_the_answer_unlabelled() -> None:
    model = scripted(calls("search_knowledge", args={"query": "fondo"}),
                     calls("get_rule_status"),
                     AIMessage("Il fondo è in regola."))  # fmt: skip
    agent = ChatAgent(model, AgentLimits(), DISCLAIMER)
    answer = agent.ask("Il fondo va bene?", Sources(), nothing, TODAY, ["2"])
    assert not answer.general and answer.text.endswith(DISCLAIMER)


# Stopping an answer (#256)


def test_a_cancel_mid_stream_stops_the_answer_and_keeps_nothing() -> None:
    cancel = threading.Event()
    stream = Stream()

    def token(piece: str) -> None:
        stream.token(piece)
        if len(stream.events) == 2:
            cancel.set()  # Stop pressed while the answer is being written

    model = scripted(AIMessage("Da tre a sei mensilità di spese essenziali, come dice il corso."))
    agent = ChatAgent(model, AgentLimits(), DISCLAIMER, lambda s: None)
    with pytest.raises(Cancelled):
        agent.ask("Quanto?", Sources(), search, TODAY, ["2"], on_token=token, cancel=cancel)
    assert len([e for e in stream.events if e[0] == "token"]) == 2  # no chunk after the stop


def test_a_cancel_before_the_tools_run_runs_none() -> None:
    cancel = threading.Event()
    ran: list[str] = []

    def progress(tool: str) -> None:
        ran.append(tool)

    def token(piece: str) -> None:
        cancel.set()  # pressed while the model is asking for tools

    model = scripted(calls("search_knowledge", args={"query": "x"}, text="Cerco "),
                     AIMessage("Mai."))  # fmt: skip
    agent = ChatAgent(model, AgentLimits(), DISCLAIMER, lambda s: None)
    with pytest.raises(Cancelled):
        agent.ask("Quanto?", Sources(), search, TODAY, ["2"], progress=progress,
                  on_token=token, cancel=cancel)  # fmt: skip
    assert ran == []
    assert len(model.seen) == 1  # the model is not called again


def test_a_cancel_set_before_the_start_calls_no_model() -> None:
    cancel = threading.Event()
    cancel.set()
    model = scripted(AIMessage("Mai."))
    agent = ChatAgent(model, AgentLimits(), DISCLAIMER, lambda s: None)
    with pytest.raises(Cancelled):
        agent.ask("Quanto?", Sources(), search, TODAY, ["2"], cancel=cancel)
    assert model.seen == []


# Deadline and fallback (#262)


def test_the_deadline_is_checked_inside_the_stream(monkeypatch: pytest.MonkeyPatch) -> None:
    import time

    from lodestar.ai.graphs import react

    monkeypatch.setattr(react, "WRAP_UP_GRACE_S", 0.0)

    class Slow(Scripted):
        def stream(self, input: Any, *args: Any, **kwargs: Any) -> Iterator[Any]:  # noqa: A002
            for i in range(200):
                time.sleep(0.01)
                yield AIMessageChunk(content=f"parola{i} ")

    stream = Stream()
    steps: list[Any] = []
    started = time.monotonic()
    with pytest.raises(ModelUnavailable, match="time"):
        ask(Slow(messages=iter([])), stream, steps, answer_timeout_s=0.1)
    assert time.monotonic() - started < 1.0  # not the 2 s the whole stream would take
    assert len([e for e in stream.events if e[0] == "token"]) < 50
    assert {"step": "limit", "limit": "time", "unrun": ""} in steps


def test_no_plain_call_after_the_stream_could_not_connect() -> None:
    import httpx
    import openai

    class Unreachable(Scripted):
        invoked: int = 0

        def stream(self, input: Any, *args: Any, **kwargs: Any) -> Iterator[Any]:  # noqa: A002
            raise openai.APIConnectionError(request=httpx.Request("POST", "http://ollama.test"))

        def invoke(self, input: Any, *args: Any, **kwargs: Any) -> Any:  # noqa: A002
            self.invoked += 1
            return AIMessage("Mai.")

    model = Unreachable(messages=iter([]))
    with pytest.raises(ModelUnavailable):
        ask(model)
    assert model.invoked == 0


def test_a_figure_from_the_question_is_not_ungrounded() -> None:
    """Repeating the user's own number is copying their words, not inventing (#263)."""
    model = scripted(AIMessage("Anche se è crollato del 13%, non vendere: segui il piano."))
    agent = ChatAgent(model, AgentLimits(), DISCLAIMER, lambda s: None)
    answer = agent.ask("VWCE è crollato del 13%, devo vendere?", Sources(), search, TODAY, ["2"])
    assert answer.verified and "13%" in answer.text


def test_a_past_deadline_written_as_ahead_is_rewritten() -> None:
    """On 10/12, "entro il 03/12" contradicts the facts: rewritten once (#264)."""
    model = scripted(
        AIMessage("Fai il bonifico entro il 03/12."),
        AIMessage("Il bonifico era dovuto il 03/12 ed è in ritardo: fallo ora."),
    )
    steps: list[Any] = []
    agent = ChatAgent(model, AgentLimits(), DISCLAIMER, steps.append)
    answer = agent.ask("Cosa devo fare?", Sources(), search, TODAY, ["2"])
    assert answer.verified and "era dovuto il 03/12" in answer.text
    checks = [s for s in steps if s.get("step") == "check"]
    assert checks[0]["stale_dates"] == ["03/12"] and checks[1]["stale_dates"] == []
    assert "already passed: 03/12" in str(model.seen[-1][-1].content)


def test_spaced_dates_reach_the_reader_tidied() -> None:
    model = scripted(AIMessage("Reinvesti entro il 15\u202f/\u202f12\u202f/\u202f2026."))
    agent = ChatAgent(model, AgentLimits(), DISCLAIMER, lambda _s: None)
    answer = agent.ask("Quando reinvesto?", Sources(), search, TODAY, ["2"])
    assert answer.verified and "15/12/2026" in answer.text
