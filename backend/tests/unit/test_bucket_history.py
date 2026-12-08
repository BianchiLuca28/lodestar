"""A bucket's value at each month end, as Portafoglio values it (issue #168): its accounts' cash
plus its positions at the newest price on or before that day."""

from datetime import date
from decimal import Decimal

from lodestar.domain.buckets import Point
from lodestar.domain.ledger import LineInput
from lodestar.domain.net_worth import bucket_value_on, trajectory_days
from lodestar.domain.positions import Held, Quote, TradeLine

D = Decimal
ACCOUNTS = {"Broker Orsa": "P3", "Banca Aurora": "P1"}
HELD = {1: Held("BTP", "govt_bond", "P3"), 2: Held("VWCE", "equity_etf", "P4")}


def line(day: date, amount: str, source: str | None, to: str | None) -> LineInput:
    return LineInput(day, D(amount), source, to, "x", None, None, None, False)


LINES = [
    line(date(2026, 1, 5), "2000.00", "Banca Aurora", "Broker Orsa"),
    line(date(2026, 2, 10), "960.00", "Broker Orsa", None),  # the BTP's cash
    line(date(2026, 3, 3), "300.00", "Banca Aurora", "Broker Orsa"),
]
TRADES = [TradeLine(date(2026, 2, 10), 1, "buy", D("1000"), D("96")),
          TradeLine(date(2026, 2, 12), 2, "buy", D("2"), D("100"))]  # fmt: skip
PRICES = {1: [Quote(date(2026, 2, 27), D("97")), Quote(date(2026, 3, 31), D("98.5"))]}


def value(day: date) -> tuple[Decimal, bool]:
    return bucket_value_on(day, LINES, TRADES, HELD, PRICES, ACCOUNTS, "P3")


def test_only_the_buckets_accounts_and_positions_count() -> None:
    assert value(date(2026, 1, 31)) == (D("2000.00"), False)
    assert value(date(2026, 2, 28)) == (D("1040.00") + D("970.00"), False)  # VWCE is P4
    assert value(date(2026, 3, 31)) == (D("1340.00") + D("985.00"), False)


def test_a_position_without_a_price_yet_is_valued_at_cost_and_flagged() -> None:
    assert value(date(2026, 2, 15)) == (D("1040.00") + D("960.00"), True)


def test_the_days_run_from_the_first_month_to_the_last_point_with_today_in_between() -> None:
    points = [Point(date(2026, 3, 31), D("2000")), Point(date(2026, 6, 30), D("3000"))]
    days = trajectory_days(date(2026, 1, 1), points, date(2026, 4, 15))
    assert days == [date(2026, 1, 31), date(2026, 2, 28), date(2026, 3, 31), date(2026, 4, 15),
                    date(2026, 5, 31), date(2026, 6, 30)]  # fmt: skip
    none = trajectory_days(date(2026, 1, 1), [], date(2026, 2, 10))
    assert none == [date(2026, 1, 31), date(2026, 2, 10)]
