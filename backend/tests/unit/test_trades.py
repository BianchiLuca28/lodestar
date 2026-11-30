"""A trade's amounts, validation and ledger lines (issue #102)."""

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from lodestar.domain.errors import FieldError
from lodestar.domain.positions import TradeLine
from lodestar.domain.trades import (
    Category,
    TradeCategories,
    TradeSpec,
    first_oversold,
    links_to,
    trade_lines,
    trade_value,
    validate_trade,
)

D = Decimal
TODAY = date(2026, 11, 30)
CATEGORIES = TradeCategories(
    cash="📊 Investimenti",
    cash_subcategories={"govt_bond": "Bond", "equity_etf": "ETF"},
    fees=Category("🏦 Banca", "Commissioni"),
    taxes=Category("🏦 Banca", "Imposte"),
)
BOND_BUY = TradeSpec(
    date=date(2026, 10, 29),
    instrument_id=1,
    side="buy",
    quantity=D("10000"),
    price=D("92.4500"),
    account="Broker Orsa",
    accrued_interest=D("35.12"),
    fees=D("2.95"),
)
ETF_SELL = TradeSpec(
    date=date(2026, 11, 20),
    instrument_id=2,
    side="sell",
    quantity=D("3"),
    price=D("142.3500"),
    account="Broker Orsa",
    fees=D("2.95"),
    taxes=D("12.34"),
)


@pytest.mark.parametrize(
    ("quantity", "price", "asset_class", "value"),
    [
        ("10000", "92.4500", "govt_bond", "9245.00"),  # nominal × price ÷ 100
        ("3000", "97.1234", "govt_bond", "2913.70"),  # 2913.702 rounds to the cent
        ("3", "142.3500", "equity_etf", "427.05"),  # units × price
        ("0.5", "149.7419", "money_market_etf", "74.87"),
    ],
)
def test_the_value_of_a_trade(quantity: str, price: str, asset_class: str, value: str) -> None:
    assert trade_value(D(quantity), D(price), asset_class) == D(value)


def test_a_bond_buy_pays_value_plus_accrued_interest_and_a_fee_line() -> None:
    lines = trade_lines(BOND_BUY, "BTP 15/11/2032", "govt_bond", CATEGORIES)
    assert lines.value == D("9245.00")
    cash = lines.cash
    assert cash is not None
    assert (cash.amount, cash.from_account, cash.to_account) == (D("9280.12"), "Broker Orsa", None)
    assert (cash.category, cash.subcategory) == ("📊 Investimenti", "Bond")
    assert cash.exclude_from_stats
    assert cash.note == "Acquisto BTP 15/11/2032"
    fees = lines.fees
    assert fees is not None
    assert (fees.amount, fees.from_account, fees.category, fees.subcategory) == (
        D("2.95"),
        "Broker Orsa",
        "🏦 Banca",
        "Commissioni",
    )
    assert not fees.exclude_from_stats  # fees count as spending
    assert lines.taxes is None


def test_a_sale_receives_its_value_and_pays_fees_and_taxes_apart() -> None:
    lines = trade_lines(ETF_SELL, "VWCE", "equity_etf", CATEGORIES)
    cash, fees, taxes = lines.cash, lines.fees, lines.taxes
    assert cash is not None and fees is not None and taxes is not None
    assert (cash.amount, cash.from_account, cash.to_account) == (D("427.05"), None, "Broker Orsa")
    assert cash.note == "Vendita VWCE"
    assert (fees.amount, taxes.amount) == (D("2.95"), D("12.34"))
    assert (taxes.category, taxes.subcategory, taxes.exclude_from_stats) == (
        "🏦 Banca",
        "Imposte",
        False,
    )


def test_a_bond_sale_receives_the_accrued_interest_too() -> None:
    sale = replace(BOND_BUY, side="sell", fees=D(0))
    cash = trade_lines(sale, "BTP", "govt_bond", CATEGORIES).cash
    assert cash is not None and (cash.amount, cash.to_account) == (D("9280.12"), "Broker Orsa")


