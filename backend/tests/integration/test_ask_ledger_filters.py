"""The agents' query_ledger resolves close names to the stored ones and says which (#263)."""

from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from fastapi import FastAPI

from lodestar.adapters.db.instruments_repo import InstrumentRepository
from lodestar.adapters.db.planned_expenses_repo import PlannedExpenseRepository
from lodestar.adapters.db.prices_repo import PriceRepository
from lodestar.adapters.db.trades_repo import TradeRepository
from lodestar.adapters.db.transactions_repo import TransactionRepository
from lodestar.ai.agent_tools import LedgerQuery
from lodestar.api.ask import ApiSources
from lodestar.domain.ledger import LineInput


def line(amount: str, category: str, *, account: str = "Banca Aurora", note: str = "",
         tag: str | None = None, day: int = 10) -> LineInput:  # fmt: skip
    return LineInput(date=date(2026, 10, day), amount=Decimal(amount), from_account=account,
                     to_account=None, category=category, subcategory=None, note=note, tag=tag,
                     exclude_from_stats=False)  # fmt: skip


@pytest.fixture
def sources(app: FastAPI) -> ApiSources:
    engine = app.state.engine
    ledger = TransactionRepository(engine)
    ledger.add(line("30.00", "🍝 Ristoranti", note="Zi Nenè"), "manual")
    ledger.add(line("14.56", "🍝 Ristoranti", note="Sushi", account="Contanti"), "manual")
    ledger.add(line("80.00", "🥦 Spesa", note="Esselunga"), "manual")
    ledger.add(line("200.00", "🧳 Vacanze", note="Volo", tag="vacanza-lisbona-2026"), "manual")
    return ApiSources(app.state.config, ledger, TradeRepository(engine),
                      InstrumentRepository(engine), PriceRepository(engine),
                      PlannedExpenseRepository(engine), date(2026, 10, 31))  # fmt: skip


def ask(sources: ApiSources, **filters: Any) -> dict[str, Any]:
    result: dict[str, Any] = sources.ledger(LedgerQuery(date_from=date(2026, 10, 1), **filters))
    return result


def test_a_close_category_is_resolved_and_said(sources: ApiSources) -> None:
    out = ask(sources, category="ristorante")
    assert out["totals"]["expense"] == "44.56"
    assert out["filters"]["category"] == "🍝 Ristoranti"
    assert "ristorante" in out["resolved"]["category"]


def test_a_text_with_no_category_also_matches_category_names(sources: ApiSources) -> None:
    out = ask(sources, text="ristoranti")
    assert out["totals"]["expense"] == "44.56" and out["count"] == 2
    assert ask(sources, text="esselunga")["totals"]["expense"] == "80.00"  # notes still match


def test_a_close_account_and_tag_are_resolved(sources: ApiSources) -> None:
    assert ask(sources, account="contanti")["totals"]["expense"] == "14.56"
    out = ask(sources, tag="Lisbon")
    assert out["filters"]["tag"] == "vacanza-lisbona-2026"
    assert out["totals"]["expense"] == "200.00"


def test_nothing_found_lists_what_there_is(sources: ApiSources) -> None:
    out = ask(sources, category="alimentari")
    assert out["count"] == 0
    assert "🥦 Spesa" in out["note"] and "Contanti" in out["note"]
    assert "vacanza-lisbona-2026" in out["note"]


def test_the_result_says_where_rule_figures_come_from(sources: ApiSources) -> None:
    assert "get_rule_status" in ask(sources, category="Spesa")["totals_note"]
