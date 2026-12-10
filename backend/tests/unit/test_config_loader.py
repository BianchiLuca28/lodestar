"""The config loader: config.example/ loads, and every broken file names the file and field."""

import shutil
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path

import pytest
import yaml

from lodestar.config.loader import ConfigError, load_config
from lodestar.config.models import AppConfig

EXAMPLE = Path(__file__).parents[3] / "config.example"


@pytest.fixture
def cfg_dir(tmp_path: Path) -> Path:
    target = tmp_path / "config"
    shutil.copytree(EXAMPLE, target)
    return target


def edit(cfg_dir: Path, name: str, change: Callable[[dict], None]) -> None:  # type: ignore[type-arg]
    path = cfg_dir / name
    data = yaml.safe_load(path.read_text("utf-8"))
    change(data)
    path.write_text(yaml.safe_dump(data, allow_unicode=True), "utf-8")


def error_for(cfg_dir: Path) -> str:
    with pytest.raises(ConfigError) as exc:
        load_config(cfg_dir)
    return str(exc.value)


def test_example_config_loads() -> None:
    cfg = load_config(EXAMPLE)
    assert isinstance(cfg, AppConfig)
    assert cfg.settings.locale == "it"
    assert cfg.settings.currency == "EUR"
    assert set(cfg.settings.models.model_dump()) == {"parse", "chat", "vision", "embed"}
    enabled = {t.kind for t in cfg.settings.backup.targets if t.enabled}
    assert enabled == {"folder"}  # local backups on by default; S3 is opt-in (v0.2)
    assert cfg.default_account.name == "Banca Aurora"
    assert {b.id for b in cfg.buckets} == {"P1", "P2", "P3", "P4"}
    assert cfg.bucket("P3").expected_house_date is not None
    assert len({r.kind for r in cfg.rules}) == 13
    assert "## 5 Rules" in cfg.plan


def test_missing_directory_suggests_copying_the_example(tmp_path: Path) -> None:
    assert "cp -r config.example config" in error_for(tmp_path / "nope")


def test_missing_file_is_named(cfg_dir: Path) -> None:
    (cfg_dir / "buckets.yaml").unlink()
    assert "buckets.yaml" in error_for(cfg_dir)


def test_broken_yaml_is_named(cfg_dir: Path) -> None:
    (cfg_dir / "categories.yaml").write_text("categories: [unclosed", "utf-8")
    assert "categories.yaml" in error_for(cfg_dir)


def test_wrong_field_type_names_file_and_field(cfg_dir: Path) -> None:
    edit(cfg_dir, "accounts.yaml", lambda d: d["accounts"][1].update(type="piggy"))
    message = error_for(cfg_dir)
    assert "accounts.yaml" in message and "accounts[1].type" in message


def test_unknown_field_is_rejected(cfg_dir: Path) -> None:
    edit(cfg_dir, "settings.yaml", lambda d: d.update(colour="blue"))
    message = error_for(cfg_dir)
    assert "settings.yaml" in message and "colour" in message


def test_two_default_accounts_rejected(cfg_dir: Path) -> None:
    edit(cfg_dir, "accounts.yaml", lambda d: d["accounts"][1].update(is_default=True))
    message = error_for(cfg_dir)
    assert "accounts.yaml" in message and "default" in message


def test_unknown_bucket_rejected(cfg_dir: Path) -> None:
    edit(cfg_dir, "accounts.yaml", lambda d: d["accounts"][2].update(bucket="P9"))
    message = error_for(cfg_dir)
    assert "accounts.yaml" in message and "accounts[2].bucket" in message and "P9" in message


def test_rule_citing_missing_plan_section_rejected(cfg_dir: Path) -> None:
    edit(cfg_dir, "rules.yaml", lambda d: d["rules"][0].update(plan_section=["42.1"]))
    message = error_for(cfg_dir)
    assert "rules.yaml" in message and "rules[0].plan_section" in message and "42.1" in message


