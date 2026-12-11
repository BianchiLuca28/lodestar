"""The manual covers everything a user can configure or run (#192).

Each test names what is missing, so adding a setting, a rule kind, an alert, a make target, an
API route or an example file without documenting it fails CI.
"""

import re
import types
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Union, get_args, get_origin

import pytest
from fastapi import FastAPI
from pydantic import BaseModel

from lodestar.adapters.db.tables import Draft
from lodestar.config.models import (
    AccountsFile,
    AlertsConfig,
    BucketsFile,
    CategoriesFile,
    InstrumentPolicyFile,
    Rule,
    RuleBase,
    SettingsFile,
)
from lodestar.domain.buckets import Status as BucketStatus
from lodestar.domain.rules import Status as RuleStatusValue
from lodestar.jobs.telegram_commands import HELP

ROOT = Path(__file__).resolve().parents[3]
MANUAL = ROOT / "docs" / "manual"
CONFIG = MANUAL / "configuration"


def _models(annotation: Any) -> list[type[BaseModel]]:
    """The models inside an annotation: X, X | None, list[X], dict[str, X]."""
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        return [annotation]
    if get_origin(annotation) in (Union, types.UnionType, list, dict):
        return [m for arg in get_args(annotation) for m in _models(arg)]
    return []


def field_paths(model: type[BaseModel], prefix: str = "") -> Iterator[str]:
    """Every field as the YAML spells it: `a.b`, `a[].b` for list items, `a.<key>.b` for maps."""
    for name, info in model.model_fields.items():
        path = prefix + (info.alias or name)
        yield path
        origin = get_origin(info.annotation)
        args = [a for a in get_args(info.annotation) if a is not type(None)]
        inner = get_origin(args[0]) if len(args) == 1 else None
        if origin is list or inner is list:
            step = "[]."
        elif origin is dict or inner is dict:
            step = ".<key>."
        else:
            step = "."
        for sub in _models(info.annotation):
            yield from field_paths(sub, path + step)


def _page(path: Path) -> str:
    assert path.is_file(), f"missing page {path.relative_to(ROOT)}"
    return path.read_text(encoding="utf-8")


def _missing(page: Path, names: list[str]) -> list[str]:
    text = _page(page)
    return [n for n in names if f"`{n}`" not in text]


@pytest.mark.parametrize(
    ("page", "model"),
    [
        ("settings.md", SettingsFile),
        ("accounts.md", AccountsFile),
        ("categories.md", CategoriesFile),
        ("buckets.md", BucketsFile),
        ("instrument-policy.md", InstrumentPolicyFile),
    ],
)
def test_every_field_of_a_config_file_is_documented(page: str, model: type[BaseModel]) -> None:
    assert _missing(CONFIG / page, list(field_paths(model))) == []


def _kinds() -> dict[str, type[BaseModel]]:
    union = get_args(Rule)[0]
    found = {}
    for model in get_args(union):
        (kind,) = get_args(model.model_fields["kind"].annotation)
        found[kind] = model
    return found


def test_every_rule_kind_has_a_section_with_each_of_its_fields() -> None:
    text = _page(CONFIG / "rules.md")
    sections = dict(re.findall(r"^## `(\w+)`\n(.*?)(?=^## |\Z)", text, re.M | re.S))
    missing = {}
    for kind, model in _kinds().items():
        if kind not in sections:
            missing[kind] = ["(no section)"]
            continue
        own = [p for p in field_paths(model) if p not in RuleBase.model_fields and p != "kind"]
        absent = [p for p in own if f"`{p}`" not in sections[kind]]
        if absent:
            missing[kind] = absent
    assert missing == {}
    assert _missing(CONFIG / "rules.md", ["kind", "plan_section"]) == []


def test_every_alert_kind_is_documented() -> None:
    headings = re.findall(r"^## `(\w+)`", _page(MANUAL / "reference" / "alerts.md"), re.M)
    assert sorted(set(AlertsConfig.model_fields) - set(headings)) == []


def test_every_make_target_is_documented() -> None:
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    targets = re.findall(r"^([a-z-]+):.*?## ", makefile, re.M)
    assert targets
    text = _page(MANUAL / "operations" / "make-targets.md")
    # `make import` or `make import FILE=path.csv`
    assert [t for t in targets if not re.search(rf"`make {t}[` ]", text)] == []


def test_every_api_route_is_documented(app: FastAPI) -> None:
    routes = [f"{method.upper()} {path}" for path, item in app.openapi()["paths"].items()
              for method in item]  # fmt: skip
    assert len(routes) > 50
    assert _missing(MANUAL / "reference" / "api.md", routes) == []


