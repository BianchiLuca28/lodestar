"""updated_at starts equal to created_at and moves with every edit (issues #90, #92).

Stored only: not shown, not in the API response, not exported.
"""

import csv
import io
import sqlite3
from contextlib import closing
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from lodestar.adapters.db.balance_checks_repo import BalanceCheckRepository
from lodestar.adapters.db.drafts_repo import DraftRepository
from lodestar.adapters.db.engine import downgrade_to, make_engine, migrate
from lodestar.adapters.db.initial_import_repo import write_import
from lodestar.config.catalog import catalog_of
from lodestar.domain.ledger import LineInput

URL = "/api/transactions"


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


def line(note: str = "pizza", amount: str = "12.50") -> LineInput:
    return LineInput(
        date=date(2026, 3, 14),
        amount=Decimal(amount),
        from_account="Banca Aurora",
        to_account=None,
        category="🍝 Ristoranti",
        subcategory="Pizzeria",
        note=note,
        tag=None,
        exclude_from_stats=False,
    )


def add(client: TestClient) -> int:
    body = {
        "date": "2026-03-14",
        "amount": "12.50",
        "from_account": "Banca Aurora",
        "category": "🍝 Ristoranti",
        "subcategory": "Pizzeria",
        "note": "pizza",
    }
    response = client.post(URL, json=body)
    assert response.status_code == 201, response.text
    return int(response.json()["id"])


def stamps(db: Path) -> dict[str, tuple[Any, Any]]:
    """note → (created_at, updated_at) for every ledger line."""
    with closing(sqlite3.connect(db)) as conn:
        rows = conn.execute("SELECT note, created_at, updated_at FROM transactions").fetchall()
    return {note: (created, updated) for note, created, updated in rows}


def test_every_new_line_starts_with_updated_at_equal_to_created_at(
    app: FastAPI, client: TestClient
) -> None:
    add(client)  # by hand
    drafts = DraftRepository(app.state.engine)
    draft_id = drafts.create([line("caffè", "3.00")], "telegram", "caffè 3").draft.id
    assert draft_id is not None
    drafts.approve(draft_id, catalog_of(app.state.config))  # an approved draft
    BalanceCheckRepository(app.state.engine).record(  # a balance adjustment
        "Banca Aurora",
        date(2026, 3, 15),
        Decimal("100.00"),
        Decimal("90.00"),
        LineInput(
            date=date(2026, 3, 15),
            amount=Decimal("10.00"),
            from_account=None,
            to_account="Banca Aurora",
            category="❓ Varie",
            subcategory=None,
            note="Riallineamento saldo",
            tag=None,
            exclude_from_stats=True,
        ),
    )

    found = stamps(app.state.db_path)
    assert set(found) == {"pizza", "caffè", "Riallineamento saldo"}
    for created, updated in found.values():
        assert updated == created


def test_imported_lines_take_the_form_timestamp_for_both(app: FastAPI) -> None:
    form_time = datetime(2025, 12, 1, 9, 30, tzinfo=UTC)
    write_import(app.state.engine, [line("dal form")], [form_time], [], [], [], [])
    created, updated = stamps(app.state.db_path)["dal form"]
    assert created == updated
    assert str(created).startswith("2025-12-01 09:30")


def test_an_edit_moves_it_past_created_at(app: FastAPI, client: TestClient) -> None:
    line_id = add(client)
    assert client.patch(f"{URL}/{line_id}", json={"note": "edited"}).status_code == 200
    created, first = stamps(app.state.db_path)["edited"]
    assert first > created  # "ever edited?" is updated_at > created_at

    assert client.patch(f"{URL}/{line_id}", json={"note": "edited again"}).status_code == 200
    assert stamps(app.state.db_path)["edited again"][1] > first


def test_a_rejected_edit_leaves_it_unchanged(app: FastAPI, client: TestClient) -> None:
    line_id = add(client)
    before = stamps(app.state.db_path)["pizza"]
    assert client.patch(f"{URL}/{line_id}", json={"category": "Pizza"}).status_code == 422
    assert stamps(app.state.db_path)["pizza"] == before


def test_it_is_not_in_the_api_nor_in_the_export(client: TestClient) -> None:
    line_id = add(client)
    client.patch(f"{URL}/{line_id}", json={"note": "edited"})
    assert "updated_at" not in client.get(URL).json()["items"][0]
    exported = client.get(f"{URL}/export", params={"format": "csv"}).text
    assert "updated_at" not in next(csv.reader(io.StringIO(exported)))


def test_the_migration_fills_lines_left_empty_by_0011(tmp_path: Path) -> None:
    db = tmp_path / "lodestar.db"
    migrate(db)
    engine = make_engine(db)
    write_import(engine, [line("vecchia")], [datetime(2025, 12, 1, tzinfo=UTC)], [], [], [], [])
    downgrade_to(db, "0015")  # 0016: trades' own lines
    with closing(sqlite3.connect(db)) as conn:  # the database as 0011 left it
        conn.execute("UPDATE transactions SET updated_at = NULL")
        conn.execute("DROP TABLE prices")
        conn.execute("ALTER TABLE instruments DROP COLUMN price_symbol")
        conn.execute("UPDATE alembic_version SET version_num = '0011'")
        conn.commit()
    migrate(db)
    created, updated = stamps(db)["vecchia"]
    assert updated == created
    with closing(sqlite3.connect(db)) as conn:
        empty = conn.execute("SELECT count(*) FROM transactions WHERE updated_at IS NULL")
        assert empty.fetchone()[0] == 0
