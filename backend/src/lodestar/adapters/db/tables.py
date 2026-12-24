"""SQLModel tables (design §5). Money columns are integer cents; accounts and categories are
config names, not foreign keys."""

import datetime as dt
from typing import ClassVar

from sqlalchemy import CheckConstraint, ForeignKeyConstraint, Index, UniqueConstraint, text
from sqlmodel import Field, SQLModel

SOURCES = ("manual", "telegram", "receipt", "bank_xlsx", "import", "adjustment")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class Transaction(SQLModel, table=True):
    __tablename__: ClassVar[str] = "transactions"
    __table_args__ = (
        CheckConstraint("amount_cents > 0", name="amount_positive"),
        CheckConstraint("from_account IS NOT NULL OR to_account IS NOT NULL", name="has_account"),
        CheckConstraint(_in("source", SOURCES), name="known_source"),
    )

    id: int | None = Field(default=None, primary_key=True)
    date: dt.date = Field(index=True)
    amount_cents: int
    from_account: str | None = Field(default=None, index=True)
    to_account: str | None = Field(default=None, index=True)
    category: str = Field(index=True)
    subcategory: str | None = None
    note: str | None = None
    tag: str | None = Field(default=None, index=True)
    exclude_from_stats: bool = False
    source: str = "manual"
    created_at: dt.datetime  # UTC
    # UTC: created_at at creation, then the time of the last edit (#92). Required by the app;
    # the SQLite column stays nullable (no table rebuild), and every write path sets it.
    updated_at: dt.datetime = Field(nullable=True)


class BalanceCheck(SQLModel, table=True):
    __tablename__: ClassVar[str] = "balance_checks"

    id: int | None = Field(default=None, primary_key=True)
    account: str = Field(index=True)
    date: dt.date
    real_balance_cents: int
    computed_balance_cents: int
    adjustment_transaction_id: int | None = Field(default=None, foreign_key="transactions.id")
    created_at: dt.datetime


class PlannedExpense(SQLModel, table=True):
    __tablename__: ClassVar[str] = "planned_expenses"
    __table_args__ = (
        CheckConstraint("amount_cents > 0", name="amount_positive"),
        CheckConstraint(_in("status", ("planned", "done", "cancelled")), name="known_status"),
    )

    id: int | None = Field(default=None, primary_key=True)
    name: str
    amount_cents: int
    expected_date: dt.date | None = None
    status: str = "planned"
    note: str | None = None


class Instrument(SQLModel, table=True):
    __tablename__: ClassVar[str] = "instruments"

    id: int | None = Field(default=None, primary_key=True)
    ticker: str | None = None
    isin: str = Field(unique=True)
    name: str
    asset_class: str  # equity_etf · money_market_etf · govt_bond
    tax_rate: str  # Decimal as text, e.g. "0.125"
    price_provider: str | None = "manual"  # yfinance · borsa_italiana · manual
    price_symbol: str | None = None  # yfinance only, e.g. VWCE.DE
    bucket: str
    maturity: dt.date | None = None
    coupon_kind: str | None = None  # fixed · zero · step_up; None: not filled in yet
    coupon_rate: str | None = None  # fixed only; Decimal as text, e.g. "0.0325"
    coupon_dates: str | None = None  # e.g. "05-15,11-15"
    coupon_steps: str | None = None  # step-up only, e.g. "2026-11-15:0.02,2029-11-15:0.03"


class PriceRow(SQLModel, table=True):
    """One price per instrument per day (design §5 `prices`, issue #98). ETFs: € per unit;
    bonds: % of nominal. `source` is the price source that gave it, or manual."""

    __tablename__: ClassVar[str] = "prices"
    __table_args__ = (UniqueConstraint("instrument_id", "date", name="one_price_per_day"),)

    id: int | None = Field(default=None, primary_key=True)
    instrument_id: int = Field(foreign_key="instruments.id", index=True)
    date: dt.date
    price: str  # Decimal as text, exact
    source: str  # yfinance · borsa_italiana · manual


