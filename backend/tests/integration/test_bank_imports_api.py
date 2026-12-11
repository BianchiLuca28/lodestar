"""Upload a bank statement: every movement becomes a draft to review (issue #134)."""

import io
import sqlite3
from pathlib import Path
from typing import Any

import openpyxl
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).parents[3]
INTESA = ROOT / "config.example" / "bank" / "intesa_lista_operazioni.xlsx"
FINECO = ROOT / "config.example" / "bank" / "fineco_movimenti.xlsx"
URL = "/api/bank-imports"


def unknown_bank() -> bytes:
    """A real XLSX, from a bank Lodestar has no column map for."""
    book = openpyxl.Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.append(["Giorno", "Causale", "Dare", "Avere", "Saldo"])
    sheet.append(["03/11/2026", "Coop", 12.5, None, 100.0])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


def upload(
    client: TestClient, content: bytes, account: str = "Banca Aurora", name: str = "lista.xlsx"
) -> Any:
    return client.post(URL, params={"account": account, "file_name": name}, content=content)


def test_an_intesa_statement_becomes_one_draft_per_movement(client: TestClient) -> None:
    response = upload(client, INTESA.read_bytes(), name="lista_operazioni.xlsx")
    assert response.status_code == 201, response.text
    report = response.json()
    assert (report["format"], report["account"], report["file_name"]) == (
        "Intesa Sanpaolo",
        "Banca Aurora",
        "lista_operazioni.xlsx",
    )
    assert (report["rows_read"], report["drafts_created"]) == (15, 14)
    assert report["skipped"] == [{"row": 20, "reason": "notBooked", "ref": None}]  # pending

    drafts = client.get("/api/drafts", params={"status": "pending"}).json()
    assert len(drafts) == 14 and {d["source"] for d in drafts} == {"bank_xlsx"}
    assert {d["bank_import_id"] for d in drafts} == {report["id"]}
    salary = next(d for d in drafts if d["lines"][0]["note"] == "Stipendio O Pensione")
    [line] = salary["lines"]
    assert (line["date"], line["amount"], line["from_account"], line["to_account"]) == (
        "2026-10-27",
        "2150.00",
        None,
        "Banca Aurora",
    )
    assert line["category"] == ""  # to choose; suggestions come later (#137)
    assert "MITT. NEBULA SRL" in salary["origin_text"]  # the bank's details, as the origin
    rent = next(d for d in drafts if "Affitto" in (d["origin_text"] or ""))
    assert (rent["lines"][0]["amount"], rent["lines"][0]["from_account"]) == (
        "600.00",
        "Banca Aurora",
    )


def test_nothing_reaches_the_ledger_until_a_draft_is_approved(client: TestClient) -> None:
    upload(client, INTESA.read_bytes())
    assert client.get("/api/transactions").json()["total"] == 0
    drafts = client.get("/api/drafts", params={"status": "pending"}).json()
    coop = next(d for d in drafts if d["lines"][0]["amount"] == "61.27")
    refused = client.post(f"/api/drafts/{coop['id']}/approve")
    assert refused.status_code == 422  # no category yet
    [line] = coop["lines"]
    edited = {**line, "category": "🥦 Spesa", "subcategory": "Supermercato"}
    edited.pop("possible_duplicates", None)
    assert (
        client.put(f"/api/drafts/{coop['id']}/lines", json={"lines": [edited]}).status_code == 200
    )
    assert client.post(f"/api/drafts/{coop['id']}/approve").status_code == 200
    [row] = client.get("/api/transactions").json()["items"]
    assert (row["amount"], row["category"], row["source"]) == ("61.27", "🥦 Spesa", "bank_xlsx")


@pytest.mark.parametrize(
    ("content", "account", "key", "field"),
    [
        (b"Data;Importo\n03/11/2026;-12,50\n", "Banca Aurora", "error.notXlsx", "file"),
        (unknown_bank(), "Banca Aurora", "error.unknownBankFormat", "file"),
        (INTESA.read_bytes(), "Banca Fantasma", "error.unknownAccount", "account"),
    ],
)
def test_a_wrong_upload_is_refused_and_creates_nothing(
    client: TestClient, content: bytes, account: str, key: str, field: str
) -> None:
    response = upload(client, content, account=account)
    body = response.json()
    assert (response.status_code, body["key"], body["field"]) == (422, key, field)
    assert client.get("/api/drafts").json() == []


