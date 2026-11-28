"""Money is exact: Decimal with 2 places in EUR, stored as integer cents (invariant 6)."""

import re
from decimal import ROUND_HALF_EVEN, Decimal

from lodestar.domain.errors import InvalidAmount

CENT = Decimal("0.01")
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")


def quantize(amount: Decimal) -> Decimal:
    return amount.quantize(CENT, rounding=ROUND_HALF_EVEN)


def to_cents(amount: Decimal) -> int:
    """Convert an amount with at most 2 decimal places to integer cents."""
    if quantize(amount) != amount:
        raise InvalidAmount(f"{amount} has more than 2 decimal places")
    return int(amount * 100)


def from_cents(cents: int) -> Decimal:
    return quantize(Decimal(cents) / 100)


def _readings(token: str) -> set[Decimal]:
    """Every amount a number written in a message can mean: "1.234,50", "23.4", "2.150"."""
    if "," in token:  # Italian: dots group thousands, the comma marks the decimals
        whole, _, decimals = token.rpartition(",")
        return {Decimal(f"{whole.replace('.', '')}.{decimals}")} if "," not in whole else set()
    groups = token.split(".")
    readings = set()
    if len(groups) > 1 and all(len(g) == 3 for g in groups[1:]):
        readings.add(Decimal("".join(groups)))  # "2.150" is two thousand one hundred fifty
    if len(groups) <= 2:
        readings.add(Decimal(token))  # "23.4", "12"
    return readings


def written_amounts(text: str) -> set[Decimal]:
    """Every amount written in `text`, read in the formats the user types.

    Generous by design: a date's "28/10" adds 28 and 10. The set only lets a parsed amount
    through; it never invents one.
    """
    return {amount for token in _NUMBER.findall(text) for amount in _readings(token)}
