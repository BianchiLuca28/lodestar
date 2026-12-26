"""Pydantic models for the YAML files in config/ (design §9).

Every model forbids unknown fields, so a typo in a key fails loudly at startup.
"""

import re
from datetime import date
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Money = Annotated[Decimal, Field(ge=0, decimal_places=2)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


# settings.yaml


class LlmConfig(Strict):
    base_url: str = Field(pattern=r"^https?://")


Effort = Literal["none", "minimal", "low", "medium", "high", "xhigh"]


class ModelConfig(Strict):
    """One task's model (#273): a plain name (`parse: gpt-oss:20b`) uses `llm.base_url`; a
    mapping may name its own OpenAI-compatible server and how much the model thinks."""

    name: str = Field(min_length=1)
    base_url: str | None = Field(default=None, pattern=r"^https?://")
    reasoning_effort: Effort | None = None

    @model_validator(mode="before")
    @classmethod
    def _plain_name(cls, value: Any) -> Any:
        return {"name": value} if isinstance(value, str) else value


class ModelsConfig(Strict):
    parse: ModelConfig
    chat: ModelConfig
    vision: ModelConfig | None = None
    embed: ModelConfig


class BackupTarget(Strict):
    kind: Literal["folder", "s3"]
    enabled: bool = False
    path: str | None = None
    bucket: str | None = None
    region: str | None = None


class BackupConfig(Strict):
    schedule: Literal["daily"] = "daily"
    targets: list[BackupTarget] = []


class NotificationsConfig(Strict):
    telegram: bool = False
    digest_day: int = Field(default=1, ge=1, le=28)  # the digest is built from this day (#261)
    quiet_hours: list[str] = []  # ["22:00", "08:00"]: alerts and the digest wait (#261)

    @field_validator("quiet_hours")
    @classmethod
    def _two_times(cls, value: list[str]) -> list[str]:
        if not value:
            return value
        if len(value) != 2 or not all(re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", v) for v in value):
            raise ValueError('two times as "HH:MM", e.g. ["22:00", "08:00"], or an empty list')
        return value


class TelegramConfig(Strict):
    # Where Telegram updates come from (#243): the bot API directly, or the AWS relay (ADR 0035).
    source: Literal["polling", "relay"] = "polling"


class LedgerConfig(Strict):
    adjustment_category: str  # category of the lines that close a balance-check gap


class LineCategory(Strict):
    category: str
    subcategory: str | None = None


class TradeCashCategory(Strict):
    """A trade's cash line (excluded from stats): one category, the subcategory by asset class."""

    category: str
    subcategories: dict[Literal["equity_etf", "money_market_etf", "govt_bond"], str] = {}


class PortfolioConfig(Strict):
    trade_account: str  # broker account trades settle on, unless a trade names another
    trade_cash: TradeCashCategory  # the line moving the trade's value + accrued interest
    trade_fees: LineCategory  # fees and stamp duty; must count in stats (spending)
    trade_taxes: LineCategory  # taxes withheld on a sale; must count in stats
    # coupons and dividends received (#139), excluded from stats; None: the model suggests one
    trade_coupons: LineCategory | None = None


class AssetMapping(Strict):
    asset_class: Literal["equity_etf", "money_market_etf", "govt_bond"]
    bucket: str
    isin: str | None = None  # per-ticker overrides only: fills a missing ISIN
    ticker: str | None = None  # per-ticker overrides only: the ticker to keep in Lodestar


class ImportAdjustment(Strict):
    """A one-off line the plan asks the initial import to add (e.g. a pre-tracking realignment)."""

    date: date
    amount: Money
    account: str
    direction: Literal["in", "out"]
    category: str
    note: str


class InitialImportConfig(Strict):
    # "Asset" label in the spreadsheet → instrument class and bucket; unmapped labels are skipped.
    asset_classes: dict[str, AssetMapping] = {}
    instruments: dict[str, AssetMapping] = {}  # per-ticker override of the label mapping
    skip_tickers: list[str] = []  # positions and their trades left out on purpose
    # Positions never traded are imported only if listed here; omit the key to keep them all.
    watchlist: list[str] | None = None
    adjustment: ImportAdjustment | None = None


class PlanAgentConfig(Strict):
    """The plan agent's disclaimer and budgets (design §6.4 guidelines 3 and 5, #170)."""

    # Added by code to every answer shown; the plan says what it should be.
    disclaimer: str = (
        "Queste indicazioni applicano il tuo piano: non sono una consulenza finanziaria "
        "personalizzata."
    )
    max_tool_calls: int = Field(default=8, ge=1, le=20)
    tool_timeout_s: float = Field(default=15, gt=0)
    answer_timeout_s: float = Field(default=180, gt=0)


class AlertsConfig(Strict):
    """Event alerts on Telegram (design §8, #173): one switch per kind, all on by default."""

    safety_valve: bool = True  # the valve fired this month
    contributions: bool = True  # transfer or savings plan not found after its day
    p3_order: bool = True  # the quarterly P3 order is due, with the picked bond
    coupon: bool = True  # a coupon was received: it goes into the next order
    maturity: bool = True  # a bond matures within 30 days
    p4_review: bool = True  # P4 above its review threshold: time to decide
    planned_expense: bool = True  # a planned expense due within 60 days
    rule_breach: bool = True  # any other rule in breach


class ChatAgentConfig(Strict):
    """The chat agent's budgets (design §6.4 guideline 3, #187); its disclaimer is plan_agent's."""

    max_tool_calls: int = Field(default=8, ge=1, le=20)
    tool_timeout_s: float = Field(default=15, gt=0)
    answer_timeout_s: float = Field(default=180, gt=0)
    # Earlier turns of a thread sent with a question, at most (#188): estimated in code; the
    # rest of the model's context is left for the prompt, this question's tool results and the
    # answer.
    history_tokens: int = Field(default=6000, ge=500, le=100_000)


class SettingsFile(Strict):
    locale: Literal["it", "en"] = "it"
    currency: Literal["EUR"] = "EUR"
    timezone: str = "Europe/Rome"
    llm: LlmConfig
    models: ModelsConfig
    ledger: LedgerConfig
    portfolio: PortfolioConfig
    initial_import: InitialImportConfig = InitialImportConfig()
    backup: BackupConfig = BackupConfig()
    notifications: NotificationsConfig = NotificationsConfig()
    telegram: TelegramConfig = TelegramConfig()
    plan_agent: PlanAgentConfig = PlanAgentConfig()
    chat_agent: ChatAgentConfig = ChatAgentConfig()
    alerts: AlertsConfig = AlertsConfig()


# accounts.yaml, categories.yaml, buckets.yaml


class Account(Strict):
    name: str
    type: Literal["cash", "bank", "broker", "postal"]
    bucket: str
    is_default: bool = False


class AccountsFile(Strict):
    accounts: list[Account] = Field(min_length=1)


class Category(Strict):
    name: str
    discretionary: bool
    stats: bool = True  # false: its lines never count as income or expenses (issue #106)
    subcategories: list[str] = []


class CategoriesFile(Strict):
    categories: list[Category] = Field(min_length=1)


class Bucket(Strict):
    id: str
    name: str
    purpose: str
    risk: str
    target: Any = None  # a number, a {min, max} range or {months_of_spending}
    monthly_contribution: Money
    horizon: date | str
    expected_house_date: date | None = None


class BucketsFile(Strict):
    buckets: list[Bucket] = Field(min_length=1)


# rules.yaml (design §6.2): one model per kind


class RuleBase(Strict):
    plan_section: list[str] = Field(min_length=1)


class DiscretionaryCap(RuleBase):
    kind: Literal["discretionary_cap"]
    limit: Money
    period: Literal["month"] = "month"
    net_of_refunds: bool = True


class P1Range(RuleBase):
    kind: Literal["p1_range"]
    account: str
    min: Money
    max: Money


class SafetyValve(RuleBase):
    kind: Literal["safety_valve"]
    account: str
    below: Money
    reduced_transfer: dict[str, Money]


class SurplusDestination(Strict):
    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)

    bucket: str
    from_: date | None = Field(default=None, alias="from")
    until: date | None = None


class Surplus(RuleBase):
    kind: Literal["surplus"]
    account: str
    above: Money
    keep: Money
    when: Literal["quarter_end"] = "quarter_end"
    destination: list[SurplusDestination] = Field(min_length=1)


class Transfer(Strict):
    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)

    from_: str = Field(alias="from")
    to: str
    amount: Money
    by_day: int = Field(ge=1, le=28)


