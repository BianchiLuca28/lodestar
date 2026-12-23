"""rules.yaml written back from the Regole form (issue #169): values change in place, comments,
key order, flow style and line endings stay; the old file is kept in a dated backup (#258)."""

from datetime import date
from decimal import Decimal
from pathlib import Path

from lodestar.adapters.rules_file import write_rules
from lodestar.config.models import RulesFile

ORIGINAL = """\
# My plan's rules. Keep this comment.
rules:
  - kind: discretionary_cap
    limit: 550 # €/month
    period: month
    plan_section: ["5.6"]

  - kind: contributions
    transfer: { from: Banca Aurora, to: Broker Orsa, amount: 650, by_day: 3 }
    plan_section: ["3"]

  - kind: quarterly_order
    bucket: P3
    months: [1, 4, 7, 10]
    plan_section: ["5.4"]

  - kind: savings_rate
    min: 0.30
    plan_section: ["3"]

  - kind: trajectory
    bucket: P3
    warning_below: 2000
    points:
      - { date: 2026-06-30, value: 1000 }
      - { date: 2026-12-31, value: 2500 }
    plan_section: ["7"]
"""


def rules(text: str) -> list[object]:
    import yaml

    return list(RulesFile.model_validate(yaml.safe_load(text)).rules)


def test_values_change_in_place_and_everything_else_stays(tmp_path: Path) -> None:
    path = tmp_path / "rules.yaml"
    path.write_bytes(ORIGINAL.replace("\n", "\r\n").encode())
    new = rules(ORIGINAL)
    cap, pay, order, rate, line = new
    new = [
        cap.model_copy(update={"limit": Decimal("600.50")}),  # type: ignore[attr-defined]
        pay.model_copy(
            update={
                "transfer": pay.transfer.model_copy(  # type: ignore[attr-defined]
                    update={"amount": Decimal("700"), "by_day": 2}
                )
            }
        ),  # fmt: skip
        order.model_copy(update={"months": [3, 6, 9, 12]}),  # type: ignore[attr-defined]
        rate.model_copy(update={"min": Decimal("0.35")}),  # type: ignore[attr-defined]
        line.model_copy(
            update={
                "points": [
                    *line.points,
                    line.points[0].model_copy(  # type: ignore[attr-defined]
                        update={"date": date(2027, 12, 31), "value": Decimal("6500")}
                    ),
                ]
            }
        ),  # fmt: skip
    ]

    write_rules(path, new)  # type: ignore[arg-type]

    written = path.read_bytes().decode()
    assert "\r\n" in written and "\n" not in written.replace("\r\n", "")  # line endings kept
    text = written.replace("\r\n", "\n")
    assert text == ORIGINAL.replace("limit: 550 # €/month", "limit: 600.50 # €/month").replace(
        "amount: 650, by_day: 3", "amount: 700, by_day: 2"
    ).replace("[1, 4, 7, 10]", "[3, 6, 9, 12]").replace("min: 0.30", "min: 0.35").replace(
        "      - { date: 2026-12-31, value: 2500 }\n",
        "      - { date: 2026-12-31, value: 2500 }\n      - { date: 2027-12-31, value: 6500 }\n",
    )
    assert (
        next((tmp_path / ".backups").iterdir()) / "rules.yaml"
    ).read_bytes().decode() == ORIGINAL.replace("\n", "\r\n")
    assert not list(tmp_path.glob("*.tmp"))


def test_unchanged_rules_write_the_same_file(tmp_path: Path) -> None:
    path = tmp_path / "rules.yaml"
    path.write_text(ORIGINAL, encoding="utf-8", newline="\n")
    write_rules(path, rules(ORIGINAL))  # type: ignore[arg-type]
    assert path.read_text(encoding="utf-8") == ORIGINAL