class Trade(SQLModel, table=True):
    __tablename__: ClassVar[str] = "trades"
    __table_args__ = (CheckConstraint(_in("side", ("buy", "sell")), name="known_side"),)

    id: int | None = Field(default=None, primary_key=True)
    date: dt.date
    instrument_id: int = Field(foreign_key="instruments.id", index=True)
    side: str
    # Decimals as text, exact. Bonds: nominal and price in % of nominal (4 decimals).
    # ETFs: units and € price.
    quantity: str
    price: str
    accrued_interest_cents: int = 0
    fees_cents: int = 0
    taxes_cents: int = 0  # withheld on a sale
    account: str
    # The lines the trade wrote and owns (ADR 0023): cash, then fees and taxes if any.
    transaction_id: int | None = Field(default=None, foreign_key="transactions.id")
    fees_transaction_id: int | None = Field(default=None, foreign_key="transactions.id")
    taxes_transaction_id: int | None = Field(default=None, foreign_key="transactions.id")


DRAFT_SOURCES = ("telegram", "receipt", "bank_xlsx")


class BankImport(SQLModel, table=True):
    """One uploaded bank statement (issue #134): its account, format and report. The file
    itself is not kept."""

    __tablename__: ClassVar[str] = "bank_imports"

    id: int | None = Field(default=None, primary_key=True)
    account: str
    format: str  # a ColumnMap's name, e.g. "intesa"
    file_name: str
    created_at: dt.datetime  # UTC
    rows_read: int  # movements below the header, drafted or skipped
    skipped: str  # JSON list of {row, reason}


class BankFormat(SQLModel, table=True):
    """A bank format the user mapped (issue #144): its header and columns, read like the
    built-in column maps (ADR 0024)."""

    __tablename__: ClassVar[str] = "bank_formats"

    id: int | None = Field(default=None, primary_key=True)
    label: str = Field(unique=True)  # shown to the user, e.g. "Revolut"
    header: str  # JSON list of the column titles that identify it
    columns: str  # JSON: the user's Columns (domain/bank_formats.py)
    created_at: dt.datetime  # UTC


class Draft(SQLModel, table=True):
    """Proposed lines waiting for approval; their history lives in draft_versions."""

    __tablename__: ClassVar[str] = "drafts"
    __table_args__ = (
        CheckConstraint(_in("status", ("pending", "approved", "rejected")), name="known_status"),
        CheckConstraint(_in("source", DRAFT_SOURCES), name="known_source"),
        # One draft per Telegram message, even if the app stops mid-step (#253).
        Index(
            "uq_drafts_inbound_message",
            "inbound_message_id",
            unique=True,
            sqlite_where=text("inbound_message_id IS NOT NULL"),
        ),
    )

    id: int | None = Field(default=None, primary_key=True)
    status: str = Field(default="pending", index=True)
    version: int = 1
    source: str
    origin_text: str | None = None
    inbound_message_id: int | None = Field(default=None, foreign_key="inbound_messages.id")
    confidence: float | None = None
    review_note: str | None = None  # why the parser could not produce valid lines
    created_at: dt.datetime  # UTC
    decided_at: dt.datetime | None = None
    telegram_sent_at: dt.datetime | None = None  # UTC; sent with ✅/❌ buttons (design §7)
    telegram_closed_at: dt.datetime | None = None  # UTC; its message shows the outcome (ADR 0022)
    # Sends Telegram refused (#252): after a few the draft stays in the Inbox only.
    telegram_attempts: int = Field(default=0, sa_column_kwargs={"server_default": "0"})
    # The statement it was read from (#134); bank drafts are never sent to Telegram.
    # No foreign key: migration 0019 adds the column without rebuilding drafts.
    bank_import_id: int | None = Field(default=None, index=True)
    # "queued" while the model has yet to suggest a category (#137); None otherwise.
    suggestion: str | None = None
    bank_category: str | None = None  # the bank's own category, a hint for the suggestion
    # JSON: the trade a broker's movement proposes (#139); approved only through the trade form
    proposal: str | None = None
    # A receipt draft's photo under data/receipts/ and what the OCR model read (#141, #142, #156)
    photo_file: str | None = None
    photo_text: str | None = None


