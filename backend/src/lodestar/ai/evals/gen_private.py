"""Draft private eval cases from the real ledger (design §6.5, invariant 5).

Usage: uv run python -m lodestar.ai.evals.gen_private [--n 100] [--db PATH] [--config DIR]
       [--out PATH] [--model NAME]

A stratified sample of real rows (every category represented); for each, the local LLM writes
the Telegram message the user would have sent, and the row itself is the expected answer. The
output is a *draft*: the user reads every line, fixes or deletes it, and saves it as
`evals/data/private/cases.jsonl`. Everything stays in git-ignored folders.
"""

import argparse
import random
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from collections.abc import Collection, Sequence
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage

from lodestar.ai.evals.schema import Case, Line
from lodestar.config.models import AppConfig
from lodestar.domain.dates import MONTHS, resolve_date

PROMPT_PATH = Path(__file__).parents[1] / "prompts" / "eval_message.md"
REPO_ROOT = Path(__file__).resolve().parents[5]
SENT_TIME = time(21, 0)  # evening of the send day
TRIP_PREFIX = "vacanza"  # the user's trip tags; other tags are bookkeeping (14/11/2026)
BOOKKEEPING = ("stato iniziale", "saldo iniziale", "ricalcolo")  # rows nobody texts
ATTEMPTS = 3  # tries per row before it is skipped
LATE_SHARE = 0.3  # cases "sent" 1-6 days after the transaction, whose message must say when
MONEY_BACK = ("storno", "rimbors", "ritorn", "reso")  # word starts: "rimborsato", "ritorno"
WEEKDAY_WORDS = ("lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica")


@dataclass(frozen=True)
class Row:
    id: int
    date: date
    amount_cents: int
    from_account: str | None
    to_account: str | None
    category: str
    subcategory: str | None
    note: str | None
    tag: str | None


def is_trip(tag: str | None) -> bool:
    return tag is not None and tag.strip().lower().startswith(TRIP_PREFIX)


def worth_a_message(row: "Row") -> bool:
    """A row the user would have texted the bot: a note with words, no bookkeeping."""
    note = (row.note or "").lower()
    if not re.search(r"[^\W\d_]", note):
        return False
    if any(word in note for word in BOOKKEEPING):
        return False
    return row.tag is None or is_trip(row.tag)


def read_rows(db: Path) -> list[Row]:
    """Every ledger row except balance adjustments."""
    with closing(sqlite3.connect(db)) as conn:  # `with conn` alone never closes it
        return [
            Row(r[0], date.fromisoformat(r[1]), *r[2:])
            for r in conn.execute(
                "SELECT id, date, amount_cents, from_account, to_account, category,"
                " subcategory, note, tag FROM transactions"
                " WHERE source != 'adjustment' ORDER BY id"
            )
        ]


def expense_categories(rows: Sequence[Row]) -> set[str]:
    """Categories whose rows are mostly expenses: money received there is a refund."""
    spent: Counter[str] = Counter()
    total: Counter[str] = Counter()
    for row in rows:
        total[row.category] += 1
        if row.from_account is not None and row.to_account is None:
            spent[row.category] += 1
    return {category for category, n in total.items() if spent[category] * 2 > n}


def sample_rows(db: Path, n: int, seed: int = 0) -> list[Row]:
    """n rows worth a message, at least one per category, the rest proportional to size."""
    rows = [row for row in read_rows(db) if worth_a_message(row)]
    rng = random.Random(seed)
    by_category: dict[str, list[Row]] = defaultdict(list)
    for row in rows:
        by_category[row.category].append(row)
    for group in by_category.values():
        rng.shuffle(group)
    picked = [group.pop() for group in by_category.values()][:n]  # one per category first
    rest = [row for group in by_category.values() for row in group]
    rng.shuffle(rest)  # a uniform draw of the rest keeps big categories proportionally big
    picked += rest[: max(0, n - len(picked))]
    return sorted(picked, key=lambda r: r.id)


def required_words(
    row: Row,
    accounts: Sequence[tuple[str, str]],
    expense_categories: Collection[str] = (),
) -> list[tuple[str, ...]]:
    """Word groups the message must contain, one word of each, so the parser can get it right.

    A generated message that drops "contanti" or "storno" grades the parser on facts it was
    never told. The default account needs no word (messages that name none use it).
    """
    kinds = dict(accounts)
    default = accounts[0][0] if accounts else None
    groups: list[tuple[str, ...]] = []
    for name in (row.from_account, row.to_account):
        if name is None or name == default:
            continue
        if kinds.get(name) == "cash":
            groups.append(("contanti",))
        else:
            groups.append(tuple(w.lower() for w in re.findall(r"[^\W\d_]{3,}", name)))
    note = (row.note or "").lower()
    refund = row.category in expense_categories  # "Cassetta elettrica" back from Amazon
    if row.from_account is None and (refund or _has_word(note, MONEY_BACK)):
        groups.append(MONEY_BACK)
    if "amazon" in row.category.lower():  # the user says where it was bought (28/11/2026)
        groups.append(("amazon",))
    return groups


