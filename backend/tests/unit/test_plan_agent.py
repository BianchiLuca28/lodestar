import time
from datetime import date
from typing import Any

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage

from lodestar.ai.agent_tools import LedgerQuery, plan_section
from lodestar.ai.graphs.plan_agent import AgentLimits, ModelUnavailable, PlanAgent

TODAY = date(2026, 11, 20)
PLAN = (
    "# Plan\n\n## 5 Rules\n\n### 5.6 Spending\n\nAt most 700 € a month.\n\n"
    "## 6 Calendar\n\nJanuary review.\n"
)
DISCLAIMER = "Non è una consulenza finanziaria personalizzata."


class Scripted(GenericFakeChatModel):
    """Answers with the scripted messages in order and records what it was sent."""

    seen: list[list[BaseMessage]] = []
    bound: list[str] = []

    def bind_tools(self, tools: Any, **kwargs: Any) -> Any:
        self.bound = [t.name for t in tools]
        return self

    def invoke(self, input: Any, *args: Any, **kwargs: Any) -> Any:  # noqa: A002
        self.seen.append(list(input))
        return super().invoke(input, *args, **kwargs)


def scripted(*replies: AIMessage) -> Scripted:
    return Scripted(messages=iter(replies), seen=[])


def calls(*names: str, args: dict[str, Any] | None = None) -> AIMessage:
    return AIMessage(
        "",
        tool_calls=[
            {"name": n, "args": args or {}, "id": f"c{i}-{n}"} for i, n in enumerate(names)
        ],
    )


class Sources:
    plan = PLAN

    def __init__(self) -> None:
        self.ledger_queries: list[LedgerQuery] = []

    def rule_status(self) -> Any:
        return {
            "date": "2026-11-20",
            "rules": [
                {
                    "kind": "discretionary_cap",
                    "status": "ok",
                    "plan_section": ["5.6"],
                    "figures": {"spent": "512.40", "limit": "700.00"},
                }
            ],
        }

    def next_p3_order(self) -> Any:
        return {
            "due": "2027-01-31",
            "cash": "1500.00",
            "bond": "BTP-15NV32",
            "isin": "IT0005668220",
        }

    def ledger(self, query: LedgerQuery) -> Any:
        self.ledger_queries.append(query)
        return {"rows": [], "count": 0, "totals": {"expense": "0.00"}}

    def portfolio(self) -> Any:
        raise RuntimeError("database locked")

    def planned_expenses(self) -> Any:
        return []

    def instruments(self, query: str) -> Any:
        return []


def agent(model: Scripted, steps: list[dict[str, Any]] | None = None, **limits: Any) -> PlanAgent:
    log = steps.append if steps is not None else (lambda step: None)
    return PlanAgent(model, AgentLimits(**limits), DISCLAIMER, log)


def ask(a: PlanAgent, sources: Sources | None = None, progress: list[str] | None = None) -> Any:
    return a.ask(
        "Cosa devo fare questo mese?",
        sources or Sources(),
        TODAY,
        ["5", "5.6", "6"],
        progress=(progress.append if progress is not None else lambda n: None),
    )


def test_reads_the_rules_and_answers_with_citations_and_the_disclaimer() -> None:
    model = scripted(
        calls("get_rule_status"),
        calls("get_next_p3_order"),
        AIMessage(
            "Hai speso 512,40 € su 700,00 € [regola: discretionary_cap] [§5.6]. "
            "A fine gennaio ordina BTP-15NV32 con 1.500,00 €."
        ),
    )
    progress: list[str] = []
    steps: list[dict[str, Any]] = []
    answer = ask(agent(model, steps), progress=progress)

    assert model.bound == [
        "get_rule_status",
        "get_next_p3_order",
        "query_ledger",
        "get_portfolio",
        "get_planned_expenses",
        "read_plan_section",
        "search_instruments",
    ]
    assert answer.verified
    assert answer.tools == ["get_rule_status", "get_next_p3_order"]
    assert progress == ["get_rule_status", "get_next_p3_order"]
    assert answer.rules == ["discretionary_cap"]
    assert answer.sections == ["5.6"]
    assert answer.text == (
        "Hai speso 512,40 € su 700,00 € (§5.6). A fine gennaio ordina "
        f"BTP-15NV32 con 1.500,00 €.\n\n{DISCLAIMER}"
    )
    # the tool output reached the model wrapped as data
    tool_messages = [m for m in model.seen[1] if isinstance(m, ToolMessage)]
    assert tool_messages[0].content.startswith('<tool_result name="get_rule_status">')
    # every step logged: the question, model calls, tools with size and latency, the check
    kinds = [s["step"] for s in steps]
    assert kinds == ["question", "model", "tool", "model", "tool", "model", "check"]
    tool_step = steps[2]
    assert (
        tool_step["name"] == "get_rule_status"
        and tool_step["result_chars"] > 0
        and "ms" in tool_step
    )


def test_query_ledger_gets_typed_filters() -> None:
    sources = Sources()
    model = scripted(
        calls(
            "query_ledger", args={"category": "Ristoranti", "date_from": "2026-11-01", "limit": 10}
        ),
        AIMessage("Nessuna spesa trovata."),
    )
    ask(agent(model), sources)
    assert sources.ledger_queries == [
        LedgerQuery(category="Ristoranti", date_from=date(2026, 11, 1), limit=10)
    ]