class DraftVersion(SQLModel, table=True):
    __tablename__: ClassVar[str] = "draft_versions"
    __table_args__ = (CheckConstraint(_in("author", ("ai", "user")), name="known_author"),)

    id: int | None = Field(default=None, primary_key=True)
    draft_id: int = Field(foreign_key="drafts.id", index=True)
    version: int
    lines: str  # JSON list of lines; amounts as strings, exact
    author: str
    created_at: dt.datetime
    # The Telegram message this version was sent in; a reply to it corrects the draft (§6.1).
    telegram_message_id: int | None = Field(default=None, index=True)


class InboundMessage(SQLModel, table=True):
    """A raw Telegram update from the user, before any interpretation (CONTEXT: Inbound message)."""

    __tablename__: ClassVar[str] = "inbound_messages"
    __table_args__ = (
        CheckConstraint(_in("kind", ("text", "photo", "document", "callback")), name="known_kind"),
    )

    id: int | None = Field(default=None, primary_key=True)
    telegram_update_id: int = Field(unique=True)
    kind: str
    chat_id: int
    message_id: int | None = None
    text: str | None = None
    file_id: str | None = None
    file_path: str | None = None  # a kept photo, under data/receipts/ (#141)
    sent_at: dt.datetime  # UTC, when the user sent it: relative dates resolve against this
    received_at: dt.datetime  # UTC
    processed_at: dt.datetime | None = Field(default=None, index=True)
    raw: str  # the update as JSON
    # Failed tries at reading it (#252). After a few it is given up: processed, with `failed_at`
    # set until the user retries or dismisses it in the Inbox.
    attempts: int = Field(default=0, sa_column_kwargs={"server_default": "0"})
    failed_at: dt.datetime | None = None  # UTC
    error: str | None = None  # the last failure, one line
    # An edit of the message `message_id` in the same chat (#254), applied to it or its draft.
    edited: bool = Field(default=False, sa_column_kwargs={"server_default": "0"})
    media: str | None = None  # a message Lodestar can't read: "sticker", "voice"… (#254)
    ack_message_id: int | None = None  # the poller's "Ricevuto" for it: a reply finds it (#255)


class AppState(SQLModel, table=True):
    """Small key-value facts the app remembers between runs (e.g. the last Telegram poll)."""

    __tablename__: ClassVar[str] = "app_state"

    key: str = Field(primary_key=True)
    value: str


class TransactionEmbedding(SQLModel, table=True):
    """One past transaction in the few-shot example index; rebuilt from `transactions` at will."""

    __tablename__: ClassVar[str] = "transaction_embeddings"

    transaction_id: int = Field(foreign_key="transactions.id", primary_key=True, ondelete="CASCADE")
    model: str
    text: str
    embedding: bytes


class TripRow(SQLModel, table=True):
    """A trip opened with /viaggio: new drafts sent while it is active get its tag (§7, F9)."""

    __tablename__: ClassVar[str] = "trips"

    id: int | None = Field(default=None, primary_key=True)
    tag: str
    started_at: dt.datetime  # UTC
    expires_at: dt.datetime  # UTC
    ended_at: dt.datetime | None = None  # UTC, set by /fine
    announced_at: dt.datetime | None = None  # UTC, when the bot said it expired (#82)


class DigestRow(SQLModel, table=True):
    """A monthly digest (#172): built once per month, sent once, the latest shown on Piano."""

    __tablename__: ClassVar[str] = "digests"

    month: str = Field(primary_key=True)  # YYYY-MM, the month it was sent in
    text: str  # as sent on Telegram
    built_at: dt.datetime  # UTC
    sent_at: dt.datetime | None = None  # UTC; None: not sent (Telegram off or failed)


