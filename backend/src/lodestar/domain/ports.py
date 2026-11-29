"""Protocols the domain needs from the outside; adapters implement them."""

from datetime import date
from decimal import Decimal
from typing import Protocol

from lodestar.domain.balances import AccountTotals


class LedgerTotals(Protocol):
    def totals(self, account: str, until: date) -> AccountTotals:
        """Money in and out of `account` on every date up to and including `until`."""
        ...


class PriceProvider(Protocol):
    def daily_closes(self, symbol: str, start: date, end: date) -> list[tuple[date, Decimal]]:
        """Daily closing prices in EUR for `symbol` from `start` to `end` included.
        Raises when the provider can't answer; days without trading are simply missing."""
        ...
