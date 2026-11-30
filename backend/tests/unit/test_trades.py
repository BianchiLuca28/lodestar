"""A trade's amounts, validation and ledger lines (issue #102)."""

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from lodestar.domain.errors import FieldError
from lodestar.domain.ledger import LineInput
from lodestar.domain.positions import TradeLine
from lodestar.domain.trades import (
    DIFFERENCE_NOTE,
    Category,
    TradeCategories,
    TradeSpec,
    difference_line,
    first_oversold,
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


def sheet_line(amount: str, into: bool = False) -> LineInput:
    """A line as the Sheet recorded a purchase (or a sale): one amount for the day."""
    return LineInput(
        date=date(2026, 10, 29),
        amount=D(amount),
        from_account=None if into else "Broker Orsa",
        to_account="Broker Orsa" if into else None,
        category="📈 Investimenti",
        subcategory=None,
        note=None,
        tag=None,
        exclude_from_stats=True,
    )


def owned(*specs: TradeSpec) -> list:  # type: ignore[type-arg]
    return [trade_lines(s, "BTP", "govt_bond", CATEGORIES) for s in specs]


def test_lines_that_match_their_sheet_line_need_no_difference() -> None:
    # 9245.00 + 35.12 accrued + 2.95 fees
    assert (
        difference_line(sheet_line("9283.07"), "Broker Orsa", owned(BOND_BUY), "❓ Varie") is None
    )


def test_fees_folded_into_a_sheet_line_become_a_difference_out_of_the_account() -> None:
    no_fees = replace(BOND_BUY, fees=D(0))
    line = difference_line(sheet_line("9283.07"), "Broker Orsa", owned(no_fees), "❓ Varie")
    assert line is not None
    assert (line.amount, line.from_account, line.to_account) == (D("2.95"), "Broker Orsa", None)
    assert (line.category, line.note, line.exclude_from_stats) == (
        "❓ Varie",
        DIFFERENCE_NOTE,
        True,
    )


def test_one_sheet_line_for_several_trades() -> None:
    second = replace(BOND_BUY, quantity=D("5000"), accrued_interest=D(0), fees=D(0))
    # 9283.07 + 4622.50, and the Sheet rounded the day's total down by 0.07
    line = difference_line(sheet_line("13905.50"), "Broker Orsa", owned(BOND_BUY, second), "x")
    assert line is not None
    assert (line.amount, line.from_account, line.to_account) == (D("0.07"), None, "Broker Orsa")


def test_a_sale_line_against_its_cash_fees_and_taxes() -> None:
    sale = replace(BOND_BUY, side="sell", accrued_interest=D(0), fees=D("2.95"), taxes=D("10.00"))
    # in 9245.00, out 2.95 and 10.00: the broker paid 9232.05
    assert (
        difference_line(sheet_line("9232.05", into=True), "Broker Orsa", owned(sale), "x") is None
    )


def test_a_transfer_is_never_replaced() -> None:
    transfer = replace(sheet_line("100"), to_account="Banca Aurora")
    with pytest.raises(ValueError, match="transfer"):
        difference_line(transfer, "Broker Orsa", owned(BOND_BUY), "x")