def test_rule_unknown_account_rejected(cfg_dir: Path) -> None:
    edit(cfg_dir, "rules.yaml", lambda d: d["rules"][1].update(account="Banca Fantasma"))
    message = error_for(cfg_dir)
    assert "rules.yaml" in message and "Banca Fantasma" in message


def test_unknown_rule_kind_rejected(cfg_dir: Path) -> None:
    edit(cfg_dir, "rules.yaml", lambda d: d["rules"][0].update(kind="moon_phase"))
    assert "rules.yaml" in error_for(cfg_dir)


def test_policy_unknown_bucket_rejected(cfg_dir: Path) -> None:
    edit(cfg_dir, "instrument_policy.yaml", lambda d: d["buckets"].update(P7={"allowed": []}))
    message = error_for(cfg_dir)
    assert "instrument_policy.yaml" in message and "P7" in message


def test_no_pension_fund_in_example() -> None:
    texts = [p for p in EXAMPLE.iterdir() if p.is_file() and p.suffix in {".yaml", ".md", ".csv"}]
    assert len(texts) >= 8  # the persona's config files, the plan and the ledger
    for path in texts:
        text = path.read_text(encoding="utf-8").lower()
        for word in ("pension", "fondo pensione", "previdenz"):
            assert word not in text, f"{path.name} mentions {word!r} (ADR 0017)"


def test_adjustment_category_must_exist(cfg_dir: Path) -> None:
    edit(cfg_dir, "settings.yaml", lambda d: d["ledger"].update(adjustment_category="🛸 Ufo"))
    message = error_for(cfg_dir)
    assert "settings.yaml" in message and "ledger.adjustment_category" in message


def test_example_adjustment_category() -> None:
    assert load_config(EXAMPLE).settings.ledger.adjustment_category == "❓ Varie"


def test_categories_count_in_stats_unless_flagged_otherwise() -> None:
    categories = {c.name: c for c in load_config(EXAMPLE).categories}
    assert categories["🍝 Ristoranti"].stats is True  # the default
    assert categories["📊 Investimenti"].stats is False  # issue #106


def _trajectory(d: dict) -> dict:  # type: ignore[type-arg]
    rule: dict = next(r for r in d["rules"] if r["kind"] == "trajectory")  # type: ignore[type-arg]
    return rule


def test_example_trajectory_has_points_oldest_first() -> None:
    config = load_config(EXAMPLE)
    [rule] = [r for r in config.rules if r.kind == "trajectory"]
    assert [str(p.date) for p in rule.points][:2] == ["2026-06-30", "2026-12-31"]


def test_trajectory_points_out_of_order_rejected(cfg_dir: Path) -> None:
    edit(cfg_dir, "rules.yaml", lambda d: _trajectory(d)["points"].reverse())
    message = error_for(cfg_dir)
    assert "rules.yaml" in message and "points" in message and "oldest first" in message


def test_trade_fees_must_count_as_spending(cfg_dir: Path) -> None:
    edit(
        cfg_dir,
        "settings.yaml",
        lambda d: d["portfolio"]["trade_fees"].update(category="📊 Investimenti"),
    )
    message = error_for(cfg_dir)
    assert "portfolio.trade_fees.category" in message and "stats: false" in message


def test_trade_cash_subcategory_must_exist(cfg_dir: Path) -> None:
    edit(
        cfg_dir,
        "settings.yaml",
        lambda d: d["portfolio"]["trade_cash"]["subcategories"].update(govt_bond="BTP"),
    )
    message = error_for(cfg_dir)
    assert "portfolio.trade_cash.subcategories.govt_bond" in message and "'BTP'" in message


def test_trade_taxes_category_must_exist(cfg_dir: Path) -> None:
    edit(
        cfg_dir,
        "settings.yaml",
        lambda d: d["portfolio"]["trade_taxes"].update(category="🧾 Tasse"),
    )
    assert "portfolio.trade_taxes.category: unknown category" in error_for(cfg_dir)


