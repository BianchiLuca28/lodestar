"""Panoramica: how a month went (design §8, F10). The numbers come from domain/stats.py."""

import datetime as dt
import re
from decimal import Decimal
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from lodestar.adapters.db.transactions_repo import Filters, TransactionRepository, to_line
from lodestar.config.models import AppConfig, DiscretionaryCap
from lodestar.domain.money import quantize
from lodestar.domain.stats import YEAR, month_summary, months_back

router = APIRouter(prefix="/api/overview", tags=["overview"])

MONTH = re.compile(r"^(\d{4})-(0[1-9]|1[0-2])$")


class MonthSummaryOut(BaseModel):
    month: str  # YYYY-MM
    income: Decimal
    expenses: Decimal
    saved: Decimal
    savings_rate: Decimal | None  # a fraction: 0.48 is 48%
    savings_rate_12m: Decimal | None
    discretionary: Decimal
    cap: Decimal | None


def get_config(request: Request) -> AppConfig:
    config: AppConfig = request.app.state.config
    return config


def get_ledger(request: Request) -> TransactionRepository:
    return TransactionRepository(request.app.state.engine)


def _cap(config: AppConfig) -> Decimal | None:
    rule = next((r for r in config.rules if isinstance(r, DiscretionaryCap)), None)
    return quantize(rule.limit) if rule else None


@router.get("/month")
def month(
    config: Annotated[AppConfig, Depends(get_config)],
    ledger: Annotated[TransactionRepository, Depends(get_ledger)],
    month: Annotated[str | None, Query(pattern=MONTH.pattern)] = None,
) -> MonthSummaryOut:
    """The chosen month (YYYY-MM; default: this month in the app's timezone)."""
    if month:
        year, number = (int(part) for part in month.split("-"))
        first = dt.date(year, number, 1)
    else:
        first = dt.datetime.now(ZoneInfo(config.settings.timezone)).date().replace(day=1)
    since = months_back(first, YEAR - 1)
    until = months_back(first, -1) - dt.timedelta(days=1)
    lines = [to_line(r) for r in ledger.all_matching(Filters(date_from=since, date_to=until))]
    discretionary = {c.name for c in config.categories if c.discretionary}
    uncounted = {c.name for c in config.categories if not c.stats}
    s = month_summary(lines, first, discretionary, _cap(config), uncounted)
    return MonthSummaryOut(
        month=first.strftime("%Y-%m"),
        income=s.income,
        expenses=s.expenses,
        saved=s.saved,
        savings_rate=s.savings_rate,
        savings_rate_12m=s.savings_rate_12m,
        discretionary=s.discretionary,
        cap=s.cap,
    )
