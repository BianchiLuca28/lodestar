from datetime import date
from decimal import Decimal

from lodestar.domain.ledger import LineInput
from lodestar.domain.stats import (
    CategorySpending,
    LedgerTotals,
    TripTotal,
    ledger_totals,
    month_summary,
    months_back,
    savings_rate_by_month,
    spending_by_category,
    trip_totals,
)

BANK, BROKER = "Banca Aurora", "Broker Orsa"
FUN = {"🍝 Ristoranti", "🎬 Svago"}


def line(
    day: date,
    amount: str,
    category: str = "🍝 Ristoranti",
    from_account: str | None = BANK,
    to_account: str | None = None,
    excluded: bool = False,
    tag: str | None = None,
) -> LineInput:
    return LineInput(
        date=day,
        amount=Decimal(amount),
        from_account=from_account,
        to_account=to_account,
        category=category,
        subcategory=None,
        note=None,
        tag=tag,
        exclude_from_stats=excluded,
    )


def income(
    day: date, amount: str, category: str = "💰 Stipendio", tag: str | None = None
) -> LineInput:
    return line(day, amount, category, from_account=None, to_account=BANK, tag=tag)


MARCH = date(2026, 3, 1)


def test_income_expenses_saved_and_rate_for_the_month() -> None:
    lines = [
        income(date(2026, 3, 27), "2000.00"),
        line(date(2026, 3, 5), "500.00", "🏡 Affitto"),
        line(date(2026, 3, 9), "300.00"),
        line(date(2026, 2, 28), "999.00"),  # another month
    ]
    s = month_summary(lines, MARCH, FUN, Decimal("550"))
    assert (s.income, s.expenses, s.saved) == (
        Decimal("2000.00"),
        Decimal("800.00"),
        Decimal("1200.00"),
    )
    assert s.savings_rate == Decimal("0.6000")
    assert s.cap == Decimal("550")


def test_transfers_and_excluded_lines_never_count() -> None:
    lines = [
        income(date(2026, 3, 27), "1000.00"),
        line(date(2026, 3, 2), "650.00", "📊 Investimenti", BANK, BROKER),  # transfer
        line(date(2026, 3, 10), "4000.00", "📊 Investimenti", excluded=True),
        line(date(2026, 3, 11), "5000.00", "❓ Varie", None, BANK, excluded=True),
    ]
    s = month_summary(lines, MARCH, FUN, None)
    assert (s.income, s.expenses) == (Decimal("1000.00"), Decimal("0.00"))


def test_a_refund_counts_as_income_in_the_savings_rate() -> None:
    # The user's choice (28/11/2026): like the Sheet, every income line is income.
    lines = [
        income(date(2026, 3, 27), "1000.00"),
        line(date(2026, 3, 9), "60.00"),
        income(date(2026, 3, 10), "20.00", "🍝 Ristoranti"),  # a friend pays back
    ]
    s = month_summary(lines, MARCH, FUN, None)
    assert (s.income, s.expenses, s.saved) == (
        Decimal("1020.00"),
        Decimal("60.00"),
        Decimal("960.00"),
    )


def test_discretionary_spending_is_net_of_refunds_in_those_categories() -> None:
    lines = [
        line(date(2026, 3, 9), "60.00"),
        income(date(2026, 3, 10), "20.00", "🍝 Ristoranti"),
        line(date(2026, 3, 12), "15.00", "🎬 Svago"),
        line(date(2026, 3, 5), "500.00", "🏡 Affitto"),  # not discretionary
        line(date(2026, 3, 6), "40.00", excluded=True),
    ]
    assert month_summary(lines, MARCH, FUN, None).discretionary == Decimal("55.00")


def test_refunds_larger_than_spending_never_make_it_negative() -> None:
    lines = [line(date(2026, 3, 9), "10.00"), income(date(2026, 3, 10), "30.00", "🍝 Ristoranti")]
    assert month_summary(lines, MARCH, FUN, None).discretionary == Decimal("0.00")


def test_an_empty_month_or_no_income_has_no_rate() -> None:
    empty = month_summary([], MARCH, FUN, None)
    assert (empty.income, empty.expenses, empty.saved) == (Decimal(0), Decimal(0), Decimal(0))
    assert empty.savings_rate is None and empty.savings_rate_12m is None
    spent = month_summary([line(date(2026, 3, 9), "10.00")], MARCH, FUN, None)
    assert spent.savings_rate is None and spent.saved == Decimal("-10.00")


