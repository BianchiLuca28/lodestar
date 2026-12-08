"""A rule status in Italian for Telegram, line for line as Piano's rule cards say it (#172).

The templates are the `piano.rules.*` strings of `frontend/src/i18n/it.json` with `{{x}}` written
`{x}`; a test keeps the two identical.
"""

from collections.abc import Mapping
from decimal import Decimal

from lodestar.domain.dates import MONTHS
from lodestar.domain.rules import RuleStatus
from lodestar.jobs.telegram_drafts import euro

DETAILS = {
    "cap": "Speso questo mese: {spent} su {limit}",
    "balance": "{account}: {amount}",
    "range": "Da tenere tra {min} e {max}",
    "rate": "{month}: {rate} · obiettivo {min}",
    "fund": "{bucket}: {value} · servono {needed}",
    "fundMonths": "{months} mesi di spesa media ({spending} al mese)",
    "outflow": "{bucket}: {amount} usciti questo mese",
    "p4Below": "Sotto la soglia di {amount}",
    "p4Above": "Soglia di {amount} superata: è il momento di decidere (vedi il piano)",
    "trajectory": "{bucket}: {value} · previsto oggi {projected}",
    "margin": "Margine prima dell'avviso: {amount}",
    "lowest": "Saldo più basso del mese su {account}: {lowest} · soglia {below}",
}
REASONS = {
    "notCheckedYet": "Verifica in arrivo",
    "noIncomeLastMonth": "Nessuna entrata il mese scorso",
    "noSpendingYet": "Serve almeno un mese completo di spese",
    "noTrajectoryPoint": "Nessun punto della traiettoria per oggi",
    "noBalanceYet": "Il conto non ha ancora movimenti",
    "noHouseDate": "Manca la data prevista per la casa in buckets.yaml",
}
NOTES = {
    "transferReduced": "Versamento ridotto questo mese (valvola di sicurezza): {expected}",
    "transferOnTime": "Bonifico di {paid} fatto entro il giorno {by_day}",
    "transferLate": "Bonifico di {paid} fatto dopo il giorno {by_day}",
    "transferShort": "Bonifico di {paid}, meno dei {expected} previsti",
    "transferDue": "Bonifico di {expected} da fare entro il giorno {by_day}",
    "transferMissing": "Bonifico di {expected} non trovato: andava fatto entro il giorno {by_day}",
    "planOnTime": "PAC di {plan_amount} eseguito entro il giorno {plan_by_day}",
    "planLate": "PAC di {plan_amount} eseguito dopo il giorno {plan_by_day}",
    "planDue": "PAC di {plan_amount} da eseguire entro il giorno {plan_by_day}",
    "planMissing": "PAC di {plan_amount} non trovato: andava eseguito entro il giorno "
    "{plan_by_day}",
    "valveNextMonth": "Il mese prossimo versamenti ridotti: {reduced}",
    "valveThisMonth": "Questo mese versamenti ridotti: {reduced}",
    "quarterOpen": "Fine trimestre: {month}. Con il saldo di oggi ({balance}, soglia {above}) "
    "l'eccedenza sarebbe {surplus}",
    "surplusToMove": "A fine {month} il saldo era {balance}: sposta {surplus} su {subject} "
    "(tieni {keep})",
    "noSurplus": "A fine {month} il saldo era {balance}, entro la soglia di {above}: niente da "
    "spostare",
    "orderDue": "Ordine P3 da fare entro il {due}",
    "orderPlaced": "Ordine P3 del trimestre fatto (mese entro il {due})",
    "orderMissed": "Nessun ordine P3 nel mese d'ordine, chiuso il {due}",
    "orderNext": "Prossimo ordine P3 entro il {due}",
    "noMaturity": "Nessun titolo P3 scaduto nell'ultimo anno",
    "reinvestDue": "{subject} scaduto il {maturity}: da reinvestire entro il {deadline}",
    "reinvestMissing": "{subject} scaduto il {maturity}: non reinvestito entro il {deadline}",
    "reinvested": "{subject} scaduto il {maturity}: reinvestito il {reinvested}",
    "reinvestedLate": "{subject} scaduto il {maturity}: reinvestito il {reinvested}, dopo il "
    "{deadline}",
    "bondAfterHouse": "{subject} scade il {maturity}, dopo la data prevista per la casa ({house})",
    "bondsUntilSwitch": "Titoli che scadono entro il {house}; dal {switch} i nuovi versamenti "
    "vanno su {subject}",
    "switchNow": "Meno di un anno alla casa ({house}): i nuovi versamenti vanno su {subject}",
}


