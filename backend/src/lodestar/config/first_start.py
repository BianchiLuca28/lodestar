"""A first start without config/ (#196): the example is copied so the app can start, and marked,
so Piano says the plan is the example and opens the plan interview. Applying a plan proposal
removes the mark. Nothing that is already in config/ is ever overwritten."""

import shutil
from pathlib import Path

MARKER = ".example-plan"
NOTE = "config/ was copied from config.example/ at the first start; Piano builds your plan.\n"


def ensure_config(config_dir: Path, example_dir: Path) -> bool:
    """Copy the example into `config_dir` when it has no settings.yaml; whether it did."""
    if (config_dir / "settings.yaml").exists():
        return False
    config_dir.mkdir(parents=True, exist_ok=True)
    for item in example_dir.iterdir():
        target = config_dir / item.name
        if target.exists():
            continue
        if item.is_dir():
            shutil.copytree(item, target)
        else:
            shutil.copy2(item, target)
    (config_dir / MARKER).write_text(NOTE, encoding="utf-8")
    return True


def is_example(config_dir: Path) -> bool:
    return (config_dir / MARKER).exists()


def clear_example(config_dir: Path) -> None:
    (config_dir / MARKER).unlink(missing_ok=True)
