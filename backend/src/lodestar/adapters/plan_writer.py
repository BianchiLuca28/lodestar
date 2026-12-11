"""A built plan written into config/ (issue #195, ADR 0032): rendered, previewed, checked, applied.

The YAML files are merged into the current ones with a ruamel round trip: a rule is matched by
its `kind`, a pillar by its `id`, so where a value only changes the user's comments and layout
stay; a key the new plan no longer has is removed. settings.yaml gets only
`plan_agent.disclaimer`, categories.yaml only the `discretionary` flags. plan.md is written whole.
What the preview shows is exactly what "Applica" writes.
"""

import difflib
import shutil
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ruamel.yaml.comments import CommentedMap, CommentedSeq

from lodestar.adapters.yaml_file import dump, like, load, replace_file, same
from lodestar.config.loader import PLAN_FILE, ConfigError, load_config
from lodestar.config.models import AppConfig
from lodestar.config.plan_files import BuiltPlan

FILES = (PLAN_FILE, "accounts.yaml", "buckets.yaml", "rules.yaml", "instrument_policy.yaml",
         "categories.yaml", "settings.yaml")  # fmt: skip
KEYS = ("kind", "id")  # how list items are matched between the old file and the new plan


@dataclass(frozen=True)
class FilePreview:
    name: str
    before: str
    after: str
    diff: str  # unified diff, empty when unchanged

    @property
    def changed(self) -> bool:
        return self.before != self.after


def _key(item: Any) -> tuple[str, Any] | None:
    if isinstance(item, Mapping):
        for key in KEYS:
            if key in item:
                return key, item[key]
    return None


def _replace(old: Any, new: Any) -> Any:
    """`new` written over `old`, reusing `old`'s containers so their comments and style stay;
    keys and items `new` doesn't have are dropped."""
    if isinstance(old, CommentedMap) and isinstance(new, Mapping):
        for key in [k for k in old if k not in new]:
            del old[key]
        for key, value in new.items():
            old[key] = _replace(old[key], value) if key in old else value
        return old
    if isinstance(old, CommentedSeq) and isinstance(new, list):
        olds = {_key(item): item for item in old if _key(item) is not None}
        keyed = bool(olds) and all(_key(item) is not None for item in new)
        if keyed and [_key(i) for i in old] == [_key(i) for i in new]:
            for i, value in enumerate(new):
                old[i] = _replace(old[i], value)
            return old
        if keyed:
            items = [
                _replace(olds[_key(v)], v) if _key(v) in olds else like(old[0], v) for v in new
            ]
            old.clear()
            old.extend(items)
            return old
        for i, value in enumerate(new):
            if i < len(old):
                old[i] = _replace(old[i], value)
            else:
                old.append(like(old[0] if len(old) else None, value))
        del old[len(new) :]
        return old
    return old if same(old, new) else new


def _merged(raw: str, new: Mapping[str, Any]) -> str:
    doc = load(raw) if raw.strip() else CommentedMap()
    for key, value in new.items():
        doc[key] = _replace(doc[key], value) if key in doc else value
    return dump(doc, raw)


def _read(path: Path) -> str:
    return path.read_bytes().decode("utf-8") if path.is_file() else ""


def render(config_dir: Path, built: BuiltPlan) -> dict[str, str]:
    """The plan files' new text, by name."""
    raw = {name: _read(config_dir / name) for name in FILES}
    out = {PLAN_FILE: built.plan_md.replace("\n", "\r\n") if "\r\n" in raw[PLAN_FILE]
           else built.plan_md}  # fmt: skip
    out["buckets.yaml"] = _merged(raw["buckets.yaml"], {"buckets": built.buckets})
    out["rules.yaml"] = _merged(raw["rules.yaml"], {"rules": built.rules})
    out["instrument_policy.yaml"] = _merged(raw["instrument_policy.yaml"], built.policy)

    accounts = load(raw["accounts.yaml"])
    if built.new_accounts:
        if any(a.get("is_default") for a in built.new_accounts):
            for item in accounts["accounts"]:
                if item.get("is_default"):
                    del item["is_default"]  # one default account only
        for account in built.new_accounts:
            accounts["accounts"].append(CommentedMap(account))
    out["accounts.yaml"] = dump(accounts, raw["accounts.yaml"])

    categories = load(raw["categories.yaml"])
    for item in categories["categories"]:
        flag = item["name"] in built.discretionary
        if item.get("discretionary") is not flag:
            item["discretionary"] = flag
    out["categories.yaml"] = dump(categories, raw["categories.yaml"])

    settings = load(raw["settings.yaml"])
    agent = settings.get("plan_agent")
    if agent is None:
        settings["plan_agent"] = CommentedMap(disclaimer=built.disclaimer)
    elif agent.get("disclaimer") != built.disclaimer:
        agent["disclaimer"] = built.disclaimer
    out["settings.yaml"] = dump(settings, raw["settings.yaml"])
    # A file whose values didn't change is left byte for byte as it was.
    return {name: raw[name] if _unchanged(name, raw[name], text) else text
            for name, text in out.items()}  # fmt: skip


def _unchanged(name: str, before: str, after: str) -> bool:
    if before == after or not before:
        return before == after
    if name == PLAN_FILE:
        return False
    return bool(load(before) == load(after))


def preview(config_dir: Path, texts: Mapping[str, str]) -> list[FilePreview]:
    out = []
    for name in FILES:
        before = _read(config_dir / name)
        after = texts[name]
        diff = "\n".join(difflib.unified_diff(
            before.replace("\r\n", "\n").splitlines(), after.replace("\r\n", "\n").splitlines(),
            fromfile=f"{name} (attuale)", tofile=f"{name} (proposta)", lineterm="", n=2,
        ))  # fmt: skip
        out.append(FilePreview(name, before, after, diff))
    return out


def check(config_dir: Path, texts: Mapping[str, str]) -> tuple[AppConfig | None, list[str]]:
    """The new files loaded exactly as at startup, from a copy of config/; problems if not."""
    with tempfile.TemporaryDirectory() as folder:
        copy = Path(folder) / "config"
        shutil.copytree(config_dir, copy)
        for name, text in texts.items():
            (copy / name).write_bytes(text.encode("utf-8"))
        try:
            return load_config(copy), []
        except ConfigError as exc:
            return None, str(exc).splitlines()


def apply(config_dir: Path, texts: Mapping[str, str]) -> list[str]:
    """Write the files that change (each previous one kept as .bak); the names written."""
    written = []
    for name in FILES:
        if texts[name] != _read(config_dir / name):
            replace_file(config_dir / name, texts[name])
            written.append(name)
    return written
