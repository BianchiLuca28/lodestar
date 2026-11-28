import re
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import date
from pathlib import Path
from typing import Any

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from lodestar.ai.evals.gen_private import generate, sample_rows
from lodestar.ai.evals.graph_predictor import fake_ledger_db
from lodestar.config.loader import load_config
from lodestar.domain.dates import resolve_date

EXAMPLE = Path(__file__).parents[3] / "config.example"


def fake(n: int) -> GenericFakeChatModel:
    return GenericFakeChatModel(messages=iter(AIMessage(content=f"msg {i}") for i in range(n)))


def test_sample_is_stratified_and_deterministic(tmp_path: Path) -> None:
    db = fake_ledger_db(EXAMPLE, tmp_path)
    rows = sample_rows(db, 30, seed=1)
    assert len(rows) == 30
    assert [r.id for r in rows] == [r.id for r in sample_rows(db, 30, seed=1)]
    with sqlite3.connect(db) as conn:
        categories = {c for (c,) in conn.execute("SELECT DISTINCT category FROM transactions")}
    sampled = Counter(r.category for r in rows)
    assert set(sampled) == categories  # every category is represented
    assert len({r.id for r in rows}) == 30


def test_cases_keep_the_real_row_as_the_expected_answer(tmp_path: Path) -> None:
    db = fake_ledger_db(EXAMPLE, tmp_path)
    config = load_config(EXAMPLE)
    cases = generate(fake(5), config, db, 5, seed=2)
    # Words the row needs ("carta" for Carta Nebbia) are added when the model leaves them out.
    assert [c.message.split()[:2] for c in cases] == [["msg", str(i)] for i in range(5)]
    with sqlite3.connect(db) as conn:
        for case in cases:
            assert case.source_id is not None and case.id == f"real-{case.source_id}"
            note, cents, day = conn.execute(
                "SELECT note, amount_cents, date FROM transactions WHERE id = ?",
                (case.source_id,),
            ).fetchone()
            [line] = case.expected
            assert line.note == note and line.amount * 100 == cents
            assert day == line.date.isoformat()


class Recording(GenericFakeChatModel):
    prompts: list[str] = []

    def invoke(self, input: Any, *args: Any, **kwargs: Any) -> Any:  # noqa: A002
        self.prompts.append(str(input[0].content))
        return super().invoke(input, *args, **kwargs)


def test_about_a_third_of_cases_are_sent_later_and_must_say_the_date(tmp_path: Path) -> None:
    db = fake_ledger_db(EXAMPLE, tmp_path)
    model = Recording(messages=iter(AIMessage(content=f"msg {i}") for i in range(40)), prompts=[])
    cases = generate(model, load_config(EXAMPLE), db, 40, seed=4)
    late = [
        (c, p)
        for c, p in zip(cases, model.prompts, strict=True)
        if c.sent_at.date() != c.expected[0].date
    ]
    assert 6 <= len(late) <= 20
    for case, prompt in late:
        delay = (case.sent_at.date() - case.expected[0].date).days
        assert 1 <= delay <= 6
        words = re.search(r'using exactly these words: "([^"]+)"', prompt)
        assert words is not None, prompt
        assert resolve_date(words.group(1), case.sent_at.date()) == case.expected[0].date
    on_time = [
        p
        for c, p in zip(cases, model.prompts, strict=True)
        if c.sent_at.date() == c.expected[0].date
    ]
    assert all("give no date" in p for p in on_time)


def test_a_tagged_row_asks_the_message_to_mention_the_trip(tmp_path: Path) -> None:
    from lodestar.ai.evals.gen_private import Row, _prompt

    config = load_config(EXAMPLE)
    row = Row(
        1,
        date(2026, 6, 14),
        1200,
        "Carta Nebbia",
        None,
        "🧳 Vacanze",
        "Attività",
        "Museo",
        "vacanza-lisbona-2026",
    )
    prompt = _prompt(row, config, "It was sent the same day: give no date.", [])
    assert "vacanza-lisbona-2026" in prompt and "mention the trip" in prompt
    untagged = _prompt(row.__class__(**{**row.__dict__, "tag": None}), config, "same day", [])
    assert "mention the trip" not in untagged


