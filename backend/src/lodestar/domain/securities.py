"""Investment movements in a broker's export, turned into what the ledger needs (issue #139).

A trade owns its ledger lines (ADR 0023), so a purchase or a sale the export shows is never an
ordinary line: when a recorded trade already moved that money it is skipped; otherwise it is
proposed as a trade, for the user to record with the trade form. A coupon or a dividend and its
withholding are one income line at the net amount; the securities account's stamp duty and a
withholding on its own are expenses. Pure: amounts, matches and names come from code.
"""

import datetime as dt
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from lodestar.domain.bank_formats import BankLine, Proposal, SecurityMovement, Skipped
from lodestar.domain.coupons import Bond, bond_calendar, held_by_account
from lodestar.domain.money import CENT
from lodestar.domain.review_notes import encode, note
from lodestar.domain.trades import Category, TradeSpec, trade_value

SETTLEMENT_BEFORE = dt.timedelta(days=2)  # a debit dated a little before the trade
SETTLEMENT_AFTER = dt.timedelta(days=7)  # the usual case: dated on the settlement day
MATURITY_WINDOW = dt.timedelta(days=10)  # a redemption arrives a few days after maturity
COUPON_WINDOW = dt.timedelta(days=7)  # credited on its date or a few days after
REDEMPTION_PRICE = Decimal("100")
QUANTITY = re.compile(r"\bQta(?:/Val\.\s*nom\.)?\s*([\d.,]+)", re.IGNORECASE)
COUPON_KEY = re.compile(r"\bsu\s+(.+)$", re.IGNORECASE)  # "Ced.su 2.500,000 BTP-15NV32 2,5%"
ISIN = re.compile(r"\b[A-Z]{2}[A-Z0-9]{9}\d\b")
INCOME = {"coupon": "couponTax", "dividend": "dividendTax"}  # gross → its withholding
# A coupon the bond calendar does not expect: check the bond and the amount.
CALENDAR_NOTE = encode([note("coupon_not_in_calendar")])

# (day, gross amount) → the bond's name, when the bond calendar expects that coupon
CouponLookup = Callable[[dt.date, Decimal], str | None]


@dataclass(frozen=True)
class RecordedTrade:
    id: int
    day: dt.date
    account: str
    total: Decimal  # signed, on the account: a buy is negative (value + accrued + fees + taxes)


@dataclass(frozen=True)
class KnownInstrument:
    id: int
    name: str
    isin: str | None
    maturity: dt.date | None  # bonds only


@dataclass(frozen=True)
class SecurityCategories:
    cash: Category  # a proposed trade's cash line, until the trade replaces it
    fees: Category  # the securities account's stamp duty
    taxes: Category  # a withholding without its income
    coupons: Category | None  # None: not configured, the model suggests one (#137)


@dataclass(frozen=True)
class SecurityPlan:
    lines: list[BankLine]  # to draft
    skipped: list[Skipped]  # already recorded as trades, or a withholding in its income's net


def signed_total(spec: TradeSpec, asset_class: str) -> Decimal:
    """What a recorded trade moved on its account, as the bank shows it: a buy takes value,
    accrued interest, fees and taxes out; a sale brings value and accrued in, less the rest."""
    value = trade_value(spec.quantity, spec.price, asset_class) + spec.accrued_interest
    costs = spec.fees + spec.taxes
    return -(value + costs) if spec.side == "buy" else value - costs


def coupon_lookup(bonds: Sequence[Bond], trades: Sequence[TradeSpec], account: str) -> CouponLookup:
    """The bond calendar as of a coupon's day, for what `account` held then: the bond whose
    coupon falls in the week before, gross within a cent, or None."""

    def expected(day: dt.date, gross: Decimal) -> str | None:
        held = held_by_account(t for t in trades if t.account == account and t.date <= day)
        due = bond_calendar(bonds, held, day - COUPON_WINDOW).coupons
        names = {c.name for c in due if c.date <= day and abs(c.gross - gross) <= CENT}
        return names.pop() if len(names) == 1 else None

    return expected


def _norm(text: str) -> str:
    return " ".join(text.casefold().split())


def _instrument(text: str, instruments: Sequence[KnownInstrument]) -> KnownInstrument | None:
    """By ISIN first, then by the longest name the text contains."""
    isins = set(ISIN.findall(text.upper()))
    by_isin = [i for i in instruments if i.isin and i.isin.upper() in isins]
    if len(by_isin) == 1:
        return by_isin[0]
    plain = _norm(text)
    named = sorted(
        (i for i in instruments if _norm(i.name) and _norm(i.name) in plain),
        key=lambda i: -len(i.name),
    )
    return named[0] if named else None


