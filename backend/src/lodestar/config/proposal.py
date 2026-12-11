"""A plan proposal (issue #195, ADR 0032): the user's answers, from which code builds the plan.

The template is fixed: the four pillars P1 liquidity, P2 emergency fund, P3 house, P4 long term;
the thirteen rule kinds; instruments chosen from the lists below. Accounts and categories must
already be in accounts.yaml and categories.yaml; the builder checks them against the config.
"""

from datetime import date
from decimal import Decimal
from typing import Literal, Self

from pydantic import Field, model_validator

from lodestar.config.models import Money, Strict

Country = Literal["IT", "DE", "FR", "ES"]  # government bonds the template allows
P2Holding = Literal["money_market_etf", "deposit_account", "short_bonds"]
P4Instrument = Literal["VWCE", "SWDA"]
P4ReviewAdd = Literal["EIMI"]
MONEY_MARKET_ETF = "XEON"  # P2's ETF, and P3's fallback in its last months


class Profile(Strict):
    name: str = Field(min_length=1)
    age: int | None = Field(default=None, ge=16, le=100)
    city: str | None = None
    job: str | None = None
    net_income: Money = Field(gt=0)  # a month's net salary
    payments_per_year: int = Field(default=12, ge=12, le=14)
    salary_day: int | None = Field(default=None, ge=1, le=31)
    notes: str | None = None  # anything else the profile should say (debts, rent…)


class Flows(Strict):
    essential_spending: Money = Field(gt=0)  # a month's living costs, as the user estimates them
    liquidity_account: str  # P1: pays every expense
    broker_account: str  # receives the monthly transfer for P3 and P4
    transfer_day: int = Field(ge=1, le=28)


class EmergencyAnswers(Strict):
    months_of_spending: int = Field(default=6, ge=1, le=24)
    average_over_months: int = Field(default=12, ge=1, le=36)
    holdings: list[P2Holding] = Field(min_length=1)
    deposit_account: str | None = None  # a conto deposito in accounts.yaml
    short_bond_countries: list[Country] = []  # government bonds maturing within 12 months

    @model_validator(mode="after")
    def _details_match_holdings(self) -> Self:
        if ("deposit_account" in self.holdings) != (self.deposit_account is not None):
            raise ValueError("deposit_account is needed exactly when P2 holds a deposit account")
        if ("short_bonds" in self.holdings) != bool(self.short_bond_countries):
            raise ValueError("short_bond_countries are needed exactly when P2 holds short bonds")
        return self


class Bond(Strict):
    country: Country
    name: str = Field(min_length=1)
    isin: str = Field(pattern=r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")
    maturity: date
    lot: Money | None = None  # minimum nominal, when the broker sells whole lots only


class House(Strict):
    house_date: date
    target: Money = Field(gt=0)
    monthly_contribution: Money
    current_value: Money  # P3 today
    cash: Money  # P3's cash read on the broker
    cash_date: date  # the evening it was read
    pair: list[Bond] = Field(min_length=2, max_length=2)
    order_months: list[int] = Field(default=[1, 4, 7, 10], min_length=1)
    reinvest_within_days: int = Field(default=30, gt=0)
    switch_months_before: int = Field(default=12, gt=0)

    @model_validator(mode="after")
    def _pair_fits_the_house(self) -> Self:
        if self.pair[0].country == self.pair[1].country:
            raise ValueError("the bond pair alternates two countries")
        for bond in self.pair:
            if bond.maturity > self.house_date:
                raise ValueError(f"{bond.name} matures after the house date")
        if any(not 1 <= m <= 12 for m in self.order_months):
            raise ValueError("order months are 1 to 12")
        return self


class LongTerm(Strict):
    monthly_contribution: Money
    instrument: P4Instrument = "VWCE"
    savings_plan_day: int = Field(ge=1, le=28)
    review_above: Money = Field(gt=0)
    review_add: P4ReviewAdd | None = "EIMI"
    horizon: str = "25+ years"


class Spending(Strict):
    discretionary: list[str] = Field(min_length=1)  # category names from categories.yaml
    cap: Money = Field(gt=0)
    savings_rate: Decimal = Field(gt=0, le=1, decimal_places=4)


class PlannedItem(Strict):
    name: str = Field(min_length=1)
    amount: Money = Field(gt=0)
    expected: str | None = None  # as the plan says it: "2027", "spring"
    expected_date: date | None = None  # for Spese pianificate


class NewAccount(Strict):
    """An account the user named that accounts.yaml doesn't have yet (#196): added on Applica."""

    name: str = Field(min_length=1)
    type: Literal["bank", "broker", "postal"]
    bucket: Literal["P1", "P2", "P3"]
    is_default: bool = False  # the account messages use when they name none


class PlanProposal(Strict):
    profile: Profile
    goals: list[str] = []  # in the user's words; the template's when empty
    flows: Flows
    emergency: EmergencyAnswers
    house: House
    long_term: LongTerm
    spending: Spending
    planned: list[PlannedItem] = []
    disclaimer: str = Field(min_length=1)
    new_accounts: list[NewAccount] = []
