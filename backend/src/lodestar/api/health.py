import asyncio
from datetime import UTC, datetime, timedelta
from importlib.metadata import version
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError

from lodestar.adapters.backup_folder import backup_folder, last_backup, target_problem
from lodestar.adapters.db.engine import current_revision
from lodestar.adapters.db.inbound_repo import InboundRepository
from lodestar.adapters.llm_probe import llm_reachable
from lodestar.config.settings import Settings
from lodestar.jobs.telegram_poll import gap_exceeded

router = APIRouter(prefix="/api", tags=["health"])


class LlmEndpoint(BaseModel):
    """One model server and the tasks configured on it (#273)."""

    base_url: str
    reachable: bool
    models: list[str]  # parse, chat, vision, embed


class LlmStatus(BaseModel):
    reachable: bool  # every server answers
    base_url: str  # the default, llm.base_url
    endpoints: list[LlmEndpoint] = []


class DatabaseStatus(BaseModel):
    reachable: bool
    revision: str | None


class BackupStatus(BaseModel):
    enabled: bool
    last_backup: datetime | None
    folder: str | None  # as configured; relative paths live under the data dir
    error: str | None = None  # why backups are paused: the folder's drive isn't there (#260)


class TelegramStatus(BaseModel):
    enabled: bool
    source: Literal["polling", "relay"]
    last_poll: datetime | None
    gap_warning: bool  # polling only: over 24 h since the last poll, some messages may be lost
    # The relay (#243): the last successful read, the error since, and whether it looks fine
    # (read in the last 5 minutes, no error); None when polling.
    relay_last_read: datetime | None = None
    relay_error: str | None = None
    relay_reachable: bool | None = None


class StartupProblem(BaseModel):
    """Why the app started in error mode (#259): the file, the field when known, the message."""

    file: str | None
    field: str | None
    message: str


class JobOut(BaseModel):
    """A background job or a dependency (telegram, relay, ollama) as last seen (#261)."""

    name: str
    last_run: datetime | None
    last_ok: datetime | None
    last_error: str | None
    last_error_at: datetime | None
    failing_since: datetime | None  # None: fine now


class HealthResponse(BaseModel):
    status: Literal["ok", "error"]  # error: started in error mode, see `problems`
    version: str
    # None in error mode: nothing past the problem was started
    llm: LlmStatus | None = None
    database: DatabaseStatus | None = None
    backup: BackupStatus | None = None
    telegram: TelegramStatus | None = None
    problems: list[StartupProblem] = []
    jobs: list[JobOut] = []  # what ran in the background and what's failing (#261)


def get_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_db_path(request: Request) -> Path:
    db: Path = request.app.state.db_path
    return db


def _database_status(db: Path) -> DatabaseStatus:
    try:
        return DatabaseStatus(reachable=True, revision=current_revision(db))
    except SQLAlchemyError:
        return DatabaseStatus(reachable=False, revision=None)


def _backup_status(request: Request, db: Path) -> BackupStatus:
    folder = backup_folder(request.app.state.config, db.parent)
    if folder is None:
        return BackupStatus(enabled=False, last_backup=None, folder=None)
    configured = next(
        t.path for t in request.app.state.config.settings.backup.targets if t.kind == "folder"
    )
    return BackupStatus(
        enabled=True,
        last_backup=last_backup(folder),
        folder=configured,
        error=target_problem(folder),
    )


RELAY_STALE = timedelta(minutes=5)  # ten missed reads


def _telegram_status(request: Request, settings: Settings) -> TelegramStatus:
    source = request.app.state.config.settings.telegram.source
    if not settings.telegram_enabled:
        return TelegramStatus(enabled=False, source=source, last_poll=None, gap_warning=False)
    repo = InboundRepository(request.app.state.engine)
    now = datetime.now(UTC)
    if source == "polling":
        last = repo.last_poll_at()
        return TelegramStatus(
            enabled=True, source=source, last_poll=last, gap_warning=gap_exceeded(last, now)
        )
    read, error = repo.relay_status()
    if missing := settings.relay_missing():
        error = f"Missing in .env: {', '.join(missing)}"
    fine = error is None and read is not None and now - read <= RELAY_STALE
    return TelegramStatus(
        enabled=True,
        source=source,
        last_poll=None,
        gap_warning=False,
        relay_last_read=read,
        relay_error=error,
        relay_reachable=fine,
    )


async def _llm_status(request: Request, settings: Settings) -> LlmStatus:
    """Each distinct server, checked once, with the models configured on it (#273)."""
    models = request.app.state.config.settings.models
    tasks: dict[str, list[str]] = {}
    for task in ("parse", "chat", "vision", "embed"):
        model = getattr(models, task)
        if model is not None:
            tasks.setdefault(settings.endpoint(model).base_url, []).append(task)
    answers = await asyncio.gather(*(llm_reachable(url) for url in tasks))
    endpoints = [LlmEndpoint(base_url=url, reachable=ok, models=names)
                 for (url, names), ok in zip(tasks.items(), answers, strict=True)]  # fmt: skip
    return LlmStatus(reachable=all(e.reachable for e in endpoints),
                     base_url=settings.llm_base_url, endpoints=endpoints)  # fmt: skip


@router.get("/health")
async def health(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[Path, Depends(get_db_path)],
) -> HealthResponse:
    return HealthResponse(
        status="ok",
        version=version("lodestar"),
        llm=await _llm_status(request, settings),
        database=_database_status(db),
        backup=_backup_status(request, db),
        jobs=[
            JobOut(
                name=s.name,
                last_run=s.last_run,
                last_ok=s.last_ok,
                last_error=s.last_error,
                last_error_at=s.last_error_at,
                failing_since=s.failing_since,
            )
            for s in request.app.state.job_status.snapshot()
        ],
        telegram=_telegram_status(request, settings),
    )
