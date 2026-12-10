"""Chat threads kept by LangGraph's SQLite checkpointer in the app's database (#188)."""

import sqlite3
from pathlib import Path

from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, ToolMessage

from lodestar.adapters.db.engine import db_path, migrate
from lodestar.ai.conversation import Conversations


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


def texts(messages: list[AnyMessage]) -> list[str]:
    return [str(m.content)[:9] if not isinstance(m, ToolMessage) else "tool" for m in messages]


def test_a_thread_is_kept_in_the_database_and_deleted_whole(tmp_path: Path) -> None:
    db = db_path(tmp_path)
    migrate(db)
    conversations = Conversations(db)
    conversations.append("t1", turn(1), {"K1": {"file": "corso.pdf"}}, {"question": "domanda 1"})
    conversations.append("t1", turn(2), {"K2": {"file": "note.md"}}, {"question": "domanda 2"})
    conversations.append("t2", turn(9), {}, {"question": "altra"})
    conversations.close()

    again = Conversations(db)  # as after a restart
    thread = again.get("t1")
    assert texts(thread.messages)[::4] == ["domanda 1", "domanda 2"]
    assert set(thread.passages) == {"K1", "K2"}
    assert [t["question"] for t in thread.turns] == ["domanda 1", "domanda 2"]

    again.delete("t1")
    assert again.get("t1").messages == [] and again.get("t1").turns == []
    assert again.get("t2").turns == [{"question": "altra"}]
    with sqlite3.connect(db) as conn:
        left = conn.execute("SELECT COUNT(*) FROM checkpoints WHERE thread_id = 't1'").fetchone()
    assert left == (0,)
    again.close()
