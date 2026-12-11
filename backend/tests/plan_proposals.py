"""Marta's plan as a plan proposal (#195): the fake persona of config.example, as answers."""

from datetime import date
from decimal import Decimal as D
from typing import Any

from lodestar.config.proposal import PlanProposal


def marta(**changes: Any) -> PlanProposal:
    data: dict[str, Any] = {
        "profile": {"name": "Marta Esempio", "age": 29, "city": "Bologna", "job": "employee",
                    "net_income": D(2150), "payments_per_year": 13, "salary_day": 27,
                    "notes": "Rents a flat and wants to buy a home around mid-2031. No debts."},
        "flows": {"essential_spending": D(1500), "liquidity_account": "Banca Aurora",
                  "broker_account": "Broker Orsa", "transfer_day": 3},
        "emergency": {"months_of_spending": 6, "average_over_months": 12,
                      "holdings": ["money_market_etf", "deposit_account"],
                      "deposit_account": "Libretto Postale"},
        "house": {"house_date": date(2031, 6, 30), "target": D(22000),
                  "monthly_contribution": D(350), "current_value": D(2000), "cash": D(2000),
                  "cash_date": date(2026, 9, 30),
                  "pair": [{"country": "IT", "name": "BTP-01GN31", "isin": "IT0000000AA1",
                            "maturity": date(2031, 6, 1), "lot": D(1000)},
                           {"country": "DE", "name": "Bund-15FB31", "isin": "DE0000000BB2",
                            "maturity": date(2031, 2, 15)}]},
        "long_term": {"monthly_contribution": D(300), "instrument": "VWCE",
                      "savings_plan_day": 6, "review_above": D(8000)},
        "spending": {"discretionary": ["🍝 Ristoranti", "🎬 Svago", "🛍️ Shopping",
                                       "📺 Abbonamenti", "🧳 Vacanze"],
                     "cap": D(550), "savings_rate": D("0.30")},
        "planned": [{"name": "New laptop", "amount": D(1100), "expected": "2027",
                     "expected_date": date(2027, 3, 31)},
                    {"name": "Bike service", "amount": D(180), "expected": "spring"}],
        "disclaimer": "Queste indicazioni applicano il piano di Marta: non sono una consulenza "
                      "finanziaria personalizzata.",
    }  # fmt: skip
    for path, value in changes.items():
        *parents, last = path.split("__")
        target = data
        for part in parents:
            target = target[part]
        target[last] = value
    return PlanProposal.model_validate(data)
