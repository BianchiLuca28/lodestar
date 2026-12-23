"""A first start without config/ (#196): the example is copied so the app can start, and marked,
so Piano says the plan is the example and opens the plan interview. Applying a plan proposal
removes the mark. Nothing that is already in config/ is ever overwritten.

All or nothing (#258): the example is copied into `config/.first-start.partial/` first, then each
item is moved into place with `settings.yaml` last. config/ counts as present only once
`settings.yaml` is there, so a first start stopped halfway is simply done again. config/ itself is
never renamed: in Docker it is a mounted folder."""

import os
import shutil
from pathlib import Path

MARKER = ".example-plan"
NOTE = "config/ was copied from config.example/ at the first start; Piano builds your plan.\n"
PARTIAL = ".first-start.partial"
LAST = "settings.yaml"


def ensure_config(config_dir: Path, example_dir: Path) -> bool:
    """Copy the example into `config_dir` when it has no settings.yaml; whether it did."""
    if (config_dir / LAST).exists():
        return False
    config_dir.mkdir(parents=True, exist_ok=True)
    partial = config_dir / PARTIAL
    shutil.rmtree(partial, ignore_errors=True)  # what a start stopped halfway left
    shutil.copytree(example_dir, partial)
    (partial / MARKER).write_text(NOTE, encoding="utf-8")
    items = sorted((p for p in partial.iterdir()), key=lambda p: p.name == LAST)
    for item in items:
        target = config_dir / item.name
        if target.exists() and item.name != MARKER:
            continue  # never overwrite what the user has
        if target.is_dir():
            shutil.rmtree(target)
        os.replace(item, target)
    shutil.rmtree(partial, ignore_errors=True)
    return True


def is_example(config_dir: Path) -> bool:
    return (config_dir / MARKER).exists()


def clear_example(config_dir: Path) -> None:
    (config_dir / MARKER).unlink(missing_ok=True)
