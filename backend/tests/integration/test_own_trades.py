"""The one-time conversion: trades linked to Sheet lines take ownership of their own (#122)."""

import datetime as dt
from pathlib import Path

import pytest
from sqlalchemy import Engine
from sqlmodel import Session, select

from lodestar.adapters.db.engine import db_path, make_engine, migrate
from lodestar.adapters.db.tables import Instrument, Trade, Transaction
from lodestar.adapters.db.transactions_repo import TransactionRepository
from lodestar.domain.balances import balance_of
from lodestar.jobs.own_trades import main, run

EXAMPLE = Path(__file__).parents[3] / "config.example"
DAY = dt.date(2026, 10, 29)
BROKER = "Broker Orsa"


@pytest.fixture
def data(tmp_path: Path) -> Path:
    migrate(db_path(tmp_path))
    return tmp_path


def engine_of(data: Path) -> Engine:
    return make_engine(db_path(data))


def sheet_line(session: Session, cents: int, to_account: str | None = None) -> int:
    row = Transaction(
        date=DAY,
        amount_cents=cents,
        from_account=None if to_account else BROKER,
        to_account=to_account,
        category="📊 Investimenti",
        source="import",
        created_at=dt.datetime(2026, 10, 29, tzinfo=dt.UTC),
        updated_at=dt.datetime(2026, 10, 29, tzinfo=dt.UTC),
    )
    session.add(row)
    session.flush()
    assert row.id is not None
    return row.id


def instrument(session: Session, ticker: str) -> int:
    row = Instrument(ticker=ticker, isin=f"IT000000{ticker}", name=ticker,
                     asset_class="govt_bond", tax_rate="0.125", bucket="P3")  # fmt: skip
    session.add(row)
    session.flush()
    assert row.id is not None
    return row.id


def linked_trade(
    session: Session, instrument_id: int, nominal: str, line: int | None, fees: int = 0
) -> None:  # noqa: E501
    session.add(
        Trade(
            date=DAY,
            instrument_id=instrument_id,
            side="buy",
            quantity=nominal,
            price="95",
            fees_cents=fees,
            account=BROKER,
            transaction_id=line,
        )  # fmt: skip
    )


@pytest.fixture
def as_imported(data: Path) -> Path:
    """The day's purchases as the Sheet import left them: one line of 9,602.85 for two bonds
    worth 9,500.00 (the Sheet folded 102.85 more into it), linked; a third bond with no line."""
    engine = engine_of(data)
    with Session(engine) as session:
        line = sheet_line(session, 960285)
        linked_trade(session, instrument(session, "BTPA"), "6000", line)  # 5,700.00
        linked_trade(session, instrument(session, "BTPB"), "4000", line, fees=0)  # 3,800.00
        linked_trade(session, instrument(session, "BTPC"), "1000", None)  # 950.00
        session.commit()
    engine.dispose()
    return data


def broker_balance(data: Path) -> str:
    engine = engine_of(data)
    try:
        return str(balance_of(TransactionRepository(engine).totals(BROKER, DAY)))
    finally:
        engine.dispose()


def test_a_dry_run_reports_and_writes_nothing(as_imported: Path) -> None:
    before = broker_balance(as_imported)
    report = run(EXAMPLE, as_imported, apply=False)
    text = "\n".join(report.lines)
    assert report.converted == 3 and report.errors == []
    assert "al posto di: 9602.85 € da Broker Orsa" in text
    assert "differenza: 102.85 € da Broker Orsa" in text
    assert "nessuna riga del foglio" in text
    assert broker_balance(as_imported) == before
    engine = engine_of(as_imported)
    with Session(engine) as session:
        assert not any(t.owns_lines for t in session.exec(select(Trade)).all())
    engine.dispose()


def test_apply_gives_each_trade_its_lines_and_keeps_the_balance(as_imported: Path) -> None:
    before = broker_balance(as_imported)
    report = run(EXAMPLE, as_imported, apply=True)
    assert report.errors == []
    # the two bonds the Sheet line held keep the balance; the third adds its 950.00
    assert broker_balance(as_imported) == str(round(float(before) - 950, 2))
    engine = engine_of(as_imported)
    with Session(engine) as session:
        trades = session.exec(select(Trade)).all()
        assert all(t.owns_lines and t.transaction_id for t in trades)
        lines = session.exec(select(Transaction)).all()
        notes = sorted((line.amount_cents, line.note) for line in lines)
    engine.dispose()
    assert notes == [
        (10285, "Differenza tra la riga importata e le sue operazioni"),
        (95000, "Acquisto BTPC"),
        (380000, "Acquisto BTPB"),
        (570000, "Acquisto BTPA"),
    ]


def test_running_it_again_converts_nothing(as_imported: Path) -> None:
    run(EXAMPLE, as_imported, apply=True)
    report = run(EXAMPLE, as_imported, apply=True)
    assert report.converted == 0
    assert "Nessuna operazione da convertire" in report.lines[0]


def test_a_trade_matched_to_a_giroconto_gets_its_own_lines_and_the_giroconto_stays(
    data: Path,
) -> None:
    engine = engine_of(data)
    with Session(engine) as session:
        line = sheet_line(session, 95000)
        session.get(Transaction, line).to_account = "Banca Aurora"  # type: ignore[union-attr]
        linked_trade(session, instrument(session, "BTPA"), "1000", line)
        session.commit()
    engine.dispose()
    report = run(EXAMPLE, data, apply=True)
    assert report.errors == []
    assert any("non era l'acquisto" in line for line in report.lines)
    engine = engine_of(data)
    with Session(engine) as session:
        transfer = session.get(Transaction, line)
        assert transfer is not None and transfer.to_account == "Banca Aurora"  # untouched
        [trade] = session.exec(select(Trade)).all()
        assert trade.owns_lines and trade.transaction_id != line
    engine.dispose()


def test_the_command_says_how_to_apply(
    as_imported: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(["--config", str(EXAMPLE), "--data", str(as_imported)])
    assert code == 0
    assert "make own-trades ARGS=--apply" in capsys.readouterr().out
