"""Portafoglio's instruments: list, add, edit (issue #97)."""

from decimal import Decimal
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from lodestar.adapters.db.initial_import_repo import write_import
from lodestar.domain.portfolio import InstrumentInput

URL = "/api/instruments"

VWCE: dict[str, Any] = {
    "ticker": "VWCE",
    "isin": "IE00BK5BQT80",
    "name": "Vanguard FTSE All-World",
    "asset_class": "equity_etf",
    "bucket": "P4",
    "price_provider": "yfinance",
    "price_symbol": "VWCE.DE",
}

BTP: dict[str, Any] = {
    "ticker": "BTP-15NV32",
    "isin": "IT0005494239",
    "name": "BTP 15/11/2032",
    "asset_class": "govt_bond",
    "bucket": "P3",
    "price_provider": "borsa_italiana",
    "maturity": "2032-11-15",
    "coupon_kind": "fixed",
    "coupon_rate": "0.025",
    "coupon_dates": ["11-15", "05-15"],
}

STEPS = [{"start": "2029-11-15", "rate": "0.03"}, {"start": "2026-11-15", "rate": "0.02"}]


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


def add(client: TestClient, body: dict[str, Any]) -> dict[str, Any]:
    response = client.post(URL, json=body)
    assert response.status_code == 201, response.text
    result: dict[str, Any] = response.json()
    return result


def error(response: Any) -> tuple[int, str, str | None]:
    body = response.json()
    return response.status_code, body["key"], body.get("field")


def test_add_and_list(client: TestClient) -> None:
    etf = add(client, VWCE)
    bond = add(client, BTP)
    assert etf == {
        **VWCE,
        "id": etf["id"],
        "tax_rate": "0.26",
        "maturity": None,
        "coupon_kind": None,
        "coupon_rate": None,
        "coupon_dates": [],
        "coupon_steps": [],
        "last_price": None,
        "stale": False,
    }
    assert bond["coupon_dates"] == ["05-15", "11-15"]  # sorted
    assert bond["tax_rate"] == "0.125" and bond["price_symbol"] is None
    names = [i["name"] for i in client.get(URL).json()]
    assert names == ["BTP 15/11/2032", "Vanguard FTSE All-World"]  # by name


def test_imported_instruments_are_listed_with_a_manual_price(
    app: FastAPI, client: TestClient
) -> None:
    imported = InstrumentInput(
        "XEON", "LU0290358497", "Xtrackers EUR Overnight", "money_market_etf", Decimal("0.26"), "P2"
    )
    write_import(app.state.engine, [], [], [], [imported], [], [])
    [row] = client.get(URL).json()
    assert (row["ticker"], row["price_provider"], row["price_symbol"]) == ("XEON", "manual", None)


def test_edit_the_editable_fields(client: TestClient) -> None:
    bond = add(client, BTP | {"coupon_kind": None, "coupon_rate": None, "coupon_dates": []})
    patch = {
        "name": "BTP 2,5% 15/11/2032",
        "price_provider": "manual",
        "coupon_kind": "fixed",
        "coupon_rate": "0.025",
        "coupon_dates": ["05-15", "11-15"],
    }
    response = client.patch(f"{URL}/{bond['id']}", json=patch)
    assert response.status_code == 200, response.text
    edited = response.json()
    assert edited == bond | patch
    assert client.get(URL).json() == [edited]


def test_switching_away_from_yfinance_drops_the_symbol(client: TestClient) -> None:
    etf = add(client, VWCE)
    edited = client.patch(f"{URL}/{etf['id']}", json={"price_provider": "manual"}).json()
    assert edited["price_symbol"] is None


def test_isin_and_asset_class_cannot_be_edited(client: TestClient) -> None:
    etf = add(client, VWCE)
    for patch in ({"isin": "IT0005494239"}, {"asset_class": "govt_bond"}):
        assert client.patch(f"{URL}/{etf['id']}", json=patch).status_code == 422


def test_a_duplicate_isin_is_409(client: TestClient) -> None:
    add(client, VWCE)
    response = client.post(URL, json=VWCE | {"isin": "ie00bk5bqt80", "ticker": "VWCE2"})
    assert error(response) == (409, "error.duplicateIsin", None)


@pytest.mark.parametrize(
    ("change", "key", "field"),
    [
        ({"isin": "IE00BK5BQT81"}, "error.invalidIsin", "isin"),
        ({"bucket": "P9"}, "error.unknownBucket", "bucket"),
        ({"price_symbol": None}, "error.priceSymbolRequired", "price_symbol"),
        ({"maturity": "2030-01-01"}, "error.bondOnly", "maturity"),
    ],
)
def test_invalid_instruments_are_422_on_the_field(
    client: TestClient, change: dict[str, Any], key: str, field: str
) -> None:
    assert error(client.post(URL, json=VWCE | change)) == (422, key, field)


