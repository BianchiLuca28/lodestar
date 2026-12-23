"""A plan proposal built into the plan's files (#195): they load as at startup, comments stay."""

import shutil
from datetime import date
from decimal import Decimal as D
from pathlib import Path

import pytest
import yaml

from lodestar.adapters.plan_writer import FILES, apply, check, preview, render
from lodestar.config.loader import load_config
from lodestar.config.plan_files import build_plan
from plan_proposals import marta

EXAMPLE = Path(__file__).resolve().parents[3] / "config.example"
TODAY = date(2026, 12, 11)


@pytest.fixture
def config_dir(tmp_path: Path) -> Path:
    folder = tmp_path / "config"
    shutil.copytree(EXAMPLE, folder)
    return folder


def test_marta_as_a_proposal_builds_files_that_load_as_at_startup(config_dir: Path) -> None:
    config = load_config(config_dir)
    built = build_plan(marta(), config, TODAY, ledger_spending=None)
    assert built.problems == []
    texts = render(config_dir, built)
    loaded, problems = check(config_dir, texts)
    assert problems == [] and loaded is not None
    # the template: all thirteen kinds, in the example's order, every plan section resolving
    assert [r.kind for r in loaded.rules] == [r.kind for r in config.rules]
    rules = {r.kind: r for r in loaded.rules}
    p1 = rules["p1_range"]
    assert (p1.min, p1.max) == (D(1500), D(3700))  # derived: 1,500 spending, 2,150 income
    assert rules["safety_valve"].reduced_transfer == {"P3": D(175), "P4": D(150)}
    assert rules["contributions"].transfer.amount == D(650)
    assert rules["trajectory"].points[-1].value == D(20900)
    assert rules["trajectory"].warning_below == D(2100)
    assert loaded.settings.plan_agent.disclaimer.startswith("Queste indicazioni")
    assert {c.name for c in loaded.categories if c.discretionary} == set(
        marta().spending.discretionary
    )


def test_the_users_comments_stay_where_a_file_is_only_updated(config_dir: Path) -> None:
    built = build_plan(marta(), load_config(config_dir), TODAY, ledger_spending=None)
    texts = render(config_dir, built)
    assert "cash_from: { date: 2026-09-30, amount: 2000 } # P3 cash read" in texts["rules.yaml"]
    assert "&id" not in texts["rules.yaml"]  # equal values are not written as YAML anchors
    assert "    target: null\n" in texts["buckets.yaml"].replace("\r\n", "\n")
    assert "# reviewed every January" in texts["buckets.yaml"]
    assert "# Fake instrument policy" in texts["instrument_policy.yaml"]
    assert "# ADR 0020" in texts["settings.yaml"]
    # unchanged values keep their file's spelling: the settings file is byte for byte the same
    assert texts["settings.yaml"] == (config_dir / "settings.yaml").read_bytes().decode("utf-8")


def test_a_changed_answer_shows_in_the_preview_and_apply_keeps_backups(config_dir: Path) -> None:
    built = build_plan(marta(spending__cap=D(600)), load_config(config_dir), TODAY, None)
    texts = render(config_dir, built)
    files = {f.name: f for f in preview(config_dir, texts)}
    assert set(files) == set(FILES)
    assert "-    limit: 550" in files["rules.yaml"].diff
    assert "+    limit: 600" in files["rules.yaml"].diff
    before = (config_dir / "rules.yaml").read_bytes()
    written = apply(config_dir, texts)
    assert "rules.yaml" in written and "settings.yaml" not in written
    assert (next((config_dir / ".backups").iterdir()) / "rules.yaml").read_bytes() == before
    assert load_config(config_dir).rules[0].limit == D(600)  # type: ignore[union-attr]


def test_average_spending_from_the_ledger_drives_the_numbers(config_dir: Path) -> None:
    built = build_plan(marta(), load_config(config_dir), TODAY, ledger_spending=D("1314.01"))
    assert built.spending_from_ledger and built.spending == D("1314.01")
    assert "about €7,884.06 today, at €1,314.01 a month (12-month average from the ledger)" in (
        built.plan_md
    )


def test_unknown_accounts_and_categories_are_problems_not_files(config_dir: Path) -> None:
    proposal = marta(flows__broker_account="Fineco", spending__discretionary=["🍕 Pizza"])
    built = build_plan(proposal, load_config(config_dir), TODAY, None)
    assert built.problems == [
        "flows.broker_account: unknown account 'Fineco'",
        "spending.discretionary: unknown category '🍕 Pizza'",
    ]


def test_p2_can_hold_a_deposit_account_and_bonds_within_a_year(config_dir: Path) -> None:
    proposal = marta(emergency__holdings=["deposit_account", "short_bonds"],
                     emergency__short_bond_countries=["IT"])  # fmt: skip
    built = build_plan(proposal, load_config(config_dir), TODAY, None)
    assert built.policy["buckets"]["P2"]["allowed"] == [
        {"kind": "deposit_account", "account": "Libretto Postale"},
        {"kind": "govt_bond", "countries": ["IT"], "max_months_to_maturity": 12},
    ]
    texts = render(config_dir, built)
    assert yaml.safe_load(texts["instrument_policy.yaml"])["buckets"]["P2"]["allowed"][0] == {
        "kind": "deposit_account",
        "account": "Libretto Postale",
    }
    assert check(config_dir, texts)[1] == []


def test_new_accounts_are_added_to_accounts_yaml_and_the_liquidity_one_becomes_default(
    config_dir: Path,
) -> None:
    proposal = marta(
        flows__liquidity_account="Banca Nuova",
        flows__broker_account="Broker Nuovo",
        new_accounts=[
            {"name": "Banca Nuova", "type": "bank", "bucket": "P1", "is_default": True},
            {"name": "Broker Nuovo", "type": "broker", "bucket": "P3"},
        ],
    )
    built = build_plan(proposal, load_config(config_dir), TODAY, None)
    assert built.problems == []
    texts = render(config_dir, built)
    assert "# Fake accounts." in texts["accounts.yaml"]  # comments kept
    loaded, problems = check(config_dir, texts)
    assert problems == [] and loaded is not None
    names = [a.name for a in loaded.accounts]
    assert names[-2:] == ["Banca Nuova", "Broker Nuovo"] and "Banca Aurora" in names
    assert [a.name for a in loaded.accounts if a.is_default] == ["Banca Nuova"]
    assert loaded.rules[1].account == "Banca Nuova"  # type: ignore[union-attr]


def test_a_new_account_that_already_exists_is_a_problem(config_dir: Path) -> None:
    proposal = marta(new_accounts=[{"name": "Banca Aurora", "type": "bank", "bucket": "P1"}])
    built = build_plan(proposal, load_config(config_dir), TODAY, None)
    assert built.problems == ["new_accounts: 'Banca Aurora' is already in accounts.yaml"]
