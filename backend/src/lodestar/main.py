"""App factory. Run with: uvicorn --factory lodestar.main:create_app"""

import logging
import os
import threading
from collections.abc import AsyncIterator, Callable, Mapping
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import FastAPI
from langchain_core.language_models import BaseChatModel

from lodestar.adapters.agent_log import AgentLog
from lodestar.adapters.backup_folder import (
    backup_folder,
    backup_if_due,
    target_problem,
)
from lodestar.adapters.config_store import recover_config
from lodestar.adapters.db.drafts_repo import DraftRepository
from lodestar.adapters.db.engine import MigrationFailed, db_path, make_engine, migrate
from lodestar.adapters.db.examples_index import ExampleIndex
from lodestar.adapters.db.inbound_repo import InboundRepository
from lodestar.adapters.db.instruments_repo import InstrumentRepository
from lodestar.adapters.db.knowledge_index import KnowledgeIndex
from lodestar.adapters.db.prices_repo import PriceRepository
from lodestar.adapters.db.transactions_repo import TransactionRepository
from lodestar.adapters.db.trips_repo import TripRepository
from lodestar.adapters.embeddings import Embedder, OpenAICompatEmbedder
from lodestar.adapters.job_status import JobStatus
from lodestar.adapters.llm import chat_model
from lodestar.adapters.outage import Outage
from lodestar.adapters.prices.borsa_italiana import BorsaItalianaProvider
from lodestar.adapters.prices.yfinance import YFinanceProvider
from lodestar.adapters.receipt_store import FOLDER as RECEIPTS
from lodestar.adapters.receipt_store import ReceiptStore
from lodestar.adapters.relay import HttpRelayClient
from lodestar.adapters.telegram import HttpTelegramClient
from lodestar.ai.conversation import Conversations
from lodestar.ai.graphs.parse_message import ParseContext
from lodestar.ai.graphs.plan_interview import PlanInterview
from lodestar.api import (
    ask,
    balances,
    bank_formats,
    bank_imports,
    bonds,
    buckets,
    config,
    drafts,
    errors,
    health,
    instruments,
    knowledge,
    manual,
    overview,
    plan,
    plan_interview,
    plan_proposal,
    planned_expenses,
    positions,
    receipts,
    rules,
    trades,
    transactions,
)
from lodestar.api import chat as chat_api
from lodestar.api import inbound as inbound_api
from lodestar.api.receipts import Reading
from lodestar.api.startup_error import error_app, problems_of
from lodestar.api.streaming import AgentRuns
from lodestar.config.catalog import catalog_of
from lodestar.config.first_start import ensure_config
from lodestar.config.loader import ConfigError, load_config
from lodestar.config.models import AppConfig
from lodestar.config.settings import Settings
from lodestar.domain.digest import OrderDue
from lodestar.domain.ports import PriceProvider
from lodestar.domain.prices import MARKET_CLOSED_AT
from lodestar.domain.rules import RuleStatus
from lodestar.domain.trips import ROME
from lodestar.jobs.alerts import run_alerts
from lodestar.jobs.digest import DIGEST_DELAY_MIN, order_due, rule_statuses, run_monthly_digest
from lodestar.jobs.knowledge import KNOWLEDGE_DELAY_MIN, ocr_with, sync_knowledge
from lodestar.jobs.parse_inbound import Receipts, parse_pending, safe_sync
from lodestar.jobs.prices import refresh_prices
from lodestar.jobs.relay_poll import safe_relay
from lodestar.jobs.suggest_categories import CategorySuggester
from lodestar.jobs.telegram_commands import announce_expired, handle_commands
from lodestar.jobs.telegram_drafts import (
    answer_replies_to_decided,
    close_decided,
    handle_callbacks,
    notify_drafts,
)
from lodestar.jobs.telegram_edits import apply_edits
from lodestar.jobs.telegram_poll import safe_poll
from lodestar.jobs.warmup import WARMUP_DELAY_S, warm_up
from lodestar.logging_setup import configure_logging

