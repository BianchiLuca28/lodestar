"""search_manual (#194): passages of Lodestar's manual, with their page and section, ids M1…"""

import json

from lodestar.ai.agent_tools import ToolRun, knowledge_tool, manual_tool
from lodestar.domain.knowledge import Passage

MANUAL = [
    Passage("pages/inbox.md", None, None, "Inbox › «Approva tutte»", "Approva le bozze complete."),
    Passage("pages/movimenti.md", None, None, "Movimenti › Export", "Esporta CSV o Excel."),
]
COURSE = [Passage("corso.pdf", 4, 4, "Il fondo emergenza", "Sei mesi di spese.")]


def body(out: str) -> dict[str, object]:
    parsed: dict[str, object] = json.loads(out.split("\n", 1)[1].rsplit("\n", 1)[0])
    return parsed


def test_manual_passages_come_with_page_section_and_an_id_to_cite() -> None:
    run = ToolRun()
    out = manual_tool(lambda q, k: MANUAL[:k], run).invoke({"query": "approva tutte", "k": 2})
    assert out.startswith('<tool_result name="search_manual">')
    assert body(out)["passages"] == [
        {"id": "M1", "file": "pages/inbox.md", "pages": None, "section": "Inbox › «Approva tutte»",
         "text": "Approva le bozze complete."},
        {"id": "M2", "file": "pages/movimenti.md", "pages": None, "section": "Movimenti › Export",
         "text": "Esporta CSV o Excel."},
    ]  # fmt: skip
    assert run.passages["M1"]["source"] == "manual"


def test_course_and_manual_ids_are_numbered_apart_in_one_run() -> None:
    run = ToolRun()
    manual_tool(lambda q, k: MANUAL[:k], run).invoke({"query": "x", "k": 1})
    out = knowledge_tool(lambda q, k: COURSE, run).invoke({"query": "fondo"})
    manual_tool(lambda q, k: MANUAL[1:], run).invoke({"query": "export"})
    assert '"id": "K1"' in out
    assert list(run.passages) == ["M1", "K1", "M2"]
    assert run.passages["K1"]["source"] == "knowledge"


def test_an_empty_manual_says_so_and_the_description_says_when_to_use_it() -> None:
    tool = manual_tool(lambda q, k: [], ToolRun())
    assert "not indexed" in str(body(tool.invoke({"query": "x"}))["note"])
    description = tool.description.lower()
    for words in ("lodestar's own manual", "how to do something", "settings", "cite", "data"):
        assert words in description