def test_bank_drafts_are_not_sent_to_telegram(app: FastAPI, client: TestClient) -> None:
    from lodestar.adapters.db.drafts_repo import DraftRepository

    upload(client, INTESA.read_bytes())
    assert DraftRepository(app.state.engine).unsent_telegram() == []


# De-duplication (issue #135)


def add_line(client: TestClient, **kw: Any) -> int:
    body = {
        "date": "2026-10-21",
        "amount": "48.14",
        "from_account": "Banca Aurora",
        "category": "🥦 Spesa",
        "subcategory": "Supermercato",
    } | kw
    response = client.post("/api/transactions", json=body)
    assert response.status_code == 201, response.text
    line_id: int = response.json()["id"]
    return line_id


def test_movements_already_in_the_ledger_are_skipped(client: TestClient) -> None:
    coop = add_line(client)  # 21/10 Coop 48,14, as the sample has it
    salary = add_line(
        client,
        date="2026-10-27",
        amount="2150.00",
        from_account=None,
        to_account="Banca Aurora",
        category="💰 Stipendio",
        subcategory="Mensilità",
    )
    report = upload(client, INTESA.read_bytes()).json()
    assert {"row": 32, "reason": "inLedger", "ref": coop} in report["skipped"]
    assert {"row": 31, "reason": "inLedger", "ref": salary} in report["skipped"]
    assert report["drafts_created"] == 12 and report["to_check"] == 0
    notes = [d["lines"][0]["amount"] for d in client.get("/api/drafts").json()]
    assert "48.14" not in notes and "2150.00" not in notes


def test_uploading_the_same_file_twice_adds_nothing(client: TestClient) -> None:
    first = upload(client, INTESA.read_bytes()).json()
    second = upload(client, INTESA.read_bytes()).json()
    assert second["drafts_created"] == 0
    assert sum(s["reason"] == "inInbox" for s in second["skipped"]) == first["drafts_created"]
    assert len(client.get("/api/drafts").json()) == first["drafts_created"]


def test_a_rejected_movement_stays_rejected_on_a_new_upload(client: TestClient) -> None:
    upload(client, INTESA.read_bytes())
    drafts = client.get("/api/drafts", params={"status": "pending"}).json()
    cash = next(d for d in drafts if d["lines"][0]["amount"] == "100.00")  # the withdrawal
    assert client.post(f"/api/drafts/{cash['id']}/reject").status_code == 200
    again = upload(client, INTESA.read_bytes()).json()
    assert again["drafts_created"] == 0
    assert {"row": 26, "reason": "inInbox", "ref": cash["id"]} in again["skipped"]


def test_a_pending_telegram_draft_absorbs_its_movement(client: TestClient) -> None:
    line = {
        "date": "2026-11-15",
        "amount": "38.50",
        "from_account": "Banca Aurora",
        "category": "🍝 Ristoranti",
        "subcategory": "Pizzeria",
    }
    telegram = client.post("/api/drafts", json={"source": "telegram", "lines": [line]}).json()
    report = upload(client, INTESA.read_bytes()).json()  # the trattoria, booked on 16/11
    assert {"row": 22, "reason": "inInbox", "ref": telegram["id"]} in report["skipped"]


def test_an_unclear_match_is_drafted_and_counted_to_check(client: TestClient) -> None:
    add_line(client, date="2026-11-11", amount="61.27")
    add_line(client, date="2026-11-13", amount="61.27")  # two Coop lines of 61,27 near 12/11
    report = upload(client, INTESA.read_bytes()).json()
    assert report["to_check"] == 1
    flagged = next(
        d for d in client.get("/api/drafts").json() if d["lines"][0]["amount"] == "61.27"
    )
    assert len(flagged["lines"][0]["possible_duplicates"]) == 2


# Bulk approval of an import (issue #136)


def drafts_of(client: TestClient) -> list[dict[str, Any]]:
    drafts: list[dict[str, Any]] = client.get("/api/drafts", params={"status": "pending"}).json()
    return drafts


def categorise(client: TestClient, draft: dict[str, Any], category: str, sub: str | None) -> None:
    [line] = draft["lines"]
    edited = {k: v for k, v in line.items() if k != "possible_duplicates"}
    edited |= {"category": category, "subcategory": sub}
    response = client.put(f"/api/drafts/{draft['id']}/lines", json={"lines": [edited]})
    assert response.status_code == 200, response.text