def test_every_example_config_file_is_documented() -> None:
    names = sorted(p.name for p in (ROOT / "config.example").iterdir())
    text = "\n".join(p.read_text(encoding="utf-8") for p in MANUAL.rglob("*.md"))
    assert [n for n in names if f"`{n}`" not in text and f"`{n}/`" not in text] == []


def test_the_index_links_every_page() -> None:
    index = _page(MANUAL / "README.md")
    pages = sorted(str(p.relative_to(MANUAL)).replace("\\", "/") for p in MANUAL.rglob("*.md"))
    assert [p for p in pages if p != "README.md" and f"({p})" not in index] == []


def test_the_field_walker_spells_paths_as_the_yaml_does() -> None:
    paths = set(field_paths(SettingsFile))
    assert {
        "notifications.digest_day", "backup.targets[].kind",
        "initial_import.asset_classes.<key>.bucket", "portfolio.trade_cash.subcategories",
    } <= paths  # fmt: skip
    rules = _kinds()
    assert "transfer.from" in set(field_paths(rules["contributions"]))
    assert "destination[].from" in set(field_paths(rules["surplus"]))


# --- The six pages (#193) ---

PAGES = MANUAL / "pages"


def _app_pages() -> list[str]:
    index = (ROOT / "frontend" / "src" / "pages" / "index.ts").read_text(encoding="utf-8")
    return re.findall(r'\{ key: "(\w+)", path:', index)


def test_each_of_the_six_pages_has_its_own_manual_page() -> None:
    pages = _app_pages()
    assert len(pages) == 6
    assert [p for p in pages if not (PAGES / f"{p}.md").is_file()] == []


def test_every_bot_command_is_documented_on_the_inbox_page() -> None:
    commands = re.findall(r"^/(\w+)", HELP, re.M)
    assert len(commands) >= 5
    text = _page(PAGES / "inbox.md")
    # `/fine` or `/viaggio <nome> [anno] [giorni]`
    assert [c for c in commands if not re.search(rf"`/{c}[` ]", text)] == []


def test_every_draft_status_is_documented_on_the_inbox_page() -> None:
    (check,) = [
        str(arg.sqltext)
        for arg in Draft.__table_args__
        if getattr(arg, "name", "") == "known_status"
    ]
    statuses = re.findall(r"'(\w+)'", check)
    assert statuses == ["pending", "approved", "rejected"]
    assert _missing(PAGES / "inbox.md", statuses) == []


def test_every_rule_and_bucket_status_is_documented() -> None:
    assert _missing(PAGES / "piano.md", list(get_args(RuleStatusValue))) == []
    assert _missing(PAGES / "portafoglio.md", list(get_args(BucketStatus))) == []


def _glossary_anchors() -> set[str]:
    context = (ROOT / "CONTEXT.md").read_text(encoding="utf-8")
    return {h.strip().lower().replace(" ", "-") for h in re.findall(r"^## (.+)$", context, re.M)}


def test_every_page_links_the_glossary_and_every_glossary_link_resolves() -> None:
    assert (PAGES / "../../../CONTEXT.md").resolve() == ROOT / "CONTEXT.md"
    anchors = _glossary_anchors()
    unlinked, broken = [], []
    for page in _app_pages():
        text = _page(PAGES / f"{page}.md")
        links = re.findall(r"\]\(\.\./\.\./\.\./CONTEXT\.md#([\w-]+)\)", text)
        if not links:
            unlinked.append(page)
        broken += [f"{page}: #{a}" for a in links if a not in anchors]
    assert (unlinked, broken) == ([], [])


def _anchor(heading: str) -> str:
    """GitHub's anchor for a heading: lower case, punctuation dropped, spaces to dashes."""
    return re.sub(r"[^\w\- ]", "", heading).strip().lower().replace(" ", "-")


def test_every_link_between_manual_pages_resolves() -> None:
    broken = []
    for page in MANUAL.rglob("*.md"):
        text = page.read_text(encoding="utf-8")
        for target, anchor in re.findall(r"\]\(([^)#\s:]+\.md)(?:#([\w-]+))?\)", text):
            path = (page.parent / target).resolve()
            name = f"{page.relative_to(MANUAL)} → {target}#{anchor}"
            if not path.is_file():
                broken.append(name)
            elif anchor:
                headings = re.findall(r"^#+ (.+)$", path.read_text(encoding="utf-8"), re.M)
                if anchor not in {_anchor(h) for h in headings}:
                    broken.append(name)
    assert broken == []