class SavingsPlan(Strict):
    instrument: str
    amount: Money
    by_day: int = Field(ge=1, le=28)
    start: date | None = None


class Contributions(RuleBase):
    kind: Literal["contributions"]
    transfer: Transfer
    savings_plan: SavingsPlan | None = None


class CashAnchor(Strict):
    """The bucket's cash the user read on the broker at the end of `date` (#166)."""

    date: date
    amount: Money


class QuarterlyOrder(RuleBase):
    kind: Literal["quarterly_order"]
    bucket: str
    months: list[int] = Field(min_length=1)
    cash_from: CashAnchor | None = None  # None: counted from the ledger's first line


class MaturityReinvestment(RuleBase):
    kind: Literal["maturity_reinvestment"]
    bucket: str
    within_days: int = Field(gt=0)


class P3Horizon(RuleBase):
    kind: Literal["p3_horizon"]
    bucket: str
    switch_to: str
    months_before_house_date: int = Field(gt=0)


class TrajectoryPoint(Strict):
    date: date
    value: Money


class Trajectory(RuleBase):
    """The bucket's projected value at some dates (copied from the plan's trajectory table);
    the projection between two points is a straight line (issue #101)."""

    kind: Literal["trajectory"]
    bucket: str
    warning_below: Money
    points: list[TrajectoryPoint] = []

    @field_validator("points")
    @classmethod
    def _one_per_date_in_order(cls, points: list[TrajectoryPoint]) -> list[TrajectoryPoint]:
        dates = [p.date for p in points]
        if dates != sorted(set(dates)):
            raise ValueError("trajectory points must have distinct dates, oldest first")
        return points