def test_the_12_month_rate_covers_the_month_and_the_11_before_it() -> None:
    lines = [
        income(date(2025, 4, 27), "1000.00"),  # 12th month back: included
        income(date(2025, 3, 27), "9999.00"),  # 13th: left out
        line(date(2025, 12, 20), "500.00"),
        income(date(2026, 3, 27), "1000.00"),
        line(date(2026, 4, 1), "800.00"),  # after the month: left out
    ]
    s = month_summary(lines, MARCH, FUN, None)
    assert s.savings_rate_12m == Decimal("0.7500")  # (2000 − 500) ÷ 2000


def test_months_back_crosses_the_year() -> None:
    assert months_back(date(2026, 3, 1), 11) == date(2025, 4, 1)
    assert months_back(date(2026, 12, 1), 0) == date(2026, 12, 1)


def test_categories_left_out_of_stats_never_count() -> None:
    # Issue #106: buying ETFs or bonds is not spending, selling them is not income.
    lines = [
        income(date(2026, 3, 27), "1000.00"),
        line(date(2026, 3, 9), "60.00"),
        line(date(2026, 3, 10), "2000.00", "📊 Investimenti"),  # a purchase
        income(date(2026, 3, 11), "300.00", "📊 Investimenti"),  # a coupon
    ]
    s = month_summary(lines, MARCH, FUN | {"📊 Investimenti"}, None, {"📊 Investimenti"})
    assert (s.income, s.expenses, s.discretionary) == (
        Decimal("1000.00"),
        Decimal("60.00"),
        Decimal("60.00"),
    )
    assert s.savings_rate == s.savings_rate_12m == Decimal("0.9400")


# Spending by category (issue #95)

APRIL = date(2026, 4, 1)


def test_spending_by_category_is_net_of_refunds_and_largest_first() -> None:
    lines = [
        line(date(2026, 3, 9), "60.00"),
        income(date(2026, 3, 10), "20.00", "🍝 Ristoranti"),  # a friend pays back
        line(date(2026, 3, 5), "500.00", "🏡 Affitto"),
        line(date(2026, 3, 12), "15.00", "🎬 Svago"),
        income(date(2026, 3, 27), "2000.00"),  # income alone: not spending
        line(date(2026, 4, 1), "999.00"),  # another month
    ]
    assert spending_by_category(lines, MARCH, APRIL) == [
        CategorySpending("🏡 Affitto", Decimal("500.00")),
        CategorySpending("🍝 Ristoranti", Decimal("40.00")),
        CategorySpending("🎬 Svago", Decimal("15.00")),
    ]


def test_a_category_refunded_in_full_or_more_is_left_out() -> None:
    lines = [line(date(2026, 3, 9), "10.00"), income(date(2026, 3, 10), "30.00", "🍝 Ristoranti")]
    assert spending_by_category(lines, MARCH, APRIL) == []


def test_transfers_excluded_lines_and_uncounted_categories_are_not_spending() -> None:
    lines = [
        line(date(2026, 3, 2), "650.00", "📊 Investimenti", BANK, BROKER),  # transfer
        line(date(2026, 3, 3), "40.00", excluded=True),
        line(date(2026, 3, 4), "2000.00", "📊 Investimenti"),  # stats: false
        line(date(2026, 3, 5), "8.00", "🎬 Svago"),
    ]
    spent = spending_by_category(lines, MARCH, APRIL, {"📊 Investimenti"})
    assert spent == [CategorySpending("🎬 Svago", Decimal("8.00"))]


def test_the_year_view_covers_january_to_december() -> None:
    lines = [
        line(date(2025, 12, 31), "1.00"),
        line(date(2026, 1, 1), "10.00"),
        line(date(2026, 12, 31), "20.00"),
        line(date(2027, 1, 1), "1.00"),
    ]
    spent = spending_by_category(lines, date(2026, 1, 1), date(2027, 1, 1))
    assert spent == [CategorySpending("🍝 Ristoranti", Decimal("30.00"))]


def test_equal_amounts_are_in_name_order() -> None:
    lines = [
        line(date(2026, 3, 9), "5.00", "🎬 Svago"),
        line(date(2026, 3, 9), "5.00", "🏡 Affitto"),
    ]
    assert [c.category for c in spending_by_category(lines, MARCH, APRIL)] == [
        "🏡 Affitto",
        "🎬 Svago",
    ]


# Trip totals (issue #95)

ZANTE, LISBONA = "Vacanza Zante - 2026", "Vacanza Lisbona - 2025"


