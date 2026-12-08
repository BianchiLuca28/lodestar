"""Rule statuses in Italian for Telegram, the same words as Piano's rule cards (#172)."""

import json
import re
from datetime import date
from decimal import Decimal as D
from pathlib import Path

from lodestar.domain.rules import RuleStatus
from lodestar.jobs.rule_text import DETAILS, NOTES, REASONS, rule_details

IT = Path(__file__).resolve().parents[3] / "frontend" / "src" / "i18n" / "it.json"


def test_the_templates_are_the_piano_cards_strings() -> None:
    rules = json.loads(IT.read_text(encoding="utf-8"))["piano"]["rules"]

    def py(template: str) -> str:
        return re.sub(r"\{\{(\w+)\}\}", r"{\1}", template)

    assert {k: py(rules["note"][k]) for k in NOTES} == NOTES
    assert {k: py(rules["reason"][k]) for k in REASONS} == REASONS
    assert {k: py(rules[k]) for k in DETAILS} == DETAILS


def test_a_missing_transfer_says_how_much_and_by_which_day() -> None:
    rule = RuleStatus("contributions", "breach",
                      figures={"expected": D("650.00"), "paid": None, "by_day": D(2)},
                      notes=("transferMissing",))  # fmt: skip
    assert rule_details(rule) == [
        "Bonifico di € 650,00 non trovato: andava fatto entro il giorno 2"
    ]


def test_the_savings_rate_names_its_month_and_both_percentages() -> None:
    rule = RuleStatus("savings_rate", "warning", figures={"rate": D("0.2512"), "min": D("0.30")},
                      period="2026-11")  # fmt: skip
    assert rule_details(rule) == ["novembre 2026: 25,1% · obiettivo 30%"]


def test_dates_and_not_evaluated_reasons() -> None:
    order = RuleStatus("quarterly_order", "warning", notes=("orderDue",),
                       dates={"due": date(2027, 1, 31)})  # fmt: skip
    assert rule_details(order) == ["Ordine P3 da fare entro il 31/01/2027"]
    assert rule_details(RuleStatus("p3_horizon", "not_evaluated", reason="noHouseDate")) == [
        "Manca la data prevista per la casa in buckets.yaml"
    ]