def test_no_fees_no_fee_line() -> None:
    lines = trade_lines(replace(BOND_BUY, fees=D(0)), "BTP", "govt_bond", CATEGORIES)
    assert lines.fees is None


def test_an_asset_class_without_a_subcategory_gets_none() -> None:
    xeon = replace(ETF_SELL, taxes=D(0))
    cash = trade_lines(xeon, "XEON", "money_market_etf", CATEGORIES).cash
    assert cash is not None and cash.subcategory is None


def test_a_trade_already_in_the_ledger_writes_no_lines() -> None:
    linked = replace(BOND_BUY, linked_transaction_id=42)
    lines = trade_lines(linked, "BTP", "govt_bond", CATEGORIES)
    assert (lines.value, lines.cash, lines.fees, lines.taxes) == (D("9245.00"), None, None, None)


@pytest.mark.parametrize(
    ("change", "asset_class", "field", "key"),
    [
        ({"date": date(2026, 12, 1)}, "govt_bond", "date", "error.futureDate"),
        ({"side": "hold"}, "govt_bond", "side", "error.invalidSide"),
        ({"quantity": D(0)}, "govt_bond", "quantity", "error.invalidQuantity"),
        ({"quantity": D("1.00001")}, "govt_bond", "quantity", "error.invalidQuantity"),
        ({"price": D("-1")}, "govt_bond", "price", "error.invalidPrice"),
        ({"price": D("98.12345")}, "govt_bond", "price", "error.invalidPrice"),
        ({"accrued_interest": D("1.234")}, "govt_bond", "accrued_interest", "error.invalidAmount"),
        ({}, "equity_etf", "accrued_interest", "error.accruedBondsOnly"),
        ({"fees": D("-1")}, "govt_bond", "fees", "error.invalidAmount"),
        ({"taxes": D("1")}, "govt_bond", "taxes", "error.taxesSellsOnly"),
    ],
)
def test_invalid_trades(change: dict, asset_class: str, field: str, key: str) -> None:  # type: ignore[type-arg]
    with pytest.raises(FieldError) as exc:
        validate_trade(replace(BOND_BUY, **change), asset_class, TODAY)  # type: ignore[arg-type]
    assert (exc.value.field, exc.value.key) == (field, key)


def test_valid_trades_pass() -> None:
    validate_trade(BOND_BUY, "govt_bond", TODAY)
    validate_trade(ETF_SELL, "equity_etf", TODAY)


def line(side: str, quantity: str, day: int, instrument: int = 1) -> TradeLine:
    return TradeLine(date(2026, 10, day), instrument, side, D(quantity), D(100))


def test_selling_more_than_held_is_found() -> None:
    assert first_oversold([line("buy", "10", 1), line("sell", "10", 2)]) is None
    oversold = line("sell", "11", 2)
    assert first_oversold([line("buy", "10", 1), oversold]) == oversold


def test_a_sell_before_its_buy_is_oversold() -> None:
    early = line("sell", "5", 1)
    assert first_oversold([line("buy", "10", 2), early]) == early


def test_same_day_buys_count_before_sells() -> None:
    assert first_oversold([line("sell", "5", 3), line("buy", "5", 3)]) is None


def test_instruments_are_counted_apart() -> None:
    other = line("sell", "1", 2, instrument=2)
    assert first_oversold([line("buy", "10", 1), other]) == other


def test_a_line_holds_a_buys_cash_when_it_leaves_the_account() -> None:
    out = trade_lines(replace(BOND_BUY, fees=D(0)), "BTP", "govt_bond", CATEGORIES).cash
    assert out is not None and links_to(out, BOND_BUY)
    assert not links_to(out, ETF_SELL)
    into = trade_lines(ETF_SELL, "VWCE", "equity_etf", CATEGORIES).cash
    assert into is not None and links_to(into, ETF_SELL) and not links_to(into, BOND_BUY)
