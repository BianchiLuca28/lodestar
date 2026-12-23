"""Plan proposals on Piano (#195, ADR 0032): submitted, previewed as diffs, applied with backups
and used at once, or discarded. Always on a copy of config.example, never the real folder."""

import datetime as dt
import shutil
from decimal import Decimal as D
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from lodestar.api.instruments import get_today
from lodestar.config.loader import load_config
from plan_proposals import marta

EXAMPLE = Path(__file__).parents[3] / "config.example"


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    copy = tmp_path / "config"
    shutil.copytree(EXAMPLE, copy)
    return copy


@pytest.fixture
def client(app: FastAPI, folder: Path) -> TestClient:
    app.state.config = load_config(folder)
    app.state.config_dir = folder
    app.dependency_overrides[get_today] = lambda: dt.date(2026, 12, 11)
    return TestClient(app)


def body(**changes: Any) -> dict[str, Any]:
    return marta(**changes).model_dump(mode="json")


def test_no_proposal_is_null(client: TestClient) -> None:
    assert client.get("/api/plan/proposal").json() is None


def test_a_submitted_proposal_is_previewed_file_by_file(client: TestClient) -> None:
    sent = client.post("/api/plan/proposal", json=body(spending__cap="600"))
    assert sent.status_code == 200, sent.text
    shown = client.get("/api/plan/proposal").json()
    assert shown["id"] == sent.json()["id"] and shown["problems"] == []
    files = {f["name"]: f for f in shown["files"]}
    assert files["rules.yaml"]["changed"] and "+    limit: 600" in files["rules.yaml"]["diff"]
    assert not files["settings.yaml"]["changed"] and files["settings.yaml"]["diff"] == ""
    # a fresh database: no ledger yet, so the numbers use the spending the user estimated
    assert shown["spending_from_ledger"] is False and D(shown["spending"]) == D(1500)


def test_apply_writes_backs_up_switches_the_app_and_adds_planned_expenses(
    app: FastAPI, client: TestClient, folder: Path
) -> None:
    before = (folder / "rules.yaml").read_bytes()
    client.post("/api/plan/proposal", json=body(spending__cap="600"))
    applied = client.post("/api/plan/proposal/apply")
    assert applied.status_code == 200, applied.text
    assert "rules.yaml" in applied.json()["written"]
    (backup,) = (folder / ".backups").iterdir()  # one dated backup per apply (#258)
    assert (backup / "rules.yaml").read_bytes() == before
    assert app.state.config.rules[0].limit == D(600)  # no restart
    assert D(client.get("/api/rules").json()["rules"][0]["limit"]) == D(600)
    added = applied.json()["planned_added"]
    names = [p["name"] for p in client.get("/api/planned-expenses").json()]
    assert set(added) <= set(names)
    # applied once: no longer pending, and a second apply has nothing to apply
    assert client.get("/api/plan/proposal").json() is None
    assert client.post("/api/plan/proposal/apply").status_code == 404
    # a planned expense Piano already has is not added twice
    client.post("/api/plan/proposal", json=body())
    assert client.post("/api/plan/proposal/apply").json()["planned_added"] == []


def test_a_proposal_that_does_not_check_out_is_shown_and_never_written(
    client: TestClient, folder: Path
) -> None:
    files = {p.name: p.read_bytes() for p in folder.iterdir() if p.is_file()}
    client.post("/api/plan/proposal", json=body(flows__broker_account="Fineco"))
    shown = client.get("/api/plan/proposal").json()
    assert shown["problems"] == ["flows.broker_account: unknown account 'Fineco'"]
    refused = client.post("/api/plan/proposal/apply")
    assert refused.status_code == 409 and refused.json()["key"] == "error.planProposalInvalid"
    assert {p.name: p.read_bytes() for p in folder.iterdir() if p.is_file()} == files


def test_a_new_proposal_replaces_the_pending_one_and_discard_drops_it(client: TestClient) -> None:
    first = client.post("/api/plan/proposal", json=body()).json()["id"]
    second = client.post("/api/plan/proposal", json=body(spending__cap="700")).json()["id"]
    assert second != first and client.get("/api/plan/proposal").json()["id"] == second
    assert client.post("/api/plan/proposal/discard").status_code == 200
    assert client.get("/api/plan/proposal").json() is None
    assert client.post("/api/plan/proposal/discard").status_code == 404


def test_answers_out_of_range_are_refused_before_anything_is_stored(client: TestClient) -> None:
    bad = body()
    bad["house"]["pair"][1]["country"] = "IT"  # the pair must alternate two countries
    assert client.post("/api/plan/proposal", json=bad).status_code == 422
    assert client.get("/api/plan/proposal").json() is None


def test_an_apply_stopped_halfway_is_undone_at_the_next_start_and_stays_pending(
    app: FastAPI, client: TestClient, folder: Path, settings: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#258: the app stops after the third file; the next start puts the old files back."""
    from lodestar.adapters import config_store
    from lodestar.adapters.embeddings import HashingEmbedder
    from lodestar.main import create_app

    before = {p.name: p.read_bytes() for p in folder.iterdir() if p.is_file()}
    sent = client.post("/api/plan/proposal", json=body(spending__cap="600"))
    shown = client.get("/api/plan/proposal").json()
    changing = [f["name"] for f in shown["files"] if f["changed"]]
    assert sent.status_code == 200 and len(changing) >= 4, changing
    real = config_store.os.replace
    done: list[str] = []

    class Killed(BaseException):
        pass

    def killed(src: Any, dst: Any) -> None:
        if len(done) == 3:
            raise Killed
        real(src, dst)
        done.append(str(dst))

    monkeypatch.setattr(config_store.os, "replace", killed)
    with pytest.raises(Killed):
        client.post("/api/plan/proposal/apply")
    monkeypatch.setattr(config_store.os, "replace", real)
    assert len(done) == 3

    restarted = create_app(None, settings, HashingEmbedder(), {}, config_dir=folder)

    after = {p.name: p.read_bytes() for p in folder.iterdir() if p.is_file()}
    assert after == before
    assert restarted.state.config.rules[0].limit == load_config(folder).rules[0].limit
    with TestClient(restarted) as again:
        assert again.get("/api/plan/proposal").json() is not None  # still pending
