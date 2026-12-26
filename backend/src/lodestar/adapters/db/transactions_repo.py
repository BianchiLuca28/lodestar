"""Transactions in SQLite."""

import builtins
import unicodedata
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Literal

from sqlalchemy import Engine, func, or_
from sqlmodel import Session, col, select
from sqlmodel.sql.expression import SelectOfScalar

from lodestar.adapters.db.tables import BalanceCheck, Trade, Transaction
from lodestar.domain.balances import AccountTotals
from lodestar.domain.errors import Conflict, NotFound
from lodestar.domain.ledger import LineInput
from lodestar.domain.money import from_cents, to_cents


@dataclass(frozen=True)
class Filters:
    date_from: date | None = None
    date_to: date | None = None
    account: str | None = None
    category: str | None = None
    tag: str | None = None
    q: str | None = None
    # Categories the text also matches (the agents' query_ledger, #263); Movimenti passes none.
    q_categories: tuple[str, ...] = ()


SortKey = Literal["date", "amount", "account", "category", "note", "tag"]


@dataclass(frozen=True)
class Sort:
    """A Movimenti column and direction (#87); the default is newest first."""

    key: SortKey = "date"
    descending: bool = True


NEWEST_FIRST = Sort()  # Movimenti's default order
OLDEST_FIRST = Sort("date", descending=False)  # the export's default order


def text_key(value: str) -> str:
    """Text as the user reads it: no leading emoji, case or accents ("🚙 Àuto" → "auto")."""
    start = next((i for i, ch in enumerate(value) if ch.isalnum()), len(value))
    plain = unicodedata.normalize("NFKD", value[start:])
    return "".join(ch for ch in plain if not unicodedata.combining(ch)).casefold()


def _sort_value(row: Transaction, key: SortKey) -> object:
    """The value a row sorts by; None for an empty one, which always goes last."""
    match key:
        case "date":
            return row.date
        case "amount":
            return row.amount_cents
        case "account":
            account = row.from_account or row.to_account
            return text_key(account) if account else None
        case "category":
            return (text_key(row.category), text_key(row.subcategory or ""))
        case "note" | "tag":
            text = getattr(row, key)
            return text_key(text) if text else None


def sorted_rows(rows: Sequence[Transaction], sort: Sort) -> list[Transaction]:
    """Sorted in Python, not SQL, so text compares the way the user reads it. Ties keep the
    id order in the same direction, so paging never skips or repeats a row."""
    filled = [r for r in rows if _sort_value(r, sort.key) is not None]
    empty = [r for r in rows if _sort_value(r, sort.key) is None]
    filled.sort(key=lambda r: (_sort_value(r, sort.key), r.id), reverse=sort.descending)
    empty.sort(key=lambda r: r.id or 0, reverse=sort.descending)
    return filled + empty


def _apply(line: LineInput, row: Transaction) -> None:
    row.date = line.date
    row.amount_cents = to_cents(line.amount)
    row.from_account = line.from_account or None
    row.to_account = line.to_account or None
    row.category = line.category
    row.subcategory = line.subcategory or None
    row.note = line.note or None
    row.tag = line.tag or None
    row.exclude_from_stats = line.exclude_from_stats


def edit_row(row: Transaction, line: LineInput) -> None:
    """An existing line takes new values; an edit moves updated_at past created_at."""
    _apply(line, row)
    row.updated_at = datetime.now(UTC)


def _filtered(filters: Filters) -> SelectOfScalar[Transaction]:
    query = select(Transaction)
    if filters.date_from:
        query = query.where(Transaction.date >= filters.date_from)
    if filters.date_to:
        query = query.where(Transaction.date <= filters.date_to)
    if filters.account:
        query = query.where(
            or_(
                col(Transaction.from_account) == filters.account,
                col(Transaction.to_account) == filters.account,
            )
        )
    if filters.category:
        query = query.where(Transaction.category == filters.category)
    if filters.tag:
        query = query.where(Transaction.tag == filters.tag)
    if filters.q:
        pattern = f"%{filters.q.lower()}%"
        query = query.where(
            or_(
                func.lower(col(Transaction.note)).like(pattern),
                func.lower(col(Transaction.subcategory)).like(pattern),
                col(Transaction.category).in_(filters.q_categories),
            )
        )
    return query


def new_row(line: LineInput, source: str) -> Transaction:
    """Every new ledger line: updated_at starts equal to created_at (#92)."""
    now = datetime.now(UTC)
    row = Transaction(
        date=line.date,
        amount_cents=0,
        category=line.category,
        source=source,
        created_at=now,
        updated_at=now,
    )
    _apply(line, row)
    return row


def _owning_trades(ids: Collection[int]) -> SelectOfScalar[Trade]:
    return select(Trade).where(
        or_(
            col(Trade.transaction_id).in_(ids),
            col(Trade.fees_transaction_id).in_(ids),
            col(Trade.taxes_transaction_id).in_(ids),
        )
    )


def _refuse_trade_line(session: Session, transaction_id: int) -> None:
    """A trade's lines change only through the trade (ADR 0023)."""
    if session.exec(_owning_trades([transaction_id])).first() is not None:
        raise Conflict("error.tradeLine", "this line belongs to a trade: change it on Portafoglio")


class TransactionRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def list(
        self, filters: Filters, limit: int, offset: int, sort: Sort = NEWEST_FIRST
    ) -> tuple[builtins.list[Transaction], int]:
        """One page of the filtered ledger in the chosen order, and how many lines match.

        The whole filtered ledger is sorted, not just the page: a few hundred rows a year.
        """
        rows = self.all_matching(filters, sort)
        return rows[offset : offset + limit], len(rows)

    def all_matching(
        self, filters: Filters, sort: Sort = OLDEST_FIRST
    ) -> builtins.list[Transaction]:
        """Every matching line in the given order; oldest first by default (an export)."""
        with Session(self._engine) as session:
            return sorted_rows(session.exec(_filtered(filters)).all(), sort)

    def get(self, transaction_id: int) -> Transaction:
        with Session(self._engine) as session:
            row = session.get(Transaction, transaction_id)
        if row is None:
            raise NotFound(f"transaction {transaction_id} not found")
        return row

    def totals(self, account: str, until: date) -> AccountTotals:
        """Money in and out of an account up to and including a date (implements LedgerTotals)."""

        def total(side: str) -> int:
            column = col(getattr(Transaction, side))
            query = select(func.coalesce(func.sum(Transaction.amount_cents), 0)).where(
                column == account, Transaction.date <= until
            )
            with Session(self._engine) as session:
                return int(session.exec(query).one())

        return AccountTotals(from_cents(total("to_account")), from_cents(total("from_account")))

    def count(self) -> int:
        with Session(self._engine) as session:
            return session.exec(select(func.count()).select_from(Transaction)).one()

    def tags(self) -> builtins.list[str]:
        """Every tag on a ledger line, sorted."""
        with Session(self._engine) as session:
            found = session.exec(
                select(Transaction.tag).where(col(Transaction.tag).is_not(None)).distinct()
            )
            return sorted(t for t in found if t)

    def used_subcategories(self) -> dict[str, builtins.list[str]]:  # `list` is a method here
        """Per category, the subcategories the user has used, most used first."""
        uses = func.count().label("uses")
        query = (
            select(Transaction.category, Transaction.subcategory, uses)
            .where(col(Transaction.subcategory).is_not(None), Transaction.subcategory != "")
            .group_by(col(Transaction.category), col(Transaction.subcategory))
            .order_by(col(Transaction.category), uses.desc(), col(Transaction.subcategory))
        )
        used: dict[str, builtins.list[str]] = {}
        with Session(self._engine) as session:
            for category, subcategory, _ in session.exec(query).all():
                if subcategory:
                    used.setdefault(category, []).append(subcategory)
        return used

    def add(self, line: LineInput, source: str) -> Transaction:
        row = new_row(line, source)
        with Session(self._engine) as session:
            session.add(row)
            session.commit()
            session.refresh(row)
        return row

    def add_many(self, lines: Sequence[LineInput], source: str) -> int:
        """Insert every line in one database transaction: all or nothing."""
        with Session(self._engine) as session:
            session.add_all([new_row(line, source) for line in lines])
            session.commit()
        return len(lines)

    def update(self, transaction_id: int, line: LineInput) -> Transaction:
        with Session(self._engine) as session:
            row = session.get(Transaction, transaction_id)
            if row is None:
                raise NotFound(f"transaction {transaction_id} not found")
            _refuse_trade_line(session, transaction_id)
            _apply(line, row)
            row.updated_at = datetime.now(UTC)  # an edit moves it past created_at
            session.add(row)
            session.commit()
            session.refresh(row)
        return row

    def trades_of(self, ids: Collection[int]) -> dict[int, int]:
        """For the lines among `ids` that a trade owns, that trade's id."""
        with Session(self._engine) as session:
            owners: dict[int, int] = {}
            for trade in session.exec(_owning_trades(ids)).all():
                assert trade.id is not None
                for line in (trade.transaction_id, trade.fees_transaction_id,
                             trade.taxes_transaction_id):  # fmt: skip
                    if line is not None:
                        owners[line] = trade.id
            return owners

    def delete(self, transaction_id: int) -> None:
        with Session(self._engine) as session:
            row = session.get(Transaction, transaction_id)
            if row is None:
                raise NotFound(f"transaction {transaction_id} not found")
            linked = session.exec(
                select(BalanceCheck).where(BalanceCheck.adjustment_transaction_id == transaction_id)
            ).first()
            if linked is not None:
                raise Conflict(
                    "error.linkedToBalanceCheck",
                    "this line is the adjustment of a balance check",
                )
            _refuse_trade_line(session, transaction_id)
            session.delete(row)
            session.commit()


def to_line(row: Transaction) -> LineInput:
    """A stored row as the domain sees it."""
    return LineInput(
        date=row.date,
        amount=from_cents(row.amount_cents),
        from_account=row.from_account,
        to_account=row.to_account,
        category=row.category,
        subcategory=row.subcategory,
        note=row.note,
        tag=row.tag,
        exclude_from_stats=row.exclude_from_stats,
    )