def test_a_bond_without_maturity_is_422(client: TestClient) -> None:
    response = client.post(URL, json=BTP | {"maturity": None})
    assert error(response) == (422, "error.maturityRequired", "maturity")


def test_editing_into_an_invalid_state_is_422_and_changes_nothing(client: TestClient) -> None:
    bond = add(client, BTP)
    response = client.patch(f"{URL}/{bond['id']}", json={"coupon_dates": ["02-30"]})
    assert error(response) == (422, "error.invalidCouponDate", "coupon_dates")
    assert client.get(URL).json() == [bond]


def test_a_step_up_bond_keeps_its_steps_by_date(client: TestClient) -> None:
    body = BTP | {"coupon_kind": "step_up", "coupon_rate": None, "coupon_steps": STEPS}
    bond = add(client, body)
    assert bond["coupon_steps"] == [
        {"start": "2026-11-15", "rate": "0.02"},
        {"start": "2029-11-15", "rate": "0.03"},
    ]
    assert client.get(URL).json()[0]["coupon_steps"] == bond["coupon_steps"]


def test_a_bond_becomes_zero_coupon(client: TestClient) -> None:
    bond = add(client, BTP)
    patch = {"coupon_kind": "zero", "coupon_rate": None, "coupon_dates": []}
    response = client.patch(f"{URL}/{bond['id']}", json=patch)
    assert response.status_code == 200, response.text
    assert response.json()["coupon_kind"] == "zero"


@pytest.mark.parametrize(
    ("change", "key", "field"),
    [
        ({"coupon_kind": "zero"}, "error.notForCouponKind", "coupon_rate"),
        ({"coupon_kind": None}, "error.couponKindRequired", "coupon_kind"),
        (
            {"coupon_kind": "step_up", "coupon_rate": None, "coupon_steps": STEPS[:1]},
            "error.stepsRequired",
            "coupon_steps",
        ),
    ],
)
def test_invalid_coupons_are_422_on_the_field(
    client: TestClient, change: dict[str, Any], key: str, field: str
) -> None:
    assert error(client.post(URL, json=BTP | change)) == (422, key, field)


def test_an_unknown_coupon_kind_is_422(client: TestClient) -> None:
    assert client.post(URL, json=BTP | {"coupon_kind": "bullet"}).status_code == 422


def test_a_coupon_kind_on_an_etf_is_422(client: TestClient) -> None:
    response = client.post(URL, json=VWCE | {"coupon_kind": "fixed"})
    assert error(response) == (422, "error.bondOnly", "coupon_kind")


def test_editing_a_missing_instrument_is_404(client: TestClient) -> None:
    assert client.patch(f"{URL}/999", json={"name": "x"}).status_code == 404


# Prices (issue #98)


def test_a_manual_price_becomes_the_last_price(client: TestClient) -> None:
    bond = add(client, BTP)
    assert bond["last_price"] is None and bond["stale"] is False
    response = client.post(
        f"{URL}/{bond['id']}/prices", json={"date": "2026-11-27", "price": "98.4512"}
    )
    assert response.status_code == 201, response.text
    [listed] = client.get(URL).json()
    assert listed["last_price"] == {"date": "2026-11-27", "price": "98.4512", "source": "manual"}


def test_an_old_price_is_stale(client: TestClient) -> None:
    etf = add(client, VWCE)
    client.post(f"{URL}/{etf['id']}/prices", json={"date": "2020-01-02", "price": "80"})
    [listed] = client.get(URL).json()
    assert listed["stale"] is True


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"date": "2026-11-27", "price": "0"}, "price"),
        ({"date": "2026-11-27", "price": "1.123456"}, "price"),
        ({"date": "2999-01-01", "price": "10"}, "date"),
    ],
)
def test_an_invalid_manual_price_is_422(
    client: TestClient, body: dict[str, str], field: str
) -> None:
    etf = add(client, VWCE)
    response = client.post(f"{URL}/{etf['id']}/prices", json=body)
    assert response.status_code == 422 and response.json()["field"] == field


def test_a_price_for_a_missing_instrument_is_404(client: TestClient) -> None:
    body = {"date": "2026-11-27", "price": "10"}
    assert client.post(f"{URL}/999/prices", json=body).status_code == 404


def test_an_edit_answers_with_the_last_price(client: TestClient) -> None:
    etf = add(client, VWCE)
    client.post(f"{URL}/{etf['id']}/prices", json={"date": "2026-11-27", "price": "142"})
    edited = client.patch(f"{URL}/{etf['id']}", json={"name": "VWCE"}).json()
    assert edited["last_price"]["price"] == "142"