class SentAlertRow(SQLModel, table=True):
    """An event alert sent on Telegram (#173): its key, so the same event is never sent twice."""

    __tablename__: ClassVar[str] = "sent_alerts"

    key: str = Field(primary_key=True)  # kind plus month, date, line or instrument
    kind: str
    text: str  # as sent
    sent_at: dt.datetime  # UTC


class KnowledgeFileRow(SQLModel, table=True):
    """A file of knowledge/ or of the manual as last read (#185, #194); `error` set: no text."""

    __tablename__: ClassVar[str] = "knowledge_files"

    source: str = Field(primary_key=True)  # "knowledge" (the user's) or "manual" (Lodestar's)
    path: str = Field(primary_key=True)  # relative to its folder, with forward slashes
    sha256: str
    model: str  # the embedding model its chunks were embedded with
    pages: int | None = None  # None: Markdown
    unread_pages: int  # scanned pages left unread: no OCR model then
    chunks: int
    error: str | None = None  # a key the UI translates: unreadable, no_text, failed
    indexed_at: dt.datetime  # UTC
    # A read that failed (#260): the error's message, the failures in a row, the next try (UTC)
    failure: str | None = None
    attempts: int = Field(default=0, sa_column_kwargs={"server_default": "0"})
    retry_at: dt.datetime | None = None


class KnowledgeOcrPage(SQLModel, table=True):
    """A scanned page's OCR text, by the file's content (#260): a scan cut short resumes, and a
    renamed file isn't read again. Removed once no indexed file has that content."""

    __tablename__: ClassVar[str] = "knowledge_ocr_pages"

    sha256: str = Field(primary_key=True)
    page: int = Field(primary_key=True)
    text: str


class KnowledgeChunkRow(SQLModel, table=True):
    """One passage of a knowledge file, with its vector (#185)."""

    __tablename__: ClassVar[str] = "knowledge_chunks"
    __table_args__ = (
        ForeignKeyConstraint(
            ["source", "path"],
            ["knowledge_files.source", "knowledge_files.path"],
            ondelete="CASCADE",
        ),
        Index("ix_knowledge_chunks_source_path", "source", "path"),
    )

    id: int | None = Field(default=None, primary_key=True)
    source: str
    path: str
    ordinal: int  # its place in the file
    section: str | None = None
    page_from: int | None = None
    page_to: int | None = None
    text: str
    embedding: bytes


class PlanProposalRow(SQLModel, table=True):
    """A plan proposal (#195, ADR 0032): the answers as JSON, pending until applied or discarded."""

    __tablename__: ClassVar[str] = "plan_proposals"
    __table_args__ = (
        CheckConstraint(_in("status", ("pending", "applied", "discarded")), name="known_status"),
    )

    id: int | None = Field(default=None, primary_key=True)
    status: str = "pending"
    proposal: str  # PlanProposal as JSON
    created_at: dt.datetime  # UTC
    decided_at: dt.datetime | None = None  # UTC


class ChatThreadRow(SQLModel, table=True):
    """A chat conversation (#188); its turns live in the LangGraph checkpointer's tables."""

    __tablename__: ClassVar[str] = "chat_threads"

    id: str = Field(primary_key=True)
    title: str | None = None  # None until the first question gives it one
    created_at: dt.datetime  # UTC
    updated_at: dt.datetime  # UTC: the last question asked
    pending_question: str | None = None  # asked, not answered yet (#256)
    pending_at: dt.datetime | None = None  # UTC: when it was asked


class IdempotencyKey(SQLModel, table=True):
    """The first answer to a save sent with this key (#261); kept 24 hours."""

    __tablename__: ClassVar[str] = "idempotency_keys"

    route: str = Field(primary_key=True)  # "transactions", "trades"
    key: str = Field(primary_key=True)  # made by the form, one per opening
    response: str  # the answer as JSON
    created_at: dt.datetime  # UTC
