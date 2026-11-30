"""Portafoglio's trades: preview, add with their ledger lines, log, delete (issue #102)."""

import datetime as dt
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from lodestar.adapters.db.tables import BalanceCheck, Trade, Transaction
from lodestar.api.instruments import get_today

URL = "/api/trades"
TODAY = dt.date(2026, 11, 30)


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    app.dependency_overrides[get_today] = lambda: TODAY
    return TestClient(app)


def instrument(client: TestClient, **body: Any) -> int:
    response = client.post("/api/instruments", json=body)
    assert response.status_code == 201, response.text
    instrument_id: int = response.json()["id"]
    return instrument_id


@pytest.fixture
def btp(client: TestClient) -> int:
    return instrument(
        client,
        isin="IT0005494239",
        name="BTP 15/11/2032",
        asset_class="govt_bond",
        bucket="P3",
        maturity="2032-11-15",
    )


@pytest.fixture
def vwce(client: TestClient) -> int:
    return instrument(
        client, isin="IE00BK5BQT80", name="VWCE", asset_class="equity_etf", bucket="P4"
    )


def bond_buy(btp: int, **change: Any) -> dict[str, Any]:
    return {
        "date": "2026-10-29",
        "instrument_id": btp,
        "side": "buy",
        "quantity": "10000",
        "price": "92.45",
        "accrued_interest": "35.12",
        "fees": "2.95",
    } | change


def etf(vwce: int, side: str, quantity: str, day: str = "2026-11-03", **change: Any) -> dict:  # type: ignore[type-arg]
    return {
        "date": day,
        "instrument_id": vwce,
        "side": side,
        "quantity": quantity,
        "price": "120",
    } | change


def lines(client: TestClient) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = client.get("/api/transactions").json()["items"]
    return items


def add(client: TestClient, body: dict[str, Any]) -> dict[str, Any]:
    response = client.post(URL, json=body)
    assert response.status_code == 201, response.text
    result: dict[str, Any] = response.json()
    return result


def error(response: Any) -> tuple[int, str, str | None]:
    body = response.json()
    return response.status_code, body["key"], body.get("field")


def test_preview_shows_the_lines_and_writes_nothing(client: TestClient, btp: int) -> None:
    body = client.post(f"{URL}/preview", json=bond_buy(btp)).json()
    assert body["value"] == "9245.00"
    assert body["linked"] is None
    cash, fees = body["lines"]
    assert cash == {
        "kind": "cash",
        "date": "2026-10-29",
        "amount": "9280.12",
        "from_account": "Broker Orsa",  # settings → portfolio.trade_account
        "to_account": None,
        "category": "📊 Investimenti",
        "subcategory": "Bond",
        "note": "Acquisto BTP 15/11/2032",
        "exclude_from_stats": True,
    }
    assert (fees["kind"], fees["amount"], fees["category"], fees["exclude_from_stats"]) == (
        "fees",
        "2.95",
        "🏦 Banca",
        False,
    )
    assert client.get(URL).json() == [] and lines(client) == []


def test_a_buy_writes_the_trade_its_cash_and_fee_lines(client: TestClient, btp: int) -> None:
    trade = add(client, bond_buy(btp))
    assert (trade["value"], trade["owns_lines"], trade["account"]) == (
        "9245.00",
        True,
        "Broker Orsa",
    )
    written = sorted((line["amount"], line["category"]) for line in lines(client))
    assert written == [("2.95", "🏦 Banca"), ("9280.12", "📊 Investimenti")]
    assert client.get("/api/positions").json()["positions"][0]["quantity"] == "10000"


def test_a_sell_receives_cash_and_pays_fees_and_taxes(client: TestClient, vwce: int) -> None:
    add(client, etf(vwce, "buy", "10", day="2026-10-05"))
    add(client, etf(vwce, "sell", "4", fees="2.95", taxes="10.40"))
    sale = [line for line in lines(client) if line["date"] == "2026-11-03"]
    by_category = {(line["category"], line["subcategory"]): line for line in sale}
    cash = by_category[("📊 Investimenti", "ETF")]
    assert (cash["amount"], cash["from_account"], cash["to_account"]) == (
        "480.00",
        None,
        "Broker Orsa",
    )
    assert by_category[("🏦 Banca", "Imposte")]["amount"] == "10.40"
    assert by_category[("🏦 Banca", "Commissioni")]["amount"] == "2.95"


def test_no_fees_no_fee_line(client: TestClient, vwce: int) -> None:
    add(client, etf(vwce, "buy", "1"))
    assert len(lines(client)) == 1


def test_the_log_is_newest_first(client: TestClient, vwce: int) -> None:
    add(client, etf(vwce, "buy", "1", day="2026-10-05"))
    add(client, etf(vwce, "buy", "2", day="2026-11-03"))
    assert [t["quantity"] for t in client.get(URL).json()] == ["2", "1"]


def test_selling_more_than_held_is_refused(client: TestClient, vwce: int) -> None:
    add(client, etf(vwce, "buy", "3", day="2026-11-03"))
    assert error(client.post(URL, json=etf(vwce, "sell", "4"))) == (
        422,
        "error.sellMoreThanHeld",
        "quantity",
    )
    # nor before the buy
    early = etf(vwce, "sell", "1", day="2026-11-02")
    assert error(client.post(URL, json=early))[1] == "error.sellMoreThanHeld"


