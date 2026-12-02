"""Net worth with positions at each month end (issue #104, CONTEXT.md → Net worth)."""

from datetime import date
from decimal import Decimal

from lodestar.domain.balances import NetWorthPoint
from lodestar.domain.net_worth import BucketWorth, net_worth_by_month, quote_on
from lodestar.domain.positions import Held, Quote, TradeLine

ETF, BOND = 1, 2
INSTRUMENTS = {
    ETF: Held("Vanguard FTSE All-World", "equity_etf", "P4"),
    BOND: Held("BTP 15/11/2031", "govt_bond", "P3"),
}


def cash(*values: str) -> list[NetWorthPoint]:
    """Cash at the end of Jan, Feb, Mar… 2026."""
    return [NetWorthPoint(date(2026, i + 1, 1), Decimal(v)) for i, v in enumerate(values)]


def trade(day: date, instrument: int, side: str, quantity: str, price: str) -> TradeLine:
    return TradeLine(day, instrument, side, Decimal(quantity), Decimal(price))


def quotes(*pairs: tuple[date, str]) -> list[Quote]:
    return [Quote(day, Decimal(price)) for day, price in pairs]


def test_the_newest_price_on_or_before_a_day() -> None:
    history = quotes((date(2026, 1, 10), "100"), (date(2026, 2, 27), "110"))
    assert quote_on(history, date(2026, 1, 9)) is None
    assert quote_on(history, date(2026, 1, 31)) == Quote(date(2026, 1, 10), Decimal("100"))
    assert quote_on(history, date(2026, 2, 27)) == Quote(date(2026, 2, 27), Decimal("110"))
    assert quote_on(history, date(2026, 3, 31)) == Quote(date(2026, 2, 27), Decimal("110"))


def test_without_trades_net_worth_is_the_cash() -> None:
    points = net_worth_by_month(cash("1000.00", "1200.00"), [], INSTRUMENTS, {})
    assert [(p.cash, p.positions) for p in points] == [
        (Decimal("1000.00"), ()),
        (Decimal("1200.00"), ()),
    ]


def test_a_position_bought_mid_series_counts_from_its_month_at_that_months_price() -> None:
    trades = [trade(date(2026, 2, 10), ETF, "buy", "10", "100")]
    history = {ETF: quotes((date(2026, 2, 27), "105"), (date(2026, 3, 31), "120"))}
    points = net_worth_by_month(cash("5000.00", "4000.00", "4000.00"), trades, INSTRUMENTS, history)
    assert [p.positions for p in points] == [
        (),
        (BucketWorth("P4", Decimal("1050.00"), at_cost=False),),
        (BucketWorth("P4", Decimal("1200.00"), at_cost=False),),
    ]
    assert points[2].total == Decimal("5200.00")


def test_a_gap_in_prices_keeps_the_newest_earlier_price() -> None:
    trades = [trade(date(2026, 1, 5), ETF, "buy", "10", "100")]
    history = {ETF: quotes((date(2026, 1, 30), "101"))}  # nothing in February or March
    points = net_worth_by_month(cash("0", "0", "0"), trades, INSTRUMENTS, history)
    assert [p.positions[0].value for p in points] == [Decimal("1010.00")] * 3


def test_a_sale_lowers_the_position() -> None:
    trades = [
        trade(date(2026, 1, 5), ETF, "buy", "10", "100"),
        trade(date(2026, 2, 20), ETF, "sell", "4", "110"),
        trade(date(2026, 3, 2), ETF, "sell", "6", "115"),
    ]
    history = {ETF: quotes((date(2026, 1, 30), "100"), (date(2026, 2, 27), "110"))}
    points = net_worth_by_month(cash("0", "0", "0"), trades, INSTRUMENTS, history)
    assert [p.positions for p in points] == [
        (BucketWorth("P4", Decimal("1000.00"), at_cost=False),),
        (BucketWorth("P4", Decimal("660.00"), at_cost=False),),
        (),  # fully sold
    ]


def test_a_bond_is_nominal_times_price_over_100() -> None:
    trades = [trade(date(2026, 1, 5), BOND, "buy", "10000", "97")]
    history = {BOND: quotes((date(2026, 1, 30), "97.35"))}
    [point] = net_worth_by_month(cash("0"), trades, INSTRUMENTS, history)
    assert point.positions == (BucketWorth("P3", Decimal("9735.00"), at_cost=False),)


def test_without_a_price_yet_a_position_is_at_cost_and_flagged() -> None:
    trades = [trade(date(2026, 1, 5), BOND, "buy", "10000", "97")]
    history = {BOND: quotes((date(2026, 2, 3), "98"))}  # first price in February
    points = net_worth_by_month(cash("0", "0"), trades, INSTRUMENTS, history)
    assert [p.positions for p in points] == [
        (BucketWorth("P3", Decimal("9700.00"), at_cost=True),),
        (BucketWorth("P3", Decimal("9800.00"), at_cost=False),),
    ]


def test_positions_are_split_by_bucket_in_bucket_order() -> None:
    trades = [
        trade(date(2026, 1, 5), ETF, "buy", "10", "100"),
        trade(date(2026, 1, 6), BOND, "buy", "1000", "97"),
    ]
    history = {ETF: quotes((date(2026, 1, 30), "100"))}
    [point] = net_worth_by_month(cash("500.00"), trades, INSTRUMENTS, history)
    assert point.positions == (
        BucketWorth("P3", Decimal("970.00"), at_cost=True),
        BucketWorth("P4", Decimal("1000.00"), at_cost=False),
    )
    assert point.total == Decimal("2470.00")
