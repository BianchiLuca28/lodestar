"""GET /api/plan/sections/{ref}: a plan section's text, which a citation on Chat opens (#189)."""

from fastapi import FastAPI
from fastapi.testclient import TestClient


def test_a_section_is_its_heading_and_text(app: FastAPI) -> None:
    plan: str = app.state.config.plan
    ref = next(line.split()[1].lstrip("§") for line in plan.splitlines()
               if line.startswith("## ") and line.split()[1].lstrip("§")[:1].isdigit())  # fmt: skip

    body = TestClient(app).get(f"/api/plan/sections/{ref}").json()

    assert body["section"] == ref
    assert body["text"].startswith("## ") and ref in body["text"].splitlines()[0]


def test_an_unknown_section_is_not_found(app: FastAPI) -> None:
    assert TestClient(app).get("/api/plan/sections/99.9").status_code == 404