def test_tagged_cases_carry_their_trip(tmp_path: Path) -> None:
    db = fake_ledger_db(EXAMPLE, tmp_path)
    cases = generate(fake(300), load_config(EXAMPLE), db, 300, seed=0)
    tagged = [c for c in cases if c.expected[0].tag]
    assert tagged and all(c.trip == c.expected[0].tag for c in tagged)
    assert all(c.trip is None for c in cases if not c.expected[0].tag)


def test_an_empty_answer_is_retried(tmp_path: Path) -> None:
    db = fake_ledger_db(EXAMPLE, tmp_path)
    answers = ["", "  ", "pane 3"]
    model = GenericFakeChatModel(messages=iter(AIMessage(content=a) for a in answers))
    [case] = generate(model, load_config(EXAMPLE), db, 1, seed=0)
    assert case.message == "pane 3"


def test_a_row_that_stays_empty_is_skipped(tmp_path: Path) -> None:
    db = fake_ledger_db(EXAMPLE, tmp_path)
    answers = ["", "", "", '""', "msg b"]
    model = GenericFakeChatModel(messages=iter(AIMessage(content=a) for a in answers))
    cases = generate(model, load_config(EXAMPLE), db, 2, seed=0)
    assert [c.message for c in cases] == ["msg b"]


def test_only_rows_worth_a_message_are_sampled(tmp_path: Path) -> None:
    db = fake_ledger_db(EXAMPLE, tmp_path)
    skipped = [
        (None, None),  # no note: nothing to write a message about
        ("32.99", None),  # a note without words
        ("Stato iniziale conto Aurora", None),  # bookkeeping
        ("Ricalcolo conto bancario", None),
        ("Spesa", "Ricalcolo fondo - 2026"),  # a tag that is not a trip
    ]
    with closing(sqlite3.connect(db)) as conn:
        for note, tag in skipped:
            conn.execute(
                "INSERT INTO transactions (date, amount_cents, from_account, category, note, tag,"
                " exclude_from_stats, source, created_at)"
                " VALUES ('2026-03-01', 98765431, 'Banca Aurora', '❓ Varie', ?, ?, 0, 'manual',"
                " '2026-03-01T10:00:00')",
                (note, tag),
            )
        conn.commit()
    rows = sample_rows(db, 10_000, seed=0)
    assert not any(r.amount_cents == 98765431 for r in rows)
    assert all(r.tag is None or r.tag.lower().startswith("vacanza") for r in rows)


def test_the_prompt_names_the_words_the_message_needs(tmp_path: Path) -> None:
    from lodestar.ai.evals.gen_private import Row, _prompt

    row = Row(
        1, date(2026, 6, 14), 300, None, "Contanti", "❓ Varie", None, "Storno ciabatte", None
    )
    prompt = _prompt(row, load_config(EXAMPLE), "same day", [("contanti",), ("storno", "reso")])
    assert 'It must contain: "contanti"; "storno" or "reso".' in prompt


def test_refunds_in_expense_categories_say_so(tmp_path: Path) -> None:
    from lodestar.ai.evals.gen_private import expense_categories, read_rows

    db = fake_ledger_db(EXAMPLE, tmp_path)
    expenses = expense_categories(read_rows(db))
    model = GenericFakeChatModel(messages=iter(AIMessage(content="msg") for _ in range(500)))
    cases = generate(model, load_config(EXAMPLE), db, 200, seed=0)
    refunds = [
        c
        for c in cases
        if c.expected[0].from_account is None and c.expected[0].category in expenses
    ]
    assert refunds, "the fake ledger has refunds in expense categories"
    assert all(re.search(r"\b(storno|rimbors|ritorn|reso)", c.message) for c in refunds)