def _quantity(text: str) -> Decimal | None:
    match = QUANTITY.search(text)
    if match is None:
        return None
    try:
        value = Decimal(match[1].replace(".", "").replace(",", "."))
    except InvalidOperation:
        return None
    return value.normalize() if value > 0 else None


def _matured(
    move: SecurityMovement, instruments: Sequence[KnownInstrument]
) -> KnownInstrument | None:
    named = _instrument(move.text, instruments)
    if named is not None:
        return named
    near = [
        i for i in instruments
        if i.maturity is not None and abs(i.maturity - move.day) <= MATURITY_WINDOW
    ]  # fmt: skip
    return near[0] if len(near) == 1 else None


def _in_window(move: SecurityMovement, trade: RecordedTrade) -> bool:
    return trade.day - SETTLEMENT_BEFORE <= move.day <= trade.day + SETTLEMENT_AFTER


def _line(
    move: SecurityMovement,
    account: str,
    amount: Decimal,
    category: Category | None,
    *,
    note: str | None = None,
    exclude: bool,
    review_note: str | None = None,
    proposal: Proposal | None = None,
) -> BankLine:
    out = amount < 0
    return BankLine(
        row=move.row,
        day=move.day,
        amount=abs(amount),
        from_account=account if out else None,
        to_account=None if out else account,
        note=note or move.text,
        details=move.text,
        category=category.category if category else "",
        subcategory=category.subcategory if category else None,
        exclude_from_stats=exclude,
        review_note=review_note,
        proposal=proposal,
    )


def _key(text: str) -> str | None:
    match = COUPON_KEY.search(text)
    return _norm(match[1]) if match else None


def _pair(
    gross: SecurityMovement, taxes: list[SecurityMovement], used: set[int]
) -> SecurityMovement | None:
    """The withholding of the same day on the same holding."""
    key = _key(gross.text)
    for tax in taxes:
        if tax.row in used or tax.day != gross.day:
            continue
        other = _key(tax.text)
        if key is None or other is None or key == other:
            return tax
    return None


def plan_securities(
    movements: Sequence[SecurityMovement],
    account: str,
    trades: Sequence[RecordedTrade],
    instruments: Sequence[KnownInstrument],
    categories: SecurityCategories,
    expected_coupon: CouponLookup,
) -> SecurityPlan:
    """What each investment movement of `account` becomes: skipped as a recorded trade, a trade
    proposal, an income line, or an expense."""
    lines: list[BankLine] = []
    skipped: list[Skipped] = []
    taken: set[int] = set()
    used: set[int] = set()  # withholdings paired with their income
    for move in movements:
        if move.kind not in ("trade", "redemption"):
            continue
        matches = sorted(
            (t for t in trades
             if t.id not in taken and t.account == account and t.total == move.amount
             and _in_window(move, t)),
            key=lambda t: (abs(t.day - move.day), t.id),
        )  # fmt: skip
        if matches:
            taken.add(matches[0].id)
            skipped.append(Skipped(move.row, "inTrades", matches[0].id))
            continue
        side = "sell" if move.amount > 0 else "buy"
        if move.kind == "redemption":
            bond = _matured(move, instruments)
            proposal = Proposal(
                "redemption", "sell", bond.id if bond else None, move.amount, REDEMPTION_PRICE
            )
        else:
            found = _instrument(move.text, instruments)
            proposal = Proposal(
                "trade", side, found.id if found else None, _quantity(move.text), None
            )
        lines.append(_line(move, account, move.amount, categories.cash, exclude=True,
                           proposal=proposal))  # fmt: skip

    for gross_kind, tax_kind in INCOME.items():
        taxes = [m for m in movements if m.kind == tax_kind]
        for move in (m for m in movements if m.kind == gross_kind):
            tax = _pair(move, taxes, used)
            net = move.amount + (tax.amount if tax else 0)
            if tax is not None:
                used.add(tax.row)
                skipped.append(Skipped(tax.row, "inNet"))
            note, review = None, None
            if gross_kind == "coupon":
                name = expected_coupon(move.day, move.amount)
                note = f"Cedola {name}" if name else None
                review = None if name else CALENDAR_NOTE
            lines.append(
                _line(move, account, net, categories.coupons, note=note, exclude=True,
                      review_note=review)
            )  # fmt: skip

    for move in movements:
        if move.kind == "stampDuty":
            lines.append(_line(move, account, move.amount, categories.fees, exclude=False))
        elif move.kind in INCOME.values() and move.row not in used:
            lines.append(_line(move, account, move.amount, categories.taxes, exclude=False))
    return SecurityPlan(
        sorted(lines, key=lambda line: line.row), sorted(skipped, key=lambda s: s.row)
    )
