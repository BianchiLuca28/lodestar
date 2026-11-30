"""One-time conversion: trades imported before ADR 0023 take ownership of their ledger lines.

Each such trade linked to the Sheet line that held its money (one line could hold several
trades). Here each trade gets its own lines, the Sheet line goes, and whatever it held beyond
them becomes a difference line, so no balance moves. A trade with no Sheet line, or matched to
a line that wasn't its purchase (a giroconto, a balance check's adjustment: the old import could
pick those), gets its lines, which do move its account's balance: the report lists them. All or
nothing; run it once, then #123 removes this module.

Usage: python -m lodestar.jobs.own_trades [--apply] [--config DIR] [--data DIR]
"""

import argparse
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

from sqlmodel import Session, col, select

from lodestar.adapters.db.engine import db_path, make_engine, migrate
from lodestar.adapters.db.tables import BalanceCheck, Instrument, Trade, Transaction
from lodestar.adapters.db.trades_repo import write_trade
from lodestar.adapters.db.transactions_repo import new_row, to_line
from lodestar.config.catalog import trade_categories_of
from lodestar.config.loader import ConfigError, load_config
from lodestar.domain.ledger import LineInput
from lodestar.domain.money import from_cents
from lodestar.domain.trades import TradeLines, TradeSpec, difference_line, trade_lines

EXIT_OK, EXIT_INVALID = 0, 1


@dataclass
class Report:
    lines: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    converted: int = 0


def _spec(row: Trade) -> TradeSpec:
    return TradeSpec(
        date=row.date,
        instrument_id=row.instrument_id,
        side=row.side,
        quantity=Decimal(row.quantity),
        price=Decimal(row.price),
        account=row.account,
        accrued_interest=from_cents(row.accrued_interest_cents),
        fees=from_cents(row.fees_cents),
        taxes=from_cents(row.taxes_cents),
    )


def _is_transfer(row: Transaction) -> bool:
    return row.from_account is not None and row.to_account is not None


def _describe(line: LineInput) -> str:
    direction = f"da {line.from_account}" if line.from_account else f"su {line.to_account}"
    sub = f" › {line.subcategory}" if line.subcategory else ""
    return f"{line.amount} € {direction} ({line.category}{sub})"


def convert(session: Session, config_dir: Path, apply: bool) -> Report:
    """Converts every trade that doesn't own its lines; writes only when `apply`."""
    config = load_config(config_dir)
    categories = trade_categories_of(config)
    difference_category = config.settings.ledger.adjustment_category
    report = Report()
    unowned = session.exec(
        select(Trade, Instrument)
        .join(Instrument, col(Instrument.id) == col(Trade.instrument_id))
        .where(col(Trade.owns_lines).is_(False))
        .order_by(col(Trade.date), col(Trade.id))
    ).all()
    if not unowned:
        report.lines.append(
            "Nessuna operazione da convertire: ognuna possiede già i suoi movimenti."
        )
        return report

    groups: dict[int, list[tuple[Trade, Instrument]]] = {}  # by Sheet line; < 0: none
    for trade, instrument in unowned:
        key = trade.transaction_id if trade.transaction_id is not None else -(trade.id or 0)
        groups.setdefault(key, []).append((trade, instrument))

    adjustments = {
        b.adjustment_transaction_id
        for b in session.exec(select(BalanceCheck)).all()
        if b.adjustment_transaction_id is not None
    }
    for key, members in groups.items():
        owned: list[TradeLines] = [
            trade_lines(_spec(t), i.name, i.asset_class, categories) for t, i in members
        ]
        names = ", ".join(f"{i.ticker or i.name} {t.side} {t.quantity} @ {t.price}"
                          for t, i in members)  # fmt: skip
        first = members[0][0]
        report.lines.append(f"{first.date:%d/%m/%Y} {first.account}: {names}")
        sheet = session.get(Transaction, key) if key > 0 else None
        gap: LineInput | None = None
        if sheet is not None and (_is_transfer(sheet) or sheet.id in adjustments):
            # The old import matched the day's largest line, even a giroconto or a balance
            # check's adjustment: that line was never the purchase, so it stays as it is.
            report.lines.append(
                f"  la riga abbinata non era l'acquisto ({_describe(to_line(sheet))}):"
                " resta com'è; movimenti nuovi, il saldo cambia"
            )
            sheet = None
        elif sheet is None:
            report.lines.append("  nessuna riga del foglio: movimenti nuovi, il saldo cambia")
        else:
            gap = difference_line(to_line(sheet), first.account, owned, difference_category)
            report.lines.append(f"  al posto di: {_describe(to_line(sheet))}")
        for lines in owned:
            report.lines.extend(f"  + {_describe(line)}" for line in lines.all())
        if gap is not None:
            report.lines.append(f"  + differenza: {_describe(gap)}")
        if apply:
            for (trade, _), lines in zip(members, owned, strict=True):
                write_trade(session, trade, _spec(trade), lines, "import")
            if sheet is not None:
                session.flush()
                session.delete(sheet)
            if gap is not None:
                session.add(new_row(gap, "import"))
        report.converted += len(members)
    return report


def run(config_dir: Path, data_dir: Path, apply: bool) -> Report:
    db = db_path(data_dir)
    migrate(db)
    engine = make_engine(db)
    try:
        with Session(engine) as session:
            report = convert(session, config_dir, apply)
            if apply and not report.errors:
                session.commit()
            else:
                session.rollback()
        return report
    finally:
        engine.dispose()


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="write; without it, report only")
    parser.add_argument("--config", type=Path, default=Path("config"))
    parser.add_argument("--data", type=Path, default=Path("data"))
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):  # emoji in category names; Windows defaults to cp1252
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8")
    try:
        report = run(args.config, args.data, args.apply)
    except ConfigError as exc:
        print(exc, file=sys.stderr)
        return EXIT_INVALID
    print("\n".join(report.lines))
    if report.errors:
        print("\nNon convertibili (niente è stato scritto):", *report.errors, sep="\n- ")
        return EXIT_INVALID
    print()
    if args.apply:
        print(f"Convertite {report.converted} operazioni.")
    else:
        print(f"Prova: {report.converted} operazioni da convertire, niente scritto. "
              "Per applicare: make own-trades ARGS=--apply")  # fmt: skip
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