def by_amount(client: TestClient, amount: str) -> dict[str, Any]:
    return next(d for d in drafts_of(client) if d["lines"][0]["amount"] == amount)


def test_the_imports_with_drafts_to_review_are_listed(client: TestClient) -> None:
    report = upload(client, INTESA.read_bytes(), name="lista.xlsx").json()
    [listed] = client.get(URL).json()
    assert (listed["id"], listed["file_name"], listed["account"], listed["format"]) == (
        report["id"],
        "lista.xlsx",
        "Banca Aurora",
        "Intesa Sanpaolo",
    )
    assert listed["pending"] == 14
    for draft in drafts_of(client):
        client.post(f"/api/drafts/{draft['id']}/reject")
    assert client.get(URL).json() == []  # nothing left to review


def test_approve_all_approves_only_what_can_be_approved_as_it_is(
    app: FastAPI, client: TestClient
) -> None:
    report = upload(client, INTESA.read_bytes()).json()
    coop = by_amount(client, "61.27")
    categorise(client, coop, "🥦 Spesa", "Supermercato")
    fuel = by_amount(client, "45.00")
    categorise(client, fuel, "❓ Varie", None)
    # A ledger line near the trattoria: its draft becomes a possible duplicate.
    add_line(
        client, date="2026-11-15", amount="38.50", category="🍝 Ristoranti", subcategory="Pizzeria"
    )
    trattoria = by_amount(client, "38.50")
    categorise(client, trattoria, "🍝 Ristoranti", "Pizzeria")
    # Since the edit, the user's config changed: fuel's category is gone (a failure to report).
    config = app.state.config
    app.state.config = config.model_copy(
        update={"categories": [c for c in config.categories if c.name != "❓ Varie"]}
    )

    response = client.post(f"{URL}/{report['id']}/approve")
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["approved"] == [coop["id"]]
    left = {item["draft_id"]: item["reason"] for item in result["left"]}
    assert left[trattoria["id"]] == "possibleDuplicate"
    assert left[fuel["id"]] == "error.unknownCategory"
    assert sum(reason == "noCategory" for reason in left.values()) == 11
    assert len(drafts_of(client)) == 13  # only the Coop left the Inbox

    rows = client.get("/api/transactions").json()["items"]
    coop_row = next(r for r in rows if r["amount"] == "61.27")
    assert coop_row["source"] == "bank_xlsx"
    with sqlite3.connect(app.state.examples.db) as conn:  # the parser learns the approved line
        embedded = {
            row[0] for row in conn.execute("SELECT transaction_id FROM transaction_embeddings")
        }
    assert coop_row["id"] in embedded


def test_approving_an_unknown_import_is_404(client: TestClient) -> None:
    assert client.post(f"{URL}/999/approve").status_code == 404


# Fineco (#138)


def fineco_upload(client: TestClient) -> Any:
    response = upload(client, FINECO.read_bytes(), account="Broker Orsa", name="movimenti.xlsx")
    assert response.status_code == 201, response.text
    return response.json()


def test_a_fineco_export_drafts_its_ordinary_lines(client: TestClient) -> None:
    report = fineco_upload(client)
    assert (report["format"], report["account"]) == ("Fineco", "Broker Orsa")
    assert (report["rows_read"], report["drafts_created"]) == (12, 11)
    assert report["final_balance"] == {"date": "2026-11-20", "amount": "4346.80"}
    assert {"row": 14, "reason": "inNet", "ref": None} in report["skipped"]  # the withholding
    # Every row read is a draft or a skipped row: the report adds up.
    assert report["drafts_created"] + len(report["skipped"]) == report["rows_read"]

    drafts = client.get("/api/drafts", params={"status": "pending"}).json()
    ordinary = [d for d in drafts if d["categorising"]]  # queued for a suggestion like Intesa's
    notes = sorted(d["lines"][0]["note"] for d in ordinary)
    assert notes == [
        "Addebito SDD",
        "Bonifico Istantaneo",
        "Bonifico Istantaneo",
        "Bonifico SEPA Italia",
        "Imposta bollo conto corrente",  # a bank cost, drafted (user's decision, 04/12/2026)
        "Pagamento Visa Debit",
    ]
    card = next(d for d in drafts if d["lines"][0]["note"] == "Pagamento Visa Debit")
    [line] = card["lines"]
    assert (line["amount"], line["from_account"], line["to_account"]) == (
        "12.50",
        "Broker Orsa",
        None,
    )
    assert "Libreria Rossi" in card["origin_text"]