def test_a_tool_error_comes_back_as_a_message_and_the_agent_recovers() -> None:
    model = scripted(
        calls("get_portfolio"),
        calls("get_rule_status"),
        AIMessage("Il portafoglio non è leggibile ora; il tetto è a 700,00 €."),
    )
    answer = ask(agent(model))
    error = [m for m in model.seen[1] if isinstance(m, ToolMessage)][0]
    assert error.status == "error" and "database locked" in str(error.content)
    assert answer.verified and answer.tools == ["get_portfolio", "get_rule_status"]


def test_over_the_tool_budget_it_answers_with_what_it_has() -> None:
    model = scripted(
        calls("get_rule_status"),
        calls("get_planned_expenses"),
        calls("get_next_p3_order"),  # third call: over a budget of 2
        AIMessage("Il tetto è a 700,00 €. Manca l'ordine P3: non l'ho letto."),
    )
    answer = ask(agent(model, max_tool_calls=2))
    assert answer.limit == "tool_calls"
    assert answer.tools == ["get_rule_status", "get_planned_expenses"]
    assert answer.verified
    last_prompt = model.seen[-1]
    assert "get_next_p3_order" in str(last_prompt[-1].content)  # told what it could not read
    assert not any(
        getattr(m, "tool_calls", None) and m.tool_calls[0]["name"] == "get_next_p3_order"
        for m in last_prompt
    )  # the unanswered call was dropped


def test_a_made_up_figure_is_sent_back_once_and_fixed() -> None:
    model = scripted(
        calls("get_rule_status"),
        AIMessage("Hai speso 612,40 € su 700,00 €."),
        AIMessage("Hai speso 512,40 € su 700,00 €."),
    )
    answer = ask(agent(model))
    assert answer.verified and answer.text.startswith("Hai speso 512,40 €")
    assert "612,40" in str(model.seen[-1][-1].content)


def test_a_made_up_figure_twice_is_never_shown() -> None:
    model = scripted(
        calls("get_rule_status"),
        AIMessage("Hai speso 612,40 €."),
        AIMessage("Hai speso 613,00 €."),
    )
    answer = ask(agent(model))
    assert not answer.verified and answer.problem == "ungrounded" and answer.text == ""


def test_market_timing_language_is_sent_back_and_rewritten() -> None:
    model = scripted(
        calls("get_rule_status"),
        AIMessage("I prezzi stanno scendendo: approfitta del calo."),
        AIMessage("Segui il piano: il PAC continua come sempre."),
    )
    answer = ask(agent(model))
    assert answer.verified and "PAC continua" in answer.text
    assert "market-timing" in str(model.seen[-1][-1].content)


def test_a_model_that_is_down_raises_model_unavailable() -> None:
    class Down(Scripted):
        def invoke(self, input: Any, *args: Any, **kwargs: Any) -> Any:  # noqa: A002
            raise ConnectionError("refused")

    with pytest.raises(ModelUnavailable):
        ask(agent(Down(messages=iter([]), seen=[])))


def test_plan_section_returns_the_heading_and_its_subsections() -> None:
    assert plan_section(PLAN, "5") == {
        "section": "5",
        "found": True,
        "text": "## 5 Rules\n\n### 5.6 Spending\n\nAt most 700 € a month.",
    }
    assert plan_section(PLAN, "9") == {
        "section": "9",
        "found": False,
        "sections": ["5", "5.6", "6"],
    }


def test_a_slow_tool_times_out_as_a_tool_error() -> None:
    class Slow(Sources):
        def planned_expenses(self) -> Any:
            time.sleep(0.5)
            return []

    model = scripted(calls("get_planned_expenses"), AIMessage("Spese previste non leggibili ora."))
    answer = ask(agent(model, tool_timeout_s=0.05), Slow())
    error = [m for m in model.seen[1] if isinstance(m, ToolMessage)][0]
    assert error.status == "error" and "longer than" in str(error.content)
    assert answer.verified


def test_out_of_time_it_answers_without_more_tools() -> None:
    model = scripted(
        calls("get_rule_status"), AIMessage("Non ho fatto in tempo a leggere le regole.")
    )
    answer = ask(agent(model, answer_timeout_s=0))
    assert answer.limit == "time" and answer.tools == [] and answer.verified


def test_an_answer_cut_off_by_the_context_window_says_so() -> None:
    model = scripted(
        calls("get_rule_status"),
        AIMessage("", response_metadata={"finish_reason": "length"}),
    )
    answer = ask(agent(model))
    assert not answer.verified and answer.problem == "context"


def test_facts_given_with_the_question_are_shown_as_data_and_ground_the_answer() -> None:
    model = scripted(AIMessage("Il P3 è 600,00 € sotto la traiettoria: tieni i versamenti."))
    facts = "P3: € 2.100,00 contro € 2.700,00 previsti (€ -600,00)"
    answer = agent(model).ask("Spiega il riepilogo.", Sources(), TODAY, ["5"], facts=facts)

    assert answer.verified and answer.text.startswith("Il P3 è 600,00 €")
    sent = str(model.seen[0][-1].content)
    assert '<tool_result name="monthly_digest">' in sent and facts in sent
    assert sent.startswith("Spiega il riepilogo.")
