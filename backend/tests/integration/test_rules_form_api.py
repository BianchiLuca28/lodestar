"""The Regole form's API (issue #169, ADR 0030): rules.yaml read, checked as at startup,
written back with its comments, the old file kept in a dated backup (#258), and used at once.
Always on a copy of config.example, never the real folder."""

import datetime as dt
import shutil
import threading
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from lodestar.api.instruments import get_today
from lodestar.config.loader import load_config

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
    app.dependency_overrides[get_today] = lambda: dt.date(2026, 11, 20)
    return TestClient(app)


def rules(client: TestClient) -> list[dict[str, Any]]:
    response = client.get("/api/rules")
    assert response.status_code == 200, response.text
    found: list[dict[str, Any]] = response.json()["rules"]
    return found


def kind(items: list[dict[str, Any]], name: str) -> dict[str, Any]:
    return next(r for r in items if r["kind"] == name)


def test_a_change_is_written_with_its_comments_and_used_at_once(
    client: TestClient, folder: Path
) -> None:
    before = (folder / "rules.yaml").read_bytes()
    items = rules(client)
    assert [r["kind"] for r in items][:2] == ["discretionary_cap", "p1_range"]
    kind(items, "discretionary_cap")["limit"] = "500.00"
    line = kind(items, "trajectory")
    line["points"].append({"date": "2031-06-30", "value": "22000.00"})

    response = client.put("/api/rules", json={"rules": items})
    assert response.status_code == 200, response.text

    text = (folder / "rules.yaml").read_text(encoding="utf-8")
    assert "# Fake rule thresholds (design §6.2)." in text  # comments kept
    assert "    limit: 500\n" in text.replace("\r\n", "\n")
    assert "{ date: 2031-06-30, value: 22000 }" in text
    (backup,) = (folder / ".backups").iterdir()
    assert (backup / "rules.yaml").read_bytes() == before
    assert load_config(folder).rules[0].limit == 500  # type: ignore[union-attr]

    status = {r["kind"]: r for r in client.get("/api/rules/status").json()["rules"]}
    assert status["discretionary_cap"]["figures"]["limit"] == "500.00"  # no restart
    assert kind(rules(client), "trajectory")["points"][-1]["value"] == "22000.00"


@pytest.mark.parametrize(
    ("change", "key", "field"),
    [
        (lambda r: kind(r, "discretionary_cap").update(limit="-1"), "error.invalidRule",
         "rules.0.limit"),
        (lambda r: kind(r, "quarterly_order").update(bucket="P9"), "error.invalidRule",
         "rules.5"),
        (lambda r: kind(r, "contributions")["transfer"].update(by_day=40), "error.invalidRule",
         "rules.4.transfer.by_day"),
        (lambda r: r[0].update(kind="p1_range"), "error.rulesShape", "rules.0.kind"),
        (lambda r: r[0].update(plan_section=["9"]), "error.rulesShape", "rules.0.plan_section"),
        (lambda r: r.pop(), "error.rulesShape", "rules"),
    ],
)  # fmt: skip
def test_an_invalid_change_names_the_field_and_changes_nothing(
    client: TestClient, folder: Path, change: Any, key: str, field: str
) -> None:
    before = (folder / "rules.yaml").read_bytes()
    items = rules(client)
    change(items)
    response = client.put("/api/rules", json={"rules": items})
    assert response.status_code == 422, response.text
    assert (response.json()["key"], response.json()["field"]) == (key, field)
    assert (folder / "rules.yaml").read_bytes() == before
    assert not (folder / ".backups").exists()
    assert kind(rules(client), "discretionary_cap")["limit"] == "550"


def test_two_saves_at_once_are_applied_one_after_the_other(
    client: TestClient, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#258: the second save waits for the first, then wins in the file and in the app."""
    from lodestar.adapters import config_store

    inside, release = threading.Event(), threading.Event()
    real = config_store._write_one
    order: list[str] = []

    def slow(path: Path, text: str) -> None:
        held = "limit: 500" in text.replace("\r\n", "\n")
        order.append("start 500" if held else "start 450")
        if held:
            inside.set()
            release.wait(5)
        real(path, text)
        order.append("end 500" if held else "end 450")

    monkeypatch.setattr(config_store, "_write_one", slow)
    first, second = rules(client), rules(client)
    kind(first, "discretionary_cap")["limit"] = "500.00"
    kind(second, "discretionary_cap")["limit"] = "450.00"
    answers: dict[str, int] = {}
    one = threading.Thread(target=lambda: answers.update(
        a=client.put("/api/rules", json={"rules": first}).status_code))  # fmt: skip
    one.start()
    assert inside.wait(5)
    two = threading.Thread(target=lambda: answers.update(
        b=client.put("/api/rules", json={"rules": second}).status_code))  # fmt: skip
    two.start()
    two.join(0.3)
    assert order == ["start 500"]  # the second waits
    release.set()
    one.join(5)
    two.join(5)

    assert answers == {"a": 200, "b": 200}
    assert order == ["start 500", "end 500", "start 450", "end 450"]
    assert load_config(folder).rules[0].limit == 450  # type: ignore[union-attr]
    assert kind(rules(client), "discretionary_cap")["limit"] == "450.00"
    assert len(list((folder / ".backups").iterdir())) == 2