def test_a_fineco_import_is_approved_in_bulk_like_any_import(client: TestClient) -> None:
    report = fineco_upload(client)
    drafts = client.get("/api/drafts", params={"status": "pending"}).json()
    sdd = next(d for d in drafts if d["lines"][0]["note"] == "Addebito SDD")
    [duty] = by_row(client, "Addebito imposta di bollo Dossier: 0000001")  # categorised in code
    [line] = sdd["lines"]
    chosen = {**line, "category": "📺 Abbonamenti", "subcategory": "Palestra"}
    chosen.pop("possible_duplicates", None)
    assert client.put(f"/api/drafts/{sdd['id']}/lines", json={"lines": [chosen]}).status_code == 200
    result = client.post(f"{URL}/{report['id']}/approve").json()
    assert sorted(result["approved"]) == sorted([sdd["id"], duty["id"]])
    assert len(result["left"]) == 9


def test_a_transfer_from_intesa_already_in_the_ledger_is_not_drafted_again(
    client: TestClient,
) -> None:
    transfer = add_line(
        client,
        date="2026-11-03",
        amount="650.00",
        from_account="Banca Aurora",
        to_account="Broker Orsa",
        category="📊 Investimenti",
        subcategory="ETF",
    )
    report = fineco_upload(client)
    assert {"row": 19, "reason": "inLedger", "ref": transfer} in report["skipped"]
    assert report["drafts_created"] == 10


def test_an_intesa_report_has_no_final_balance(client: TestClient) -> None:
    response = upload(client, INTESA.read_bytes())
    assert response.json()["final_balance"] is None


# Fineco's investment movements (#139)


def instrument(client: TestClient, **body: Any) -> int:
    response = client.post("/api/instruments", json=body)
    assert response.status_code == 201, response.text
    instrument_id: int = response.json()["id"]
    return instrument_id


def trade(client: TestClient, **body: Any) -> Any:
    response = client.post("/api/trades", json={"account": "Broker Orsa"} | body)
    assert response.status_code == 201, response.text
    return response.json()


@pytest.fixture
def portfolio(client: TestClient) -> dict[str, int]:
    """The BTP and VWCE of the sample, and the BTP trades the user already recorded: a buy of
    3.500 and the sale of 1.000 the export shows on 20/10. The VWCE buy is not recorded."""
    btp = instrument(
        client,
        isin="IT0005494239",
        name="BTP-15NV32 2,5%",
        asset_class="govt_bond",
        bucket="P3",
        maturity="2032-11-15",
        coupon_kind="fixed",
        coupon_rate="0.025",
        coupon_dates=["05-15", "11-15"],
    )
    vwce = instrument(
        client,
        isin="IE00BK5BQT80",
        name="Vanguard FTSE All-World",
        asset_class="equity_etf",
        bucket="P4",
    )
    trade(client, date="2026-09-01", instrument_id=btp, side="buy", quantity="3500", price="100")
    sale = trade(
        client, date="2026-10-17", instrument_id=btp, side="sell", quantity="1000", price="101"
    )
    return {"btp": btp, "vwce": vwce, "sale": sale["id"]}


def by_row(client: TestClient, note: str) -> list[dict[str, Any]]:
    drafts = client.get("/api/drafts", params={"status": "pending"}).json()
    return [d for d in drafts if d["lines"][0]["note"] == note]


def test_a_sale_already_recorded_as_a_trade_is_skipped(
    client: TestClient, portfolio: dict[str, int]
) -> None:
    report = fineco_upload(client)
    assert {"row": 20, "reason": "inTrades", "ref": portfolio["sale"]} in report["skipped"]
    assert report["drafts_created"] == 10


