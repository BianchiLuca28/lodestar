"""Pillar 3's orders in code (issue #166, design §6.2, §6.3, ADR 0016)."""

from datetime import date
from decimal import Decimal

import pytest

from lodestar.domain.p3 import (
    Anchor,
    P3Trade,
    PairItem,
    held_bonds,
    last_order_country,
    maturities,
    maturity_reinvestment,
    p3_cash,
    p3_horizon,
    pending_country,
    pick,
    quarterly_order,
    reinvestment_ids,
    switch_date,
)

D = Decimal
BTP = PairItem("IT", "BTP-01GN31", "IT0000000AA1", date(2031, 6, 1), D("1000"))
BUND = PairItem("DE", "Bund-15FB31", "DE0000000BB2", date(2031, 2, 15), None)
HOUSE = date(2031, 6, 30)
_ids = iter(range(1, 1000))


def trade(day: date, isin: str = BTP.isin, side: str = "buy", cash: str = "1000.00",
          maturity: date | None = date(2031, 6, 1), quantity: str = "1000") -> P3Trade:  # fmt: skip
    return P3Trade(next(_ids), day, side, isin, f"bond {isin}", D(quantity), D(cash), maturity)  # type: ignore[arg-type]


def no_price(_isin: str) -> Decimal | None:
    return None


# P3 cash


def test_p3_cash_adds_its_share_coupons_and_redemptions_and_takes_its_orders() -> None:
    transfers = [(date(2026, 11, 2), D("650.00")), (date(2026, 12, 2), D("325.00"))]  # reduced
    coupons = [(date(2026, 12, 1), D("43.75"))]
    trades = [trade(date(2026, 12, 3), cash="250.00", side="sell"),  # a redemption
              trade(date(2026, 12, 10), cash="400.00")]  # fmt: skip
    cash = p3_cash(transfers, D("650"), D("350") / D("650"), lambda _d: True, coupons, trades,
                   date(2026, 12, 20))  # fmt: skip
    assert cash == D("350.00") + D("175.00") + D("43.75") + D("250.00") - D("400.00")


def test_a_second_transfer_in_a_month_is_a_surplus_all_p3s_until_the_switch_date() -> None:
    transfers = [(date(2029, 12, 2), D("650.00")), (date(2029, 12, 31), D("600.00")),
                 (date(2030, 3, 2), D("650.00")), (date(2030, 3, 31), D("600.00"))]  # fmt: skip
    to_p3 = lambda day: day <= date(2029, 12, 31)  # noqa: E731
    cash = p3_cash(transfers, D("650"), D("350") / D("650"), to_p3, [], [], date(2030, 4, 1))
    assert cash == D("350.00") + D("600.00") + D("350.00")  # March's surplus goes to P4


def test_p3_cash_counts_from_the_anchor_the_user_read() -> None:
    transfers = [(date(2026, 10, 2), D("650.00")), (date(2026, 11, 2), D("650.00"))]
    anchor = Anchor(date(2026, 10, 31), D("1234.56"))
    cash = p3_cash(transfers, D("650"), D("350") / D("650"), lambda _d: True, [], [],
                   date(2026, 11, 20), anchor)  # fmt: skip
    assert cash == D("1234.56") + D("350.00")


# The quarterly order


@pytest.mark.parametrize(
    ("today", "orders", "status", "note", "due"),
    [
        (date(2027, 1, 10), [], "warning", "orderDue", date(2027, 1, 31)),
        (date(2027, 1, 10), [date(2027, 1, 8)], "ok", "orderPlaced", date(2027, 1, 31)),
        (date(2027, 2, 10), [], "breach", "orderMissed", date(2027, 1, 31)),
        (date(2027, 2, 10), [date(2027, 2, 3)], "ok", "orderNext", date(2027, 4, 30)),
        (date(2027, 3, 10), [date(2027, 1, 20)], "ok", "orderNext", date(2027, 4, 30)),
        (date(2026, 11, 20), [date(2026, 10, 15)], "ok", "orderNext", date(2027, 1, 31)),
    ],
)
def test_the_quarterly_order_is_due_in_its_months_and_missed_after_them(
    today: date, orders: list[date], status: str, note: str, due: date
) -> None:
    result = quarterly_order(today, [1, 4, 7, 10], orders)
    assert (result.status, result.notes, result.dates["due"]) == (status, (note,), due)


# Which bond (ADR 0016)


def test_the_country_alternates_over_a_year_of_quarters() -> None:
    trades: list[P3Trade] = []
    picked = []
    for day in [date(2027, 1, 20), date(2027, 4, 20), date(2027, 7, 20), date(2027, 10, 20)]:
        chosen = pick(D("2000"), [BTP, BUND], HOUSE, False, last_order_country(trades, set()),
                      None, no_price)  # fmt: skip
        assert chosen.item is not None
        picked.append(chosen.item.country)
        trades.append(trade(day, chosen.item.isin, maturity=chosen.item.maturity))
    assert picked == ["IT", "DE", "IT", "DE"]


def test_btps_are_bought_in_whole_lots_and_the_remainder_waits() -> None:
    chosen = pick(D("2500.00"), [BTP, BUND], HOUSE, False, "DE", None, lambda _i: D("97.50"))
    assert chosen.item == BTP and chosen.reason == "alternation"
    assert (chosen.nominal, chosen.cost, chosen.remainder) == (D("2000"), D("1950.00"),
                                                                D("550.00"))  # fmt: skip
    assert chosen.price_known
    at_par = pick(D("999.99"), [BTP, BUND], HOUSE, False, "DE", None, no_price)
    assert (at_par.nominal, at_par.remainder, at_par.price_known) == (D(0), D("999.99"), False)


