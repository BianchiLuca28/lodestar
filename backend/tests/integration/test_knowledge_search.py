"""search_knowledge: the passages closest to a question, with file, pages and section (#186)."""

import json
import re
from collections.abc import Callable
from pathlib import Path

import pytest
from pydantic import ValidationError

from lodestar.adapters.db.engine import db_path, migrate
from lodestar.adapters.db.knowledge_index import MAX_PASSAGE_CHARS, KnowledgeIndex
from lodestar.adapters.embeddings import HashingEmbedder
from lodestar.ai.agent_tools import KnowledgeQuery, ToolRun, knowledge_tool

MakePdf = Callable[[list[list[str]]], bytes]

PAGES = [
    ["1. Il fondo emergenza", "Il fondo emergenza copre sei mesi di spese essenziali."],
    ["2. Le obbligazioni", "Un BTP paga una cedola ogni sei mesi fino alla scadenza."],
    ["Continua: la cedola si incassa sul conto del broker.", "3. Gli ETF",
     "Un ETF replica un indice azionario con costi bassi."],
]  # fmt: skip


@pytest.fixture
def index(tmp_path: Path, text_pdf: MakePdf) -> KnowledgeIndex:
    db = db_path(tmp_path / "data")
    migrate(db)
    folder = tmp_path / "knowledge"
    folder.mkdir()
    (folder / "corso.pdf").write_bytes(text_pdf(PAGES))
    (folder / "note.md").write_text("# Tasse\n\n## Titoli di stato\n\nAliquota al 12,5%.\n")
    knowledge = KnowledgeIndex(db, HashingEmbedder(), "bge-m3")
    knowledge.sync(folder)
    return knowledge


def test_the_closest_passage_comes_first_with_its_file_pages_and_section(
    index: KnowledgeIndex,
) -> None:
    [first, *_] = index.search("cedola del BTP fino alla scadenza", k=3)
    assert (first.file, first.section, first.page_from, first.page_to) == (
        "corso.pdf", "2. Le obbligazioni", 2, 3,
    )  # fmt: skip
    assert "cedola ogni sei mesi" in first.text


def test_markdown_passages_have_a_heading_path_and_no_pages(index: KnowledgeIndex) -> None:
    [first, *_] = index.search("aliquota tasse titoli di stato", k=1)
    assert (first.file, first.section, first.page_from) == (
        "note.md",
        "Tasse › Titoli di stato",
        None,
    )


def test_at_most_k_passages_and_each_text_capped(tmp_path: Path) -> None:
    db = db_path(tmp_path / "data")
    migrate(db)
    folder = tmp_path / "knowledge"
    folder.mkdir()
    long = " ".join(f"parola{i}" for i in range(2000))  # one passage far over the cap
    (folder / "lungo.md").write_text(
        f"# Lungo\n\n{long}\n" + "\n".join(f"\n# S{i}\n\nTesto {i}." for i in range(12))
    )
    knowledge = KnowledgeIndex(db, HashingEmbedder(), "bge-m3")
    knowledge.sync(folder)

    passages = knowledge.search("parola testo", k=8)
    assert len(passages) == 8
    assert all(len(p.text) <= MAX_PASSAGE_CHARS for p in passages)


def test_an_empty_index_finds_nothing(tmp_path: Path) -> None:
    db = db_path(tmp_path / "data")
    migrate(db)
    assert KnowledgeIndex(db, HashingEmbedder(), "bge-m3").search("fondo emergenza") == []


def test_k_defaults_to_5_and_is_at_most_8() -> None:
    assert KnowledgeQuery(query="ETF").k == 5
    with pytest.raises(ValidationError):
        KnowledgeQuery(query="ETF", k=9)
    with pytest.raises(ValidationError):
        KnowledgeQuery(query="ETF", k=0)


def test_the_tool_returns_passages_as_data_inside_tool_result_tags(index: KnowledgeIndex) -> None:
    run = ToolRun()
    tool = knowledge_tool(index.search, run)

    out = tool.invoke({"query": "fondo emergenza sei mesi", "k": 2})

    match = re.fullmatch(r'<tool_result name="search_knowledge">\n(.*)\n</tool_result>', out, re.S)
    assert match is not None
    body = json.loads(match.group(1))
    assert len(body["passages"]) == 2
    assert body["passages"][0] == {
        "id": "K1",
        "file": "corso.pdf",
        "pages": "1",
        "section": "1. Il fondo emergenza",
        "text": "Il fondo emergenza copre sei mesi di spese essenziali.",
    }
    assert run.called == ["search_knowledge"] and run.outputs == [match.group(1)]


def test_pages_spanning_two_pages_read_as_a_range(index: KnowledgeIndex) -> None:
    out = knowledge_tool(index.search, ToolRun()).invoke({"query": "cedola BTP scadenza", "k": 1})
    assert '"pages": "2-3"' in out


def test_with_nothing_indexed_the_tool_says_so(tmp_path: Path) -> None:
    db = db_path(tmp_path / "data")
    migrate(db)
    search = KnowledgeIndex(db, HashingEmbedder(), "bge-m3").search
    out = knowledge_tool(search, ToolRun()).invoke({"query": "ETF"})
    body = json.loads(out.split("\n", 1)[1].rsplit("\n", 1)[0])
    assert body["passages"] == [] and "no course material" in body["note"].lower()


def test_the_description_says_what_when_and_its_limits(index: KnowledgeIndex) -> None:
    description = knowledge_tool(index.search, ToolRun()).description.lower()
    for words in ("course material", "pages", "cite", "concept", "not the user's own", "data"):
        assert words in description


def test_passage_ids_run_on_across_searches_and_are_remembered_for_citations(
    index: KnowledgeIndex,
) -> None:
    run = ToolRun()
    tool = knowledge_tool(index.search, run)
    tool.invoke({"query": "fondo emergenza", "k": 2})
    out = tool.invoke({"query": "ETF indice", "k": 1})

    assert '"id": "K3"' in out
    assert list(run.passages) == ["K1", "K2", "K3"]
    assert run.passages["K3"] == {
        "file": "corso.pdf", "pages": "3", "section": "3. Gli ETF",
        "text": "Un ETF replica un indice azionario con costi bassi.", "source": "knowledge",
    }  # fmt: skip