def test_an_unrecorded_purchase_is_a_trade_proposal_recorded_with_the_trade_form(
    client: TestClient, portfolio: dict[str, int]
) -> None:
    fineco_upload(client)
    text = "Compravendita Titoli VANGUARD FTSE ALL-WORLD UCITS ETF Qta/Val.nom. 3,000000"
    [draft] = by_row(client, text)
    assert draft["proposal"] == {
        "kind": "trade",
        "side": "buy",
        "instrument_id": portfolio["vwce"],
        "quantity": "3",
        "price": None,
    }
    [line] = draft["lines"]
    assert (line["amount"], line["from_account"], line["exclude_from_stats"]) == (
        "362.40",
        "Broker Orsa",
        True,
    )
    assert not draft["categorising"]

    refused = client.post(f"/api/drafts/{draft['id']}/approve")
    assert (refused.status_code, refused.json()["key"]) == (409, "error.useTradeForm")

    recorded = client.post(
        "/api/trades",
        params={"draft_id": draft["id"]},
        json={
            "date": "2026-10-07",
            "instrument_id": portfolio["vwce"],
            "side": "buy",
            "quantity": "3",
            "price": "120.80",
            "account": "Broker Orsa",
        },
    )
    assert recorded.status_code == 201, recorded.text
    assert client.get(f"/api/drafts/{draft['id']}").json()["status"] == "approved"
    cash = [t for t in client.get("/api/transactions").json()["items"] if t["amount"] == "362.40"]
    assert len(cash) == 1  # the trade's own line, not the draft's

    again = fineco_upload(client)
    assert {"row": 22, "reason": "inTrades", "ref": recorded.json()["id"]} in again["skipped"]


def test_a_trade_for_a_draft_that_is_not_a_proposal_is_refused_and_not_recorded(
    client: TestClient, portfolio: dict[str, int]
) -> None:
    fineco_upload(client)
    [sdd] = by_row(client, "Addebito SDD")
    response = client.post(
        "/api/trades",
        params={"draft_id": sdd["id"]},
        json={"date": "2026-10-07", "instrument_id": portfolio["vwce"], "side": "buy",
              "quantity": "3", "price": "120.80"},
    )  # fmt: skip
    assert (response.status_code, response.json()["key"]) == (409, "error.notATradeProposal")
    assert len(client.get("/api/trades").json()) == 2


def test_a_coupon_and_its_withholding_are_one_net_income_line_named_from_the_calendar(
    client: TestClient, portfolio: dict[str, int]
) -> None:
    fineco_upload(client)
    [coupon] = by_row(client, "Cedola BTP-15NV32 2,5%")
    [line] = coupon["lines"]
    assert (line["amount"], line["to_account"], line["category"], line["subcategory"]) == (
        "27.34",
        "Broker Orsa",
        "📊 Investimenti",
        "Cedole",
    )
    assert (coupon["review_notes"], coupon["proposal"], coupon["categorising"]) == (
        [],
        None,
        False,
    )
    assert client.post(f"/api/drafts/{coupon['id']}/approve").status_code == 200


def test_a_coupon_the_calendar_does_not_know_is_flagged(client: TestClient) -> None:
    fineco_upload(client)  # no bonds recorded
    [coupon] = by_row(client, "Ced.su 2.500,000 BTP-15NV32 2,5%")
    assert [n["code"] for n in coupon["review_notes"]] == ["coupon_not_in_calendar"]


def test_a_redemption_and_the_dossier_stamp_duty(client: TestClient) -> None:
    fineco_upload(client)
    [redemption] = by_row(client, "Rimborso titoli BTP-01NV26 Val.nom. 2.000,000")
    assert redemption["proposal"] == {
        "kind": "redemption",
        "side": "sell",
        "instrument_id": None,  # not among the instruments: the user picks it
        "quantity": "2000.00",
        "price": "100",
    }
    [duty] = by_row(client, "Addebito imposta di bollo Dossier: 0000001")
    [line] = duty["lines"]
    assert (line["amount"], line["category"], line["subcategory"], line["exclude_from_stats"]) == (
        "4.00",
        "🏦 Banca",
        "Commissioni",
        False,
    )


def test_approve_all_leaves_trade_proposals_for_the_trade_form(client: TestClient) -> None:
    report = fineco_upload(client)
    result = client.post(f"{URL}/{report['id']}/approve").json()
    reasons = sorted(left["reason"] for left in result["left"])
    assert reasons.count("tradeProposal") == 3  # the sale, the purchase, the redemption
    assert reasons.count("reviewNote") == 1  # the coupon the bond calendar doesn't expect