@pytest.mark.parametrize(
    ("change", "key", "field"),
    [
        ({"instrument_id": 999}, "error.unknownInstrument", "instrument_id"),
        ({"account": "Banca Fantasma"}, "error.unknownAccount", "account"),
        ({"date": "2026-12-01"}, "error.futureDate", "date"),
        ({"taxes": "1"}, "error.taxesSellsOnly", "taxes"),
    ],
)
def test_invalid_trades_name_the_field(
    client: TestClient,
    btp: int,
    change: dict,
    key: str,
    field: str,  # type: ignore[type-arg]
) -> None:
    assert error(client.post(URL, json=bond_buy(btp, **change))) == (422, key, field)


def test_deleting_a_trade_deletes_its_lines(client: TestClient, btp: int) -> None:
    trade = add(client, bond_buy(btp))
    assert client.delete(f"{URL}/{trade['id']}").status_code == 204
    assert client.get(URL).json() == [] and lines(client) == []


def test_a_buy_a_later_sell_needs_cannot_be_deleted(client: TestClient, vwce: int) -> None:
    buy = add(client, etf(vwce, "buy", "3", day="2026-10-05"))
    add(client, etf(vwce, "sell", "2"))
    assert error(client.delete(f"{URL}/{buy['id']}"))[:2] == (409, "error.tradeNeededBySell")


def test_a_trade_line_cannot_be_deleted_alone_in_movimenti(client: TestClient, vwce: int) -> None:
    add(client, etf(vwce, "buy", "1"))
    [line] = lines(client)
    response = client.delete(f"/api/transactions/{line['id']}")
    assert error(response)[:2] == (409, "error.linkedToTrade")


def test_a_trade_whose_line_a_balance_check_uses_cannot_be_deleted(
    app: FastAPI, client: TestClient, vwce: int
) -> None:
    trade = add(client, etf(vwce, "buy", "1"))
    with Session(app.state.engine) as session:
        session.add(
            BalanceCheck(
                account="Broker Orsa",
                date=TODAY,
                real_balance_cents=0,
                computed_balance_cents=0,
                adjustment_transaction_id=trade["transaction_id"],
                created_at=dt.datetime.now(dt.UTC),
            )
        )
        session.commit()
    assert error(client.delete(f"{URL}/{trade['id']}"))[:2] == (
        409,
        "error.tradeLinkedToBalanceCheck",
    )


def manual_line(client: TestClient, **change: Any) -> int:
    body = {
        "date": "2026-11-04",
        "amount": "122.95",
        "from_account": "Broker Orsa",
        "category": "📊 Investimenti",
        "subcategory": "ETF",
    } | change
    response = client.post("/api/transactions", json=body)
    assert response.status_code == 201, response.text
    line_id: int = response.json()["id"]
    return line_id


def test_a_trade_already_in_the_ledger_links_and_writes_nothing(
    app: FastAPI, client: TestClient, vwce: int
) -> None:
    line_id = manual_line(client)
    body = etf(vwce, "buy", "1", fees="2.95", linked_transaction_id=line_id)
    preview = client.post(f"{URL}/preview", json=body).json()
    assert preview["lines"] == []
    assert (preview["linked"]["id"], preview["linked"]["amount"]) == (line_id, "122.95")

    trade = add(client, body)
    assert (trade["owns_lines"], trade["transaction_id"], trade["fees"]) == (False, line_id, "2.95")
    assert len(lines(client)) == 1  # only the line that was already there

    assert client.delete(f"{URL}/{trade['id']}").status_code == 204
    assert [line["id"] for line in lines(client)] == [line_id]  # it stays


def test_a_link_must_move_money_the_right_way(client: TestClient, vwce: int) -> None:
    into = manual_line(client, from_account=None, to_account="Broker Orsa", category="💰 Stipendio",
                       subcategory="Mensilità")  # fmt: skip
    body = etf(vwce, "buy", "1", linked_transaction_id=into)
    assert error(client.post(URL, json=body)) == (422, "error.invalidLink", "linked_transaction_id")


def test_lines_that_can_be_linked_closest_first(client: TestClient) -> None:
    near = manual_line(client, date="2026-11-04")
    far = manual_line(client, date="2026-11-09")
    manual_line(client, date="2026-11-20")  # over a week away
    manual_line(client, from_account="Banca Aurora")  # another account
    found = client.get(f"{URL}/linkable", params={"date": "2026-11-03", "side": "buy"}).json()
    assert [line["id"] for line in found] == [near, far]


def test_deleting_an_imported_line_unlinks_its_trade(
    app: FastAPI, client: TestClient, vwce: int
) -> None:
    line_id = manual_line(client)
    with Session(app.state.engine) as session:  # as the initial import links them
        session.add(
            Trade(
                date=dt.date(2026, 11, 4),
                instrument_id=vwce,
                side="buy",
                quantity="1",
                price="120",
                account="Broker Orsa",
                transaction_id=line_id,
            )
        )
        session.commit()
    assert client.delete(f"/api/transactions/{line_id}").status_code == 204
    with Session(app.state.engine) as session:
        trade = session.exec(select(Trade)).one()
        assert trade.transaction_id is None
        assert session.get(Transaction, line_id) is None


def test_a_line_another_trade_wrote_cannot_be_linked(client: TestClient, vwce: int) -> None:
    first = add(client, etf(vwce, "buy", "1"))
    body = etf(vwce, "buy", "1", linked_transaction_id=first["transaction_id"])
    assert error(client.post(URL, json=body))[1] == "error.invalidLink"
    found = client.get(f"{URL}/linkable", params={"date": "2026-11-03", "side": "buy"}).json()
    assert found == []
