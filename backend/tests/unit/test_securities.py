"""Investment movements from a broker's export (issue #139, ADR 0023): matched to the trades
already recorded, proposed as trades, or drafted as coupons and fees."""

import datetime as dt
from decimal import Decimal

from lodestar.domain.bank_formats import Proposal, SecurityMovement, Skipped
from lodestar.domain.coupons import Bond
from lodestar.domain.instruments import InstrumentSpec
from lodestar.domain.review_notes import decode
from lodestar.domain.securities import (
    KnownInstrument,
    RecordedTrade,
    SecurityCategories,
    coupon_lookup,
    plan_securities,
    signed_total,
)
from lodestar.domain.trades import Category, TradeSpec

BROKER = "Broker Orsa"
CATEGORIES = SecurityCategories(
    cash=Category("📊 Investimenti", None),
    fees=Category("🏦 Banca", "Commissioni"),
    taxes=Category("🏦 Banca", "Imposte"),
    coupons=Category("📊 Investimenti", "Cedole"),
)
BTP = KnownInstrument(7, "BTP-15NV32 2,5%", "IT0000000001", dt.date(2032, 11, 15))
VWCE = KnownInstrument(9, "Vanguard FTSE All-World", "IE00BK5BQT80", None)
BTP_OLD = KnownInstrument(3, "BTP-01DC26", "IT0000000003", dt.date(2026, 12, 1))


def day(d: int, month: int = 11) -> dt.date:
    return dt.date(2026, month, d)


def move(row: int, on: dt.date, amount: str, kind: str, text: str = "") -> SecurityMovement:
    return SecurityMovement(row, on, Decimal(amount), kind, text or kind)


def plan(
    *movements: SecurityMovement,
    trades: tuple[RecordedTrade, ...] = (),
    calendar: dict[tuple[dt.date, Decimal], str] | None = None,
    categories: SecurityCategories = CATEGORIES,
):  # type: ignore[no-untyped-def]
    known = calendar or {}
    return plan_securities(
        list(movements),
        BROKER,
        list(trades),
        [BTP, VWCE, BTP_OLD],
        categories,
        lambda on, gross: known.get((on, gross)),
    )


# Purchases and sales


def test_a_purchase_matching_a_recorded_trade_s_total_is_already_recorded() -> None:
    """Fineco dates the debit on the settlement day: an order of 29/10 shows on 02/11."""
    trade = RecordedTrade(41, day(29, 10), BROKER, Decimal("-1010.35"))
    result = plan(move(14, day(2), "-1010.35", "trade"), trades=(trade,))
    assert result.lines == []
    assert result.skipped == [Skipped(14, "inTrades", 41)]


def test_the_settlement_window_is_a_week_after_the_trade_and_two_days_before() -> None:
    trade = RecordedTrade(41, day(10), BROKER, Decimal("-500.00"))
    for on in (day(8), day(17)):
        assert plan(move(14, on, "-500.00", "trade"), trades=(trade,)).skipped != []
    for on in (day(7), day(18)):
        assert plan(move(14, on, "-500.00", "trade"), trades=(trade,)).skipped == []


def test_a_trade_matches_one_movement_only_and_only_on_its_account_and_total() -> None:
    trade = RecordedTrade(41, day(2), BROKER, Decimal("-500.00"))
    other = RecordedTrade(42, day(2), "Banca Aurora", Decimal("-300.00"))
    result = plan(
        move(14, day(3), "-500.00", "trade"),
        move(15, day(3), "-500.00", "trade"),  # a second, identical purchase
        move(16, day(3), "-300.00", "trade"),  # another account's trade
        trades=(trade, other),
    )
    assert result.skipped == [Skipped(14, "inTrades", 41)]
    assert [line.row for line in result.lines] == [15, 16]


def test_a_purchase_with_no_trade_is_a_trade_proposal() -> None:
    text = "Compravendita Titoli BTP-15NV32 2,5% Qta/Val.nom. 4.000,000000"
    [line] = plan(move(14, day(2), "-3995.10", "trade", text)).lines
    assert (line.amount, line.from_account, line.to_account) == (
        Decimal("3995.10"),
        BROKER,
        None,
    )
    assert line.proposal == Proposal("trade", "buy", 7, Decimal("4000"), None)
    assert (line.category, line.exclude_from_stats) == ("📊 Investimenti", True)


def test_a_sale_is_proposed_as_a_sell_and_an_unknown_instrument_is_left_to_choose() -> None:
    text = "Compravendita Titoli ISHARES CORE MSCI Qta/Val.nom. 3,000000"
    [line] = plan(move(14, day(2), "1010.00", "trade", text)).lines
    assert line.to_account == BROKER
    assert line.proposal == Proposal("trade", "sell", None, Decimal("3"), None)


def test_an_instrument_is_recognised_by_its_isin_too() -> None:
    [line] = plan(move(14, day(2), "-362.40", "trade", "Acquisto IE00BK5BQT80 Qta 3")).lines
    assert line.proposal is not None and line.proposal.instrument_id == 9


# Redemptions


def test_a_redemption_is_proposed_as_the_matured_bond_s_sale_at_100() -> None:
    [line] = plan(move(14, day(2, 12), "2500.00", "redemption", "Rimborso Titoli")).lines
    assert line.proposal == Proposal("redemption", "sell", 3, Decimal("2500.00"), Decimal("100"))
    assert line.to_account == BROKER


