"""Logging configured once at startup (#261): a timestamp, the level and the logger on every
line, one line per failure; tracebacks only at DEBUG (`LODESTAR_LOG_LEVEL=DEBUG`)."""

import logging
import os

FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
_HANDLER_NAME = "lodestar"


def configure_logging(level: str | None = None) -> None:
    """Idempotent: a second call (tests create many apps) adds no second handler."""
    root = logging.getLogger("lodestar")
    root.setLevel(level or os.environ.get("LODESTAR_LOG_LEVEL", "INFO"))
    if any(h.get_name() == _HANDLER_NAME for h in root.handlers):
        return
    handler = logging.StreamHandler()
    handler.set_name(_HANDLER_NAME)
    handler.setFormatter(logging.Formatter(FORMAT, DATE_FORMAT))
    root.addHandler(handler)
    root.propagate = True  # pytest's caplog and uvicorn's root still see the lines
    logging.getLogger("apscheduler").setLevel(logging.WARNING)  # no line per job run
