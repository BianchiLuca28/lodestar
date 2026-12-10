"""Chat history kept and trimmed in code (#188)."""

from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, ToolMessage

from lodestar.adapters.db.chat_threads_repo import title_of
from lodestar.ai.conversation import (
    complete_steps,
    estimate_tokens,
    tool_outputs,
    trim,
)


def turn(n: int, result_size: int = 40) -> list[AnyMessage]:
    data = '{"rows": [' + ", ".join(['{"amount": "12.50"}'] * result_size) + "]}"
    return [
        HumanMessage(f"domanda {n}"),
        AIMessage("", tool_calls=[{"name": "query_ledger", "args": {}, "id": f"c{n}"}]),
        ToolMessage(
            f'<tool_result name="query_ledger">\n{data}\n</tool_result>',
            tool_call_id=f"c{n}",
            name="query_ledger",
        ),  # fmt: skip
        AIMessage(f"risposta {n}"),
    ]


def size(messages: list[AnyMessage]) -> int:
    return sum(estimate_tokens(m) for m in messages)


def texts(messages: list[AnyMessage]) -> list[str]:
    return [str(m.content)[:9] if not isinstance(m, ToolMessage) else "tool" for m in messages]


def test_a_history_within_budget_is_kept_whole() -> None:
    history = turn(1) + turn(2)
    assert trim(history, size(history)) == history


def test_tool_results_of_the_oldest_turns_go_first() -> None:
    history = turn(1) + turn(2) + turn(3)
    budget = size(history) - size(turn(1)[1:3]) + 1  # room once turn 1's tool step is gone

    kept = trim(history, budget)

    assert texts(kept) == ["domanda 1", "risposta ", "domanda 2", "", "tool", "risposta ",
                           "domanda 3", "", "tool", "risposta "]  # fmt: skip
    assert size(kept) <= budget


def test_then_whole_oldest_turns_go_and_the_newest_stays_longest() -> None:
    history = turn(1) + turn(2) + turn(3)
    budget = size([turn(3)[0], turn(3)[3]]) + 2

    kept = trim(history, budget)

    assert texts(kept) == ["domanda 3", "risposta "]
    assert size(kept) <= budget


def test_a_tool_call_never_stays_without_its_result() -> None:
    history = turn(1) + turn(2)
    for budget in range(0, size(history), 25):
        kept = trim(history, budget)
        calls = {c["id"] for m in kept if isinstance(m, AIMessage) for c in m.tool_calls}
        results = {m.tool_call_id for m in kept if isinstance(m, ToolMessage)}
        assert calls == results


def test_tool_outputs_are_the_data_inside_the_tags() -> None:
    [data] = tool_outputs(turn(1, result_size=1))
    assert data == '{"rows": [{"amount": "12.50"}]}'


def test_only_tool_calls_with_every_result_are_kept() -> None:
    answered = turn(1)[1:3]
    unanswered = AIMessage("", tool_calls=[{"name": "get_portfolio", "args": {}, "id": "x"}])
    kept = complete_steps([*answered, unanswered, HumanMessage("Rewrite your answer.")])
    assert [type(m).__name__ for m in kept] == ["AIMessage", "ToolMessage"]


def test_a_title_is_the_first_question_on_one_line_cut_at_a_word() -> None:
    assert title_of("  Quanto ho speso\n a novembre? ") == "Quanto ho speso a novembre?"
    long = "Quanto deve essere grande il fondo emergenza se lavoro in proprio e ho due figli?"
    assert title_of(long) == "Quanto deve essere grande il fondo emergenza se lavoro in…"