def test_a_bund_without_lot_buys_whole_euros_of_nominal() -> None:
    chosen = pick(D("1000.00"), [BTP, BUND], HOUSE, False, "IT", None, lambda _i: D("98.00"))
    assert chosen.item == BUND
    assert (chosen.nominal, chosen.cost, chosen.remainder) == (D("1020"), D("999.60"),
                                                                D("0.40"))  # fmt: skip


def test_the_pair_must_mature_by_the_house_date_and_the_furthest_is_picked() -> None:
    late = PairItem("IT", "BTP-late", "IT0000000CC3", date(2032, 1, 1), D("1000"))
    near = PairItem("IT", "BTP-near", "IT0000000DD4", date(2029, 1, 1), D("1000"))
    chosen = pick(D("5000"), [late, near, BTP, BUND], HOUSE, False, "DE", None, no_price)
    assert chosen.item == BTP
    nothing = pick(D("5000"), [late], HOUSE, False, None, None, no_price)
    assert (nothing.reason, nothing.item, nothing.remainder) == ("none", None, D("5000.00"))


def test_no_price_or_yield_changes_the_bond_picked() -> None:
    picks = {
        pick(D("3000"), [BTP, BUND], HOUSE, False, "DE", None, lambda _i, p=p: p).item
        for p in [D("80"), D("95.12"), D("99.99"), D("104"), None]
    }
    assert picks == {BTP}


def test_a_matured_bond_is_reinvested_in_the_same_country_and_keeps_the_alternation() -> None:
    old = trade(date(2025, 3, 1), "IT0000000ZZ9", maturity=date(2026, 12, 1))
    found = maturities([old], date(2026, 12, 10), 30)
    assert pending_country(found) == "IT"
    chosen = pick(D("1000"), [BTP, BUND], HOUSE, False, "IT", pending_country(found), no_price)
    assert (chosen.item, chosen.reason) == (BTP, "reinvestment")  # IT again, not DE

    order = trade(date(2026, 10, 20), BUND.isin, maturity=BUND.maturity)  # the last order: DE
    again = trade(date(2026, 12, 15), BTP.isin)  # the reinvestment
    trades = [old, order, again]
    found = maturities(trades, date(2027, 1, 5), 30)
    assert found[0].reinvested_by == again and pending_country(found) is None
    assert last_order_country(trades, reinvestment_ids(found)) == "DE"  # so next comes IT


# Maturity reinvestment


@pytest.mark.parametrize(
    ("buy_on", "today", "status", "note"),
    [
        (None, date(2026, 12, 20), "warning", "reinvestDue"),
        (None, date(2027, 1, 5), "breach", "reinvestMissing"),
        (date(2026, 12, 20), date(2027, 1, 5), "ok", "reinvested"),
        (date(2027, 1, 3), date(2027, 1, 5), "warning", "reinvestedLate"),
    ],
)
def test_a_matured_bond_must_be_reinvested_within_its_days(
    buy_on: date | None, today: date, status: str, note: str
) -> None:
    trades = [trade(date(2025, 3, 1), "IT0000000ZZ9", maturity=date(2026, 12, 1))]
    if buy_on:
        trades.append(trade(buy_on, BTP.isin))
    result = maturity_reinvestment(maturities(trades, today, 30), today)
    assert (result.status, result.notes) == (status, (note,))
    assert result.dates["deadline"] == date(2026, 12, 31)


def test_no_maturity_in_the_last_year_is_ok() -> None:
    old = trade(date(2020, 3, 1), "IT0000000ZZ9", maturity=date(2024, 12, 1))
    result = maturity_reinvestment(maturities([old], date(2026, 12, 20), 30), date(2026, 12, 20))
    assert (result.status, result.notes) == ("ok", ("noMaturity",))


# The house-date horizon


def test_a_bond_maturing_after_the_house_date_is_a_breach() -> None:
    late = trade(date(2026, 5, 1), "IT0000000CC3", maturity=date(2032, 1, 1))
    sold = trade(date(2026, 6, 1), "IT0000000CC3", side="sell", maturity=date(2032, 1, 1))
    today = date(2026, 11, 20)
    breach = p3_horizon(held_bonds([late], today), HOUSE, 12, "XEON", today)
    assert (breach.status, breach.notes, breach.subject) == ("breach", ("bondAfterHouse",),
                                                             "bond IT0000000CC3")  # fmt: skip
    assert p3_horizon(held_bonds([late, sold], today), HOUSE, 12, "XEON", today).status == "ok"


def test_under_twelve_months_to_the_house_new_money_goes_to_xeon() -> None:
    assert switch_date(HOUSE, 12) == date(2030, 6, 30)
    before = p3_horizon([], HOUSE, 12, "XEON", date(2030, 6, 29))
    assert (before.status, before.notes) == ("ok", ("bondsUntilSwitch",))
    after = p3_horizon([], HOUSE, 12, "XEON", date(2030, 6, 30))
    assert (after.status, after.notes, after.subject) == ("ok", ("switchNow",), "XEON")
    chosen = pick(D("1234.50"), [BTP, BUND], HOUSE, True, "DE", None, no_price)
    assert (chosen.reason, chosen.item, chosen.cost) == ("switch", None, D("1234.50"))