class _Values(dict[str, str]):
    def __missing__(self, key: str) -> str:
        return ""


def _fill(template: str, values: Mapping[str, str]) -> str:
    return template.format_map(_Values(values))


def month_text(period: str) -> str:
    """YYYY-MM as "novembre 2026"."""
    year, month = (int(p) for p in period.split("-"))
    return f"{MONTHS[month - 1]} {year}"


def _number(value: Decimal) -> str:
    return f"{value.normalize():f}".replace(".", ",")


def _percent(fraction: Decimal) -> str:
    return _number((fraction * 100).quantize(Decimal("0.1")).normalize()) + "%"


def note_values(rule: RuleStatus) -> dict[str, str]:
    values = {"subject": rule.subject or "",
              "month": month_text(rule.period) if rule.period else ""}  # fmt: skip
    reduced = []
    for key, value in rule.figures.items():
        if value is None:
            continue
        if key.startswith("reduced:"):
            reduced.append(f"{key.removeprefix('reduced:')} {euro(value)}")
        else:
            values[key] = _number(value) if key.endswith("by_day") else euro(value)
    values["reduced"] = ", ".join(reduced)
    for key, day in rule.dates.items():
        values[key] = day.strftime("%d/%m/%Y")
    return values


def rule_details(rule: RuleStatus) -> list[str]:
    """The numbers behind the status, as Piano's card shows them. Never P4's value."""
    if rule.status == "not_evaluated":
        return [REASONS.get(rule.reason or "notCheckedYet", rule.reason or "")]
    f = rule.figures

    def money(key: str) -> str:
        return euro(f.get(key) or Decimal(0))

    subject = rule.subject or ""
    match rule.kind:
        case "discretionary_cap":
            return [_fill(DETAILS["cap"], {"spent": money("spent"), "limit": money("limit")})]
        case "p1_range":
            return [
                _fill(DETAILS["balance"], {"account": subject, "amount": money("balance")}),
                _fill(DETAILS["range"], {"min": money("min"), "max": money("max")}),
            ]
        case "savings_rate":
            return [_fill(DETAILS["rate"], {
                "month": month_text(rule.period) if rule.period else "",
                "rate": _percent(f.get("rate") or Decimal(0)),
                "min": _percent(f.get("min") or Decimal(0)),
            })]  # fmt: skip
        case "emergency_fund":
            return [
                _fill(DETAILS["fund"], {"bucket": subject, "value": money("value"),
                                        "needed": money("needed")}),
                _fill(DETAILS["fundMonths"], {"months": _number(f.get("months") or Decimal(0)),
                                              "spending": money("monthly_spending")}),
            ]  # fmt: skip
        case "never_touch":
            return [_fill(DETAILS["outflow"], {"bucket": b, "amount": money(b)}) for b in f]
        case "p4_review_threshold":
            key = "p4Below" if rule.status == "ok" else "p4Above"
            return [_fill(DETAILS[key], {"amount": money("above")})]
        case "trajectory":
            return [
                _fill(DETAILS["trajectory"], {"bucket": subject, "value": money("value"),
                                              "projected": money("projected")}),
                _fill(DETAILS["margin"], {"amount": money("warning_below")}),
            ]  # fmt: skip
        case "safety_valve":
            values = note_values(rule)
            return [_fill(DETAILS["lowest"], {"account": subject, **values}), *_notes(rule)]
        case (
            "contributions" | "surplus" | "quarterly_order" | "maturity_reinvestment" | "p3_horizon"
        ):
            return _notes(rule)
        case _:
            return []


def _notes(rule: RuleStatus) -> list[str]:
    values = note_values(rule)
    return [_fill(NOTES[n], values) for n in rule.notes if n in NOTES]
