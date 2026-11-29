"""Positions from trades: quantity, average cost, value and P/L (issue #100)."""

from datetime import date
from decimal import Decimal

from lodestar.domain.positions import (
    Held,
    Quote,
    TradeLine,
    bucket_totals,
    positions,
    totals,
)

ETF, BOND, OTHER = 1, 2, 3
INSTRUMENTS = {
    ETF: Held("Vanguard FTSE All-World", "equity_etf", "P4"),
    BOND: Held("BTP 15/11/2032", "govt_bond", "P3"),
    OTHER: Held("Xtrackers EUR Overnight", "money_market_etf", "P2"),
}
D = Decimal


def buy(instrument: int, quantity: str, price: str, day: int = 1) -> TradeLine:
    return TradeLine(date(2026, 10, day), instrument, "buy", D(quantity), D(price))


def sell(instrument: int, quantity: str, price: str, day: int = 20) -> TradeLine:
    return TradeLine(date(2026, 10, day), instrument, "sell", D(quantity), D(price))


def quote(price: str) -> Quote:
    return Quote(date(2026, 11, 27), D(price))


def test_buys_average_their_prices_and_value_at_the_last_price() -> None:
    trades = [buy(ETF, "10", "100"), buy(ETF, "30", "120", day=5)]
    [position] = positions(trades, INSTRUMENTS, {ETF: quote("130")})
    assert position.quantity == D(40)
    assert position.average_price == D("115.0000")
    assert position.cost == D("4600.00")
    assert position.value == D("5200.00")
    assert position.pnl == D("600.00")
    assert position.pnl_pct == D("0.1304")
    assert position.last_price == quote("130")


def test_a_partial_sell_keeps_the_average_and_lowers_the_cost() -> None:
    trades = [buy(ETF, "10", "100"), buy(ETF, "30", "120", day=5), sell(ETF, "20", "150")]
    [position] = positions(trades, INSTRUMENTS, {ETF: quote("130")})
    assert position.quantity == D(20)
    assert position.average_price == D("115.0000")
    assert position.cost == D("2300.00")
    assert position.value == D("2600.00")


def test_a_fully_sold_position_disappears() -> None:
    trades = [buy(ETF, "10", "100"), sell(ETF, "10", "120")]
    assert positions(trades, INSTRUMENTS, {ETF: quote("130")}) == []


def test_a_buy_after_selling_everything_starts_a_new_average() -> None:
    trades = [buy(ETF, "10", "100"), sell(ETF, "10", "120", day=2), buy(ETF, "5", "140", day=3)]
    [position] = positions(trades, INSTRUMENTS, {ETF: quote("130")})
    assert (position.quantity, position.average_price) == (D(5), D("140.0000"))


def test_trades_count_in_date_order() -> None:
    trades = [sell(ETF, "5", "120", day=20), buy(ETF, "10", "100", day=1)]
    [position] = positions(trades, INSTRUMENTS, {})
    assert position.quantity == D(5)


def test_a_bond_is_nominal_times_price_over_100() -> None:
    trades = [buy(BOND, "10000", "92.5000"), buy(BOND, "5000", "95.5000", day=3)]
    [position] = positions(trades, INSTRUMENTS, {BOND: quote("94.1200")})
    assert position.average_price == D("93.5000")
    assert position.cost == D("14025.00")
    assert position.value == D("14118.00")
    assert position.pnl == D("93.00")
    assert position.pnl_pct == D("0.0066")


def test_without_a_price_the_position_is_valued_at_cost() -> None:
    [position] = positions([buy(BOND, "10000", "92.5000")], INSTRUMENTS, {})
    assert position.last_price is None
    assert position.value == position.cost == D("9250.00")
    assert position.pnl is None
    assert position.pnl_pct is None


def test_positions_come_in_bucket_order() -> None:
    trades = [buy(ETF, "1", "100"), buy(BOND, "1000", "90"), buy(OTHER, "1", "150")]
    assert [p.bucket for p in positions(trades, INSTRUMENTS, {})] == ["P2", "P3", "P4"]


def test_totals_per_bucket_and_overall_count_unpriced_positions_at_cost() -> None:
    trades = [buy(ETF, "10", "100"), buy(BOND, "10000", "90"), buy(OTHER, "2", "150")]
    held = positions(trades, INSTRUMENTS, {ETF: quote("110"), BOND: quote("91")})
    by_bucket = {b.bucket: b for b in bucket_totals(held)}
    assert list(by_bucket) == ["P2", "P3", "P4"]
    assert (by_bucket["P2"].value, by_bucket["P2"].pnl) == (D("300.00"), D("0.00"))
    assert (by_bucket["P3"].cost, by_bucket["P3"].value) == (D("9000.00"), D("9100.00"))
    assert by_bucket["P3"].pnl_pct == D("0.0111")
    overall = totals(held)
    assert (overall.cost, overall.value, overall.pnl) == (
        D("10300.00"),
        D("10500.00"),
        D("200.00"),
    )
    assert overall.pnl_pct == D("0.0194")


def test_no_positions_no_percentage() -> None:
    assert totals([]).pnl_pct is None
    assert bucket_totals([]) == []