def _has_word(text: str, starts: Sequence[str]) -> bool:
    """Whether a word in `text` starts with one of `starts` ("rimbors" finds "rimborsato")."""
    return any(re.search(r"\b" + re.escape(w), text, re.IGNORECASE) for w in starts)


def with_required_words(message: str, groups: Sequence[tuple[str, ...]]) -> str:
    """The message, with the first word of every group it is missing added at the end."""
    missing = [group[0] for group in groups if not _has_word(message, group)]
    return " ".join([message, *missing])


def _date_words(day: date, sent: date, rng: random.Random) -> str:
    """Italian words for `day` as seen from `sent`, checked against the parser's resolver."""
    delay = (sent - day).days
    options = [
        WEEKDAY_WORDS[day.weekday()],
        f"il {day.day}",
        f"il {day.day} {MONTHS[day.month - 1]}",
    ]
    options += {1: ["ieri", "ieri"], 2: ["l'altro ieri"]}.get(delay, [f"{delay} giorni fa"])
    valid = [words for words in options if resolve_date(words, sent) == day]
    return rng.choice(valid)


def _prompt(row: Row, config: AppConfig, when: str, must: Sequence[tuple[str, ...]]) -> str:
    template = PROMPT_PATH.read_text(encoding="utf-8").partition("\n")[2].strip()
    accounts = config.accounts
    default = next((a for a in accounts if a.is_default), accounts[0]).name
    cash = next((a.name for a in accounts if a.type == "cash"), default)
    return template.format(
        default_account=default,
        cash_account=cash,
        amount=f"{Decimal(row.amount_cents) / 100:.2f}",
        from_account=row.from_account or "none",
        to_account=row.to_account or "none",
        category=row.category,
        subcategory=row.subcategory or "none",
        note=row.note or "none",
        when=when,
        must=(
            "It must contain: "
            + "; ".join(" or ".join(f'"{w}"' for w in group) for group in must)
            + "."
            if must
            else ""
        ),
        trip=(
            f'Trip: it is tagged "{row.tag}"; mention the trip naturally (the place, or'
            ' "in vacanza") so the tag can be inferred.'
            if is_trip(row.tag)
            else ""
        ),
    )


def _write_message(model: BaseChatModel, prompt: str) -> str | None:
    """The model's message, retried when it comes back empty (gpt-oss sometimes does)."""
    for _ in range(ATTEMPTS):
        text = str(model.invoke([HumanMessage(content=prompt)]).content).strip().strip('"').strip()
        if text:
            return text
    return None


def generate(
    model: BaseChatModel, config: AppConfig, db: Path, n: int, seed: int = 0
) -> list[Case]:
    zone = ZoneInfo(config.settings.timezone)
    rng = random.Random(seed + 1)
    default = next((a for a in config.accounts if a.is_default), config.accounts[0]).name
    accounts = [(default, "bank")] + [
        (a.name, a.type) for a in config.accounts if a.name != default
    ]
    cases = []
    expenses = expense_categories(read_rows(db))
    for row in sample_rows(db, n, seed):
        sent, when = row.date, "It was sent the same day: give no date."
        if rng.random() < LATE_SHARE:
            sent = row.date + timedelta(days=rng.randint(1, 6))
            words = _date_words(row.date, sent, rng)
            when = (
                f"It was sent {(sent - row.date).days} day(s) later: say when it happened"
                f' using exactly these words: "{words}".'
            )
        must = required_words(row, accounts, expenses)
        message = _write_message(model, _prompt(row, config, when, must))
        if message is None:
            print(f"skipped row {row.id}: the model gave no message", file=sys.stderr)
            continue
        message = with_required_words(message, must)
        expected = Line(
            date=row.date,
            amount=Decimal(row.amount_cents) / 100,
            from_account=row.from_account,
            to_account=row.to_account,
            category=row.category,
            subcategory=row.subcategory,
            note=row.note,
            tag=row.tag,
        )
        cases.append(
            Case(
                id=f"real-{row.id}",
                message=message,
                sent_at=datetime.combine(sent, SENT_TIME, zone),
                source_id=row.id,
                trip=row.tag if is_trip(row.tag) else None,
                expected=[expected],
            )
        )
    return cases


def main() -> None:
    from lodestar.adapters.llm import model_for
    from lodestar.config.loader import load_config
    from lodestar.config.settings import Settings

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--n", type=int, default=100)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--db", type=Path, default=REPO_ROOT / "data" / "lodestar.db")
    parser.add_argument("--config", type=Path, default=REPO_ROOT / "config")
    parser.add_argument(
        "--out", type=Path, default=REPO_ROOT / "evals" / "data" / "private" / "cases.draft.jsonl"
    )
    parser.add_argument("--model", help="override models.parse")
    args = parser.parse_args()
    config = load_config(args.config)
    model = model_for(Settings.from_config(config).endpoint(config.settings.models.parse,
                                                             args.model))  # fmt: skip
    cases = generate(model, config, args.db, args.n, args.seed)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        "".join(c.model_dump_json(exclude_none=True) + "\n" for c in cases), encoding="utf-8"
    )
    print(f"Wrote {len(cases)} draft cases to {args.out}")
    print("Read every line, fix or delete it, then save the file as cases.jsonl next to it.")


if __name__ == "__main__":
    main()