def test_one_row_per_trip_tag_net_of_refunds_newest_first() -> None:
    lines = [
        line(date(2025, 5, 2), "300.00", "🧳 Vacanze", tag=LISBONA),
        line(date(2025, 5, 6), "45.00", tag=LISBONA),
        line(date(2026, 8, 3), "800.00", "🧳 Vacanze", tag=ZANTE),
        line(date(2026, 8, 9), "120.00", tag=ZANTE),
        income(date(2026, 8, 10), "60.00", "🍝 Ristoranti", tag=ZANTE),  # a friend pays back
        line(date(2026, 8, 4), "30.00", tag="Compleanno Marco"),  # not a trip
    ]
    assert trip_totals(lines) == [
        TripTotal(ZANTE, Decimal("860.00"), date(2026, 8, 3), date(2026, 8, 10)),
        TripTotal(LISBONA, Decimal("345.00"), date(2025, 5, 2), date(2025, 5, 6)),
    ]


def test_trip_tags_are_found_whatever_the_case() -> None:
    lines = [
        line(date(2026, 8, 3), "10.00", tag="vacanza zante"),
        line(date(2026, 8, 4), "10.00", tag="VACANZA Roma"),
        line(date(2026, 8, 5), "10.00", tag="Pre-vacanza"),  # does not start with it
    ]
    assert [t.tag for t in trip_totals(lines)] == ["VACANZA Roma", "vacanza zante"]


def test_trip_totals_leave_out_transfers_and_excluded_lines() -> None:
    lines = [
        line(date(2026, 8, 3), "100.00", tag=ZANTE),
        line(date(2026, 8, 1), "500.00", "📊 Investimenti", BANK, BROKER, tag=ZANTE),
        line(date(2026, 8, 2), "50.00", excluded=True, tag=ZANTE),
    ]
    assert trip_totals(lines) == [
        TripTotal(ZANTE, Decimal("100.00"), date(2026, 8, 3), date(2026, 8, 3))
    ]


def test_the_savings_rate_of_each_month_up_to_the_chosen_one() -> None:
    lines = [
        income(date(2026, 1, 27), "2000.00"),
        line(date(2026, 1, 9), "500.00"),
        income(date(2026, 3, 27), "2000.00"),
        line(date(2026, 3, 9), "1500.00"),
        income(date(2026, 4, 27), "2000.00"),  # after the chosen month
    ]
    assert savings_rate_by_month(lines, MARCH) == [
        (date(2026, 1, 1), Decimal("0.7500")),
        (date(2026, 2, 1), None),  # no income: no rate
        (MARCH, Decimal("0.2500")),
    ]


def test_a_month_spending_more_than_it_earns_has_a_negative_rate() -> None:
    lines = [income(date(2026, 3, 1), "1000.00"), line(date(2026, 3, 2), "1500.00")]
    assert savings_rate_by_month(lines, MARCH) == [(MARCH, Decimal("-0.5000"))]


def test_the_monthly_rates_ignore_transfers_excluded_lines_and_uncounted_categories() -> None:
    lines = [
        income(date(2026, 3, 1), "2000.00"),
        line(date(2026, 3, 2), "600.00", to_account=BROKER),  # a transfer
        line(date(2026, 3, 3), "700.00", excluded=True),
        line(date(2026, 3, 4), "800.00", "📊 Investimenti"),  # a stats-false category
        line(date(2026, 3, 5), "200.00"),
    ]
    rates = savings_rate_by_month(lines, MARCH, uncounted_categories={"📊 Investimenti"})
    assert rates == [(MARCH, Decimal("0.9000"))]


def test_an_empty_ledger_has_no_monthly_rates() -> None:
    assert savings_rate_by_month([], MARCH) == []


def test_ledger_totals_count_spending_and_income_as_panoramica_and_report_the_rest_apart() -> None:
    oct1, oct2 = date(2026, 10, 1), date(2026, 10, 2)
    lines = [
        line(oct1, "40.00"),  # a dinner: spending
        line(oct1, "10.00", from_account=None, to_account=BANK),  # a refund: income
        line(oct1, "2000.00", "💰 Stipendio", from_account=None, to_account=BANK),
        line(oct2, "5000.00", "📊 Investimenti", from_account=BROKER),  # a bond bought
        line(oct2, "300.00", "🍝 Ristoranti", excluded=True),  # left out of stats by hand
        line(oct2, "120.00", "📊 Investimenti", from_account=None, to_account=BROKER),  # coupon
        line(oct2, "700.00", "↔️ Trasferimento", to_account=BROKER),
    ]

    totals = ledger_totals(lines, {"📊 Investimenti"})

    assert totals == LedgerTotals(
        expense=Decimal("40.00"),
        income=Decimal("2010.00"),
        transfer=Decimal("700.00"),
        uncounted_expense=Decimal("5300.00"),
        uncounted_income=Decimal("120.00"),
    )
    month = month_summary(lines, oct1, FUN, None, {"📊 Investimenti"})
    assert (totals.expense, totals.income) == (month.expenses, month.income)