def test_the_coupon_category_is_optional_and_checked_when_given(cfg_dir: Path) -> None:
    """Coupons received (#139): income in their own category; without the key, the model
    suggests one."""
    edit(cfg_dir, "settings.yaml", lambda d: d["portfolio"].pop("trade_coupons"))
    assert load_config(cfg_dir).settings.portfolio.trade_coupons is None
    edit(
        cfg_dir,
        "settings.yaml",
        lambda d: d["portfolio"].update(
            trade_coupons={"category": "📊 Investimenti", "subcategory": "Dividendi"}
        ),
    )
    assert "portfolio.trade_coupons.subcategory" in error_for(cfg_dir)


def test_example_range_target_with_an_aim_loads(cfg_dir: Path) -> None:
    edit(cfg_dir, "buckets.yaml", lambda d: d["buckets"][0]["target"].update(aim=2000))
    load_config(cfg_dir)


def test_unreadable_bucket_target_stops_startup(cfg_dir: Path) -> None:
    edit(cfg_dir, "buckets.yaml", lambda d: d["buckets"][0].update(target={"around": 2000}))
    message = error_for(cfg_dir)
    assert "buckets.yaml → buckets[0].target" in message and "unknown bucket target" in message


def _savings_rate(d: dict) -> dict:  # type: ignore[type-arg]
    rule: dict = next(r for r in d["rules"] if r["kind"] == "savings_rate")  # type: ignore[type-arg]
    return rule


def test_example_has_a_savings_rate_target() -> None:
    config = load_config(EXAMPLE)
    [rule] = [r for r in config.rules if r.kind == "savings_rate"]
    assert rule.min == Decimal("0.30")


@pytest.mark.parametrize("bad", [0, -0.1, 1.2])
def test_a_savings_rate_target_outside_0_to_1_is_rejected(cfg_dir: Path, bad: float) -> None:
    edit(cfg_dir, "rules.yaml", lambda d: _savings_rate(d).update(min=bad))
    message = error_for(cfg_dir)
    assert "rules.yaml" in message and "min" in message


def test_every_alert_kind_has_a_switch_on_in_the_example(cfg_dir: Path) -> None:
    from lodestar.domain.alerts import KINDS

    raw = yaml.safe_load((cfg_dir / "settings.yaml").read_text("utf-8"))["alerts"]
    assert raw == dict.fromkeys(KINDS, True)
    edit(cfg_dir, "settings.yaml", lambda d: d["alerts"].update(coupon=False))
    assert load_config(cfg_dir).settings.alerts.coupon is False
    edit(cfg_dir, "settings.yaml", lambda d: d["alerts"].update(prices=True))
    assert "alerts.prices" in error_for(cfg_dir)  # no other kind exists


def test_the_chat_agent_has_its_own_budgets_with_defaults(cfg_dir: Path) -> None:
    chat = load_config(cfg_dir).settings.chat_agent
    assert (chat.max_tool_calls, chat.tool_timeout_s, chat.answer_timeout_s) == (8, 15, 180)
    assert chat.history_tokens == 6000
    edit(cfg_dir, "settings.yaml", lambda d: d.pop("chat_agent"))
    assert load_config(cfg_dir).settings.chat_agent.max_tool_calls == 8
    edit(cfg_dir, "settings.yaml", lambda d: d.update(chat_agent={"max_tool_calls": 0}))
    assert "chat_agent.max_tool_calls" in error_for(cfg_dir)


def test_an_impossible_date_names_the_file_instead_of_crashing(cfg_dir: Path) -> None:
    path = cfg_dir / "instrument_policy.yaml"
    text = path.read_text("utf-8").replace("maturity: 2031-02-15", "maturity: 2031-02-31")
    path.write_text(text, "utf-8")
    message = error_for(cfg_dir)
    assert message.startswith("instrument_policy.yaml: invalid YAML: day is out of range")