class EmergencyFund(RuleBase):
    kind: Literal["emergency_fund"]
    bucket: str
    months_of_spending: int = Field(gt=0)
    average_over_months: int = Field(gt=0)


class NeverTouch(RuleBase):
    kind: Literal["never_touch"]
    buckets: list[str] = Field(min_length=1)


class SavingsRate(RuleBase):
    """The monthly savings rate to stay at or above (issue #116): a fraction, 0.50 is 50%."""

    kind: Literal["savings_rate"]
    min: Decimal = Field(gt=0, le=1, decimal_places=4)


class P4ReviewThreshold(RuleBase):
    kind: Literal["p4_review_threshold"]
    bucket: str
    above: Money


Rule = Annotated[
    DiscretionaryCap
    | P1Range
    | SafetyValve
    | Surplus
    | Contributions
    | QuarterlyOrder
    | MaturityReinvestment
    | P3Horizon
    | Trajectory
    | EmergencyFund
    | NeverTouch
    | SavingsRate
    | P4ReviewThreshold,
    Field(discriminator="kind"),
]


class RulesFile(Strict):
    rules: list[Rule]


# instrument_policy.yaml


class BondPairItem(Strict):
    country: str
    name: str
    isin: str
    maturity: date
    lot: Money | None = None


class BucketPolicy(Strict):
    allowed: list[str | dict[str, Any]] = []
    alternation_pair: list[BondPairItem] | None = None
    fallback: str | None = None
    under_review: list[str] = []


class InstrumentPolicyFile(Strict):
    buckets: dict[str, BucketPolicy]
    never_buy: list[str] = []


# The whole config


class AppConfig(Strict):
    settings: SettingsFile
    accounts: list[Account]
    categories: list[Category]
    buckets: list[Bucket]
    rules: list[Rule]
    instrument_policy: InstrumentPolicyFile
    plan: str

    @property
    def default_account(self) -> Account:
        return next(a for a in self.accounts if a.is_default)

    def bucket(self, bucket_id: str) -> Bucket:
        return next(b for b in self.buckets if b.id == bucket_id)
