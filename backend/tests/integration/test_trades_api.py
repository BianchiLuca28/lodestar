"""Portafoglio's trades: preview, add with their ledger lines, log, delete (issue #102)."""

import datetime as dt
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session

from lodestar.adapters.db.tables import BalanceCheck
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
    assert (trade["value"], trade["account"]) == ("9245.00", "Broker Orsa")
    written = sorted((line["amount"], line["category"], line["trade_id"]) for line in lines(client))
    assert written == [
        ("2.95", "🏦 Banca", trade["id"]),
        ("9280.12", "📊 Investimenti", trade["id"]),
    ]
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


def test_movimenti_cannot_edit_or_delete_a_trades_line(client: TestClient, vwce: int) -> None:
    add(client, etf(vwce, "buy", "1"))
    [line] = lines(client)
    assert error(client.delete(f"/api/transactions/{line['id']}"))[:2] == (409, "error.tradeLine")
    edited = client.patch(f"/api/transactions/{line['id']}", json={"amount": "1.00"})
    assert error(edited)[:2] == (409, "error.tradeLine")
    assert lines(client)[0]["amount"] == "120.00"


def test_a_trade_whose_line_a_balance_check_uses_cannot_be_deleted(
    app: FastAPI, client: TestClient, vwce: int
) -> None:
    trade = add(client, etf(vwce, "buy", "1"))
    [line] = lines(client)
    with Session(app.state.engine) as session:
        session.add(
            BalanceCheck(
                account="Broker Orsa",
                date=TODAY,
                real_balance_cents=0,
                computed_balance_cents=0,
                adjustment_transaction_id=line["id"],
                created_at=dt.datetime.now(dt.UTC),
            )
        )
        session.commit()
    assert error(client.delete(f"{URL}/{trade['id']}"))[:2] == (
        409,
        "error.tradeLinkedToBalanceCheck",
    )


def test_editing_a_trade_rewrites_its_lines(client: TestClient, btp: int) -> None:
    trade = add(client, bond_buy(btp))
    edited = client.put(f"{URL}/{trade['id']}", json=bond_buy(btp, price="93", fees="0"))
    assert edited.status_code == 200, edited.text
    assert (edited.json()["id"], edited.json()["value"]) == (trade["id"], "9300.00")
    [cash] = lines(client)  # the fee line went with the fees
    assert (cash["amount"], cash["trade_id"]) == ("9335.12", trade["id"])
    assert [t["price"] for t in client.get(URL).json()] == ["93"]


def test_an_edit_is_previewed_and_checked_without_the_trade_itself(
    client: TestClient, vwce: int
) -> None:
    buy = add(client, etf(vwce, "buy", "3", day="2026-10-05"))
    sell = add(client, etf(vwce, "sell", "3"))
    # the sell may grow to what is held without counting its old self twice...
    preview = client.post(
        f"{URL}/preview", params={"replacing": sell["id"]}, json=etf(vwce, "sell", "3", price="125")
    )
    assert preview.status_code == 200 and preview.json()["value"] == "375.00"
    # ...but not beyond it, and the buy can't shrink below what the sell needs
    too_much = client.put(f"{URL}/{sell['id']}", json=etf(vwce, "sell", "4"))
    assert error(too_much)[1] == "error.sellMoreThanHeld"
    shrunk = client.put(f"{URL}/{buy['id']}", json=etf(vwce, "buy", "2", day="2026-10-05"))
    assert error(shrunk)[1] == "error.sellMoreThanHeld"


def test_editing_a_missing_trade_is_404(client: TestClient, vwce: int) -> None:
    assert client.put(f"{URL}/999", json=etf(vwce, "buy", "1")).status_code == 404


def test_an_edit_keeps_the_lines_and_adds_or_removes_only_fees_and_taxes(
    client: TestClient, vwce: int
) -> None:
    add(client, etf(vwce, "buy", "10", day="2026-10-05"))
    sale = add(client, etf(vwce, "sell", "4", fees="2.95"))

    def sale_lines() -> dict[str, dict[str, Any]]:
        return {
            line["subcategory"]: line for line in lines(client) if line["trade_id"] == sale["id"]
        }

    before = sale_lines()
    assert set(before) == {"ETF", "Commissioni"}
    edited = etf(vwce, "sell", "4", price="125", taxes="10.40")  # no fees now, taxes instead
    assert client.put(f"{URL}/{sale['id']}", json=edited).status_code == 200
    after = sale_lines()
    assert set(after) == {"ETF", "Imposte"}
    cash_before, cash_after = before["ETF"], after["ETF"]
    assert cash_after["id"] == cash_before["id"]  # the same line, changed in place
    assert cash_after["created_at"] == cash_before["created_at"]
    assert cash_after["amount"] == "500.00"