def test_a_redemption_already_recorded_as_a_sale_is_skipped() -> None:
    sale = RecordedTrade(50, day(1, 12), BROKER, Decimal("2500.00"))
    result = plan(move(14, day(2, 12), "2500.00", "redemption"), trades=(sale,))
    assert result.skipped == [Skipped(14, "inTrades", 50)]


# Coupons


def test_a_coupon_and_its_withholding_become_one_income_line_at_the_net_amount() -> None:
    gross = move(15, day(16), "31.25", "coupon", "Ced.su 2.500,000 BTP-15NV32 2,5%")
    tax = move(14, day(16), "-3.91", "couponTax", "Rit.ced.su 2.500,000 BTP-15NV32 2,5%")
    calendar = {(day(16), Decimal("31.25")): "BTP-15NV32 2,5%"}
    result = plan(tax, gross, calendar=calendar)
    assert result.skipped == [Skipped(14, "inNet")]  # counted in the report, not lost
    [line] = result.lines
    assert (line.row, line.amount, line.from_account, line.to_account) == (
        15,
        Decimal("27.34"),
        None,
        BROKER,
    )
    assert (line.category, line.subcategory, line.exclude_from_stats) == (
        "📊 Investimenti",
        "Cedole",
        True,
    )
    assert line.note == "Cedola BTP-15NV32 2,5%"  # named from the bond calendar
    assert line.review_note is None
    assert line.proposal is None  # a coupon is one ledger line (ADR 0023)


def test_a_coupon_the_calendar_does_not_expect_is_flagged() -> None:
    [line] = plan(move(15, day(16), "31.25", "coupon", "Ced.su 2.500,000 XYZ")).lines
    assert line.amount == Decimal("31.25")  # no withholding row: the gross is what came in
    assert line.note == "Ced.su 2.500,000 XYZ"
    assert [n.code for n in decode(line.review_note)] == ["coupon_not_in_calendar"]


def test_without_a_coupon_category_the_model_suggests_one() -> None:
    no_coupons = SecurityCategories(CATEGORIES.cash, CATEGORIES.fees, CATEGORIES.taxes, None)
    [line] = plan(move(15, day(16), "31.25", "coupon"), categories=no_coupons).lines
    assert line.category == ""


def test_a_dividend_and_its_withholding_are_one_income_line() -> None:
    lines = plan(
        move(15, day(16), "8.40", "dividend", "Dividendi VWCE"),
        move(16, day(16), "-2.18", "dividendTax", "Ritenuta Dividendi VWCE"),
    ).lines
    assert [(line.amount, line.to_account, line.category) for line in lines] == [
        (Decimal("6.22"), BROKER, "📊 Investimenti")
    ]


# Fees and taxes


def test_stamp_duty_on_the_securities_account_is_an_expense_in_the_fees_category() -> None:
    [line] = plan(move(14, day(7, 10), "-4.00", "stampDuty", "Addebito imposta di bollo")).lines
    assert (line.amount, line.from_account, line.category, line.subcategory) == (
        Decimal("4.00"),
        BROKER,
        "🏦 Banca",
        "Commissioni",
    )
    assert line.exclude_from_stats is False  # spending


def test_a_withholding_without_its_coupon_is_a_tax_expense() -> None:
    [line] = plan(move(14, day(16), "-3.91", "couponTax", "Rit.ced.su 2.500,000 BTP")).lines
    assert (line.amount, line.from_account, line.category, line.subcategory) == (
        Decimal("3.91"),
        BROKER,
        "🏦 Banca",
        "Imposte",
    )


# What the import needs from the trades and the bond calendar


def test_a_recorded_trade_s_total_is_signed_on_its_account() -> None:
    buy = TradeSpec(day(2), 7, "buy", Decimal("1000"), Decimal("101"), BROKER,
                    accrued_interest=Decimal("3.20"), fees=Decimal("2.95"))  # fmt: skip
    sell = TradeSpec(day(2), 9, "sell", Decimal("3"), Decimal("120.80"), BROKER,
                     fees=Decimal("2.95"), taxes=Decimal("1.10"))  # fmt: skip
    assert signed_total(buy, "govt_bond") == Decimal("-1016.15")
    assert signed_total(sell, "equity_etf") == Decimal("358.35")


BOND_SPEC = InstrumentSpec(
    ticker=None,
    isin="IT0000000001",
    name="BTP-15NV32 2,5%",
    asset_class="govt_bond",
    bucket="P3",
    maturity=dt.date(2032, 11, 15),
    coupon_kind="fixed",
    coupon_rate=Decimal("0.025"),
    coupon_dates=("05-15", "11-15"),
)


def test_the_coupon_lookup_finds_the_bond_held_on_the_account_on_that_day() -> None:
    bonds = [Bond(7, BOND_SPEC, Decimal("0.125"))]
    trades = [
        TradeSpec(day(20, 10), 7, "buy", Decimal("2500"), Decimal("100"), BROKER),
        TradeSpec(day(20, 10), 7, "buy", Decimal("4000"), Decimal("100"), "Banca Aurora"),
        TradeSpec(day(17), 7, "buy", Decimal("1000"), Decimal("100"), BROKER),  # after the coupon
    ]
    lookup = coupon_lookup(bonds, trades, BROKER)
    assert lookup(day(16), Decimal("31.25")) == "BTP-15NV32 2,5%"  # 2.500 × 2,5% ÷ 2, a day late
    assert lookup(day(16), Decimal("81.25")) is None  # both accounts' nominal: not this one's
    assert lookup(day(16, 12), Decimal("31.25")) is None  # no coupon due then