log = logging.getLogger(__name__)
# httpx logs every request's address at INFO, and a Telegram address holds the bot token (#244).
for _name in ("httpx", "httpcore"):
    logging.getLogger(_name).setLevel(logging.WARNING)


def plan_status(app: FastAPI) -> tuple[list[RuleStatus], OrderDue | None]:
    """/stato's plan part (#209): today's rule statuses and the next P3 order, as on Piano."""
    config, engine = app.state.config, app.state.engine
    today = datetime.now(ROME).date()
    return rule_statuses(config, engine, today), order_due(config, engine, today)


def scheduled_backup(db: Path, folder: Path) -> None:
    """The hourly backup. An unplugged drive raises TargetMissing: the job status logs it once
    and shows it on /api/health and in the sidebar (#260, #261)."""
    backup_if_due(db, folder, datetime.now(UTC))


def add_job(
    scheduler: BackgroundScheduler, status: JobStatus, job: Callable[[], object], *args: Any,
    id: str, **kwargs: Any,
) -> None:  # fmt: skip
    """A scheduled job that records its last run and error, logged once per outage (#261)."""
    scheduler.add_job(lambda: status.run(id, job), *args, id=id, **kwargs)


def create_app(
    app_config: AppConfig | None = None,
    settings: Settings | None = None,
    embedder: Embedder | None = None,
    price_providers: Mapping[str, PriceProvider] | None = None,
    chat: BaseChatModel | None = None,
    vision: BaseChatModel | None = None,
    config_dir: Path | None = None,  # where rules.yaml is written back (#169)
) -> FastAPI:
    configure_logging()  # timestamps and levels, one line per failure (#261)
    if app_config is None:
        # A change to config/ the app was stopped in the middle of is undone first (#258).
        recover_config(config_dir or Settings.config_dir())
        # A first start without config/ copies the example and marks it (#196).
        if ensure_config(config_dir or Settings.config_dir(), Settings.example_config_dir()):
            log.warning("no config/ found: copied config.example/; build your plan on Piano")
        # An invalid config opens the app in error mode, naming the file and field (#259, ADR
        # 0036): never half-configured, and never a container restarting in a loop.
        try:
            app_config = load_config(config_dir or Settings.config_dir())
        except ConfigError as exc:
            log.error("config/ is invalid, starting in error mode:\n%s", exc)
            return error_app(problems_of(str(exc)))
    settings = settings or Settings.from_config(app_config)
    db = db_path(settings.data_dir)
    folder = backup_folder(app_config, settings.data_dir)
    # An existing database is copied first (#259); to the data folder when the backup
    # folder's drive isn't there (#260), never to a folder created on the wrong disk.
    copies = folder if folder is not None and target_problem(folder) is None else None
    try:
        migrate(db, copies or settings.data_dir / "backups")
    except MigrationFailed as exc:
        log.error("%s: starting in error mode", exc)
        return error_app(problems_of(str(exc), default_file=db.name))

    prices_from = price_providers or {
        "yfinance": YFinanceProvider(),
        "borsa_italiana": BorsaItalianaProvider(),
    }
    rome = ZoneInfo(app_config.settings.timezone)
    embed_model = app_config.settings.models.embed
    embedder = embedder or OpenAICompatEmbedder(settings.llm_base_url, embed_model)
    examples = ExampleIndex(db, embedder, embed_model)
    knowledge_index = KnowledgeIndex(db, embedder, embed_model)  # the course material (#185)
    manual_index = KnowledgeIndex(db, embedder, embed_model, source="manual")  # the manual (#194)
    # The parse model reads Telegram messages and suggests imported lines' categories.
    parser = chat or chat_model(settings.llm_base_url, app_config.settings.models.parse)
    # The OCR model reads receipt photos (#140, #141); slow on a CPU, so a longer timeout.
    vision_model = app_config.settings.models.vision
    if vision is None and vision_model:
        vision = chat_model(settings.llm_base_url, vision_model, 300)
    photos = ReceiptStore(settings.data_dir / RECEIPTS)

    @asynccontextmanager
    async def lifespan(started: FastAPI) -> AsyncIterator[None]:
        # Photos of uploads the app stopped reading in the middle (#257).
        swept = photos.sweep_uploads(DraftRepository(started.state.engine).photo_files())
        if swept:
            log.info("removed %d receipt photos no draft uses", len(swept))
        # Catch-up instead of a fixed time: the PC may be on once a week. Runs at startup,
        # then hourly; a backup is made only when the newest one is over a day old.
        scheduler = BackgroundScheduler(timezone=UTC)
        status: JobStatus = app.state.job_status
        ollama: Outage = app.state.outages["ollama"]
        if folder is not None:
            add_job(
                scheduler,
                status,
                lambda: scheduled_backup(db, folder),
                "interval",
                hours=1,
                next_run_time=datetime.now(UTC),
                id="backup",
            )
        # Prices catch up the same way: an instrument is fetched when its price is over a day
        # old, once a day at most; Borsa Italiana once more after the close (jobs/prices.py).
        add_job(
            scheduler,
            status,
            lambda: refresh_prices(
                InstrumentRepository(app.state.engine),
                PriceRepository(app.state.engine),
                prices_from,
                datetime.now(rome).date(),
                after_close=datetime.now(rome).time() >= MARKET_CLOSED_AT,
            ),
            "interval",
            hours=1,
            next_run_time=datetime.now(UTC),
            max_instances=1,
            id="prices",
        )
        # Backfill the few-shot index from existing transactions; retried while Ollama is off.
        add_job(
            scheduler,
            status,
            lambda: safe_sync(app.state.examples, ollama),
            "interval",
            hours=1,
            next_run_time=datetime.now(UTC),
            max_instances=1,
            id="examples",
        )
        # Imported bank lines still waiting for a category: after a restart, or once the model
        # is back (#137). An upload also starts a run at once.
        add_job(
            scheduler,
            status,
            app.state.suggester.run,
            "interval",
            minutes=10,
            next_run_time=datetime.now(UTC),
            max_instances=1,
            id="suggestions",
        )
        send_digest = None
        source = app_config.settings.telegram.source
        relay_missing = settings.relay_missing() if source == "relay" else []
        if settings.telegram_enabled and relay_missing:
            # Never fall back to polling behind the user's back: Telegram's webhook points at
            # the relay, so getUpdates would fail anyway. /api/health shows what's missing.
            log.error("telegram.source is relay but .env lacks %s: Telegram is not read",
                      ", ".join(relay_missing))  # fmt: skip
        if settings.telegram_enabled and not relay_missing:
            assert settings.telegram_bot_token and settings.telegram_user_id is not None
            client = HttpTelegramClient(settings.telegram_bot_token)
            inbound = InboundRepository(app.state.engine)
            user_id = settings.telegram_user_id
            ctx = ParseContext.from_config(app_config)
            drafts = DraftRepository(app.state.engine)
            trips = TripRepository(app.state.engine)
            receipts = Receipts(
                vision, photos, lambda chat_id, text: client.send_message(chat_id, text)
            )

            relay = (
                HttpRelayClient(settings.relay_url, settings.relay_key)
                if source == "relay" and settings.relay_url and settings.relay_key
                else None
            )

            def poll_and_parse(
                client: HttpTelegramClient, inbound: InboundRepository, user: int
            ) -> None:
                # One job, so parsing never races the poll; a down LLM leaves messages pending.
                if relay is None:
                    safe_poll(client, inbound, user, datetime.now(UTC), photos,
                              outage=app.state.outages["telegram_api"])  # fmt: skip
                else:  # the relay keeps what arrived while the PC was off (ADR 0035, #243)
                    safe_relay(relay, client, inbound, user, datetime.now(UTC), photos,
                               outage=app.state.outages["relay"])  # fmt: skip
                # Button presses first: they need no LLM, so ✅/❌ work while Ollama is off.
                handle_callbacks(
                    client,
                    inbound,
                    drafts,
                    catalog_of(app.state.config),
                    on_approved=lambda: safe_sync(app.state.examples, ollama),
                )
                apply_edits(client, inbound, drafts)  # edited messages (#254); no LLM either
                handle_commands(  # also needs no LLM: /stato's plan comes from code
                    client, inbound, drafts, trips, plan=lambda: plan_status(app)
                )
                announce_expired(client, trips, user)  # a trip ran out by itself
                answer_replies_to_decided(client, inbound, drafts)
                close_decided(client, drafts, user)  # Inbox decisions show in the chat
                safe_sync(app.state.examples, ollama)
                # The user's subcategory names as of now, so new ones are picked up at once.
                used = TransactionRepository(app.state.engine).used_subcategories()
                current = ctx.with_subcategories(used)
                # New messages become drafts; replies to a pending draft correct it.
                parse_pending(
                    parser,
                    current,
                    inbound,
                    drafts,
                    app.state.examples.nearest,
                    trip_tag_at=trips.tag_at,  # the trip active when each message was sent
                    receipts=receipts,  # photos: read, then parsed like a message
                    outage=ollama,  # a down model: logged once, retried with a growing wait
                )
                notify_drafts(client, drafts, user)  # new drafts and versions back with ✅/❌

            add_job(
                scheduler,
                status,
                lambda: poll_and_parse(client, inbound, user_id),
                "interval",
                seconds=30,
                next_run_time=datetime.now(UTC),
                max_instances=1,
                id="telegram",
            )

            def send_digest(text: str) -> None:
                client.send_message(user_id, text)

            # Event alerts (#173): no model needed, so at startup, then hourly; each once.
            add_job(
                scheduler,
                status,
                lambda: run_alerts(
                    app.state.config, app.state.engine, datetime.now(UTC), send_digest
                ),
                "interval",
                hours=1,
                next_run_time=datetime.now(UTC),
                max_instances=1,
                id="alerts",
            )

        # The monthly digest (#172): built once a month at startup or the first hourly run after
        # the 1st, sent once; with Telegram off it is only kept for Piano.
        add_job(
            scheduler,
            status,
            lambda: run_monthly_digest(
                app.state.config,
                app.state.engine,
                app.state.plan_chat,
                app.state.agent_log,
                datetime.now(UTC),
                send_digest,
            ),
            "interval",
            hours=1,
            # A few minutes after startup, so the chat model is not loaded while the other
            # startup jobs are calling Ollama.
            next_run_time=datetime.now(UTC) + timedelta(minutes=DIGEST_DELAY_MIN),
            max_instances=1,
            id="digest",
        )

        # The knowledge index (#185): a file is read only when new or changed, so the hourly run
        # is cheap; a minute after startup, after the startup jobs' first model calls, since a
        # scan may keep the OCR model busy.
        add_job(
            scheduler,
            status,
            lambda: sync_knowledge(
                app.state.knowledge,
                settings.knowledge_dir,
                ocr_with(app.state.vision) if app.state.vision is not None else None,
            ),
            "interval",
            hours=1,
            next_run_time=datetime.now(UTC) + timedelta(minutes=KNOWLEDGE_DELAY_MIN),
            max_instances=1,
            id="knowledge",
        )
        # The manual (#194) at once (#212): a few short pages, embedded in seconds the first
        # time and never again while unchanged, so a question about the app right after
        # startup finds it.
        add_job(
            scheduler,
            status,
            lambda: sync_knowledge(app.state.manual, settings.manual_dir, None),
            "interval",
            hours=1,
            next_run_time=datetime.now(UTC),
            max_instances=1,
            id="manual",
        )
        # The chat and parse models loaded once, a few seconds after startup (#262), so a first
        # question isn't cut by its timeout while the model loads. Not with injected models.
        if chat is None:
            models = app_config.settings.models
            add_job(
                scheduler,
                status,
                lambda: warm_up(settings.llm_base_url, models.chat, models.parse),
                "date",
                run_date=datetime.now(UTC) + timedelta(seconds=WARMUP_DELAY_S),
                id="warmup",
            )
        scheduler.start()
        app.state.scheduler = scheduler
        try:
            yield
        finally:
            scheduler.shutdown(wait=False)

    app = FastAPI(title="Lodestar", lifespan=lifespan)
    app.state.config = app_config
    app.state.config_dir = config_dir or Settings.config_dir()
    app.state.settings = settings
    app.state.db_path = db
    app.state.examples = examples
    # Each job's last run and error, and the dependencies that are down (#261).
    app.state.job_status = JobStatus()
    app.state.outages = {
        name: Outage(name, app.state.job_status) for name in ("telegram_api", "relay", "ollama")
    }
    app.state.knowledge = knowledge_index
    app.state.manual = manual_index
    app.state.engine = make_engine(db)
    app.state.photos = photos
    app.state.receipts_reading = Reading()  # uploads being read now (#257)
    app.state.vision = vision  # the OCR model; None: receipts can't be read
    app.state.parser = parser
    # The plan agent's model (#170): models.chat, timed out per answer.
    agent = app_config.settings.plan_agent
    app.state.plan_chat = chat or chat_model(
        settings.llm_base_url, app_config.settings.models.chat, agent.answer_timeout_s
    )
    app.state.agent_log = AgentLog(settings.data_dir / "logs" / "plan_agent.jsonl")
    # The chat agent (#187) runs on the same models.chat, with its own budgets and log.
    app.state.chat_model = app.state.plan_chat
    app.state.chat_log = AgentLog(settings.data_dir / "logs" / "chat_agent.jsonl")
    # No cloud tracing (design §6.4 guideline 9): LangChain/LangSmith stay off whatever the
    # environment says; the steps go to data/logs only.
    os.environ["LANGSMITH_TRACING"] = "false"
    os.environ["LANGCHAIN_TRACING_V2"] = "false"
    app.state.conversations = Conversations(db)  # chat threads, kept by the checkpointer (#188)
    # The plan interview (#196) keeps its one thread in the same checkpointer.
    # Its own lock: an interview reply waiting on the model never holds up the chat (#256).
    app.state.plan_interview = PlanInterview(app.state.conversations.checkpointer, threading.Lock())
    app.state.agent_runs = AgentRuns()  # the chat answers being written, by thread (#256)

    def suggest_context() -> ParseContext:
        # The user's subcategory names as of now, as the Telegram parser sees them.
        used = TransactionRepository(app.state.engine).used_subcategories()
        return ParseContext.from_config(app.state.config).with_subcategories(used)

    app.state.parse_context = suggest_context
    app.state.suggester = CategorySuggester(
        DraftRepository(app.state.engine), parser, suggest_context, examples.nearest
    )
    app.include_router(health.router)
    app.include_router(config.router)
    app.include_router(transactions.router)
    app.include_router(balances.router)
    app.include_router(drafts.router)
    app.include_router(inbound_api.router)
    app.include_router(overview.router)
    app.include_router(instruments.router)
    app.include_router(positions.router)
    app.include_router(buckets.router)
    app.include_router(bonds.router)
    app.include_router(bank_imports.router)
    app.include_router(bank_formats.router)
    app.include_router(trades.router)
    app.include_router(receipts.router)
    app.include_router(rules.router)
    app.include_router(plan.router)
    app.include_router(plan_proposal.router)
    app.include_router(plan_interview.router)
    app.include_router(knowledge.router)
    app.include_router(manual.router)
    app.include_router(chat_api.router)
    app.include_router(ask.router)
    app.include_router(planned_expenses.router)
    errors.install(app)
    return app
