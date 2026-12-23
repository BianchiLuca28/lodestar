"""rules.yaml written back from the Regole form (issue #169, ADR 0030).

The current file is loaded round-trip and only the values that changed are set in place, so the
user's comments, key order and inline style survive (adapters/yaml_file.py).
"""

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from pydantic import BaseModel
from ruamel.yaml.comments import CommentedMap, CommentedSeq

from lodestar.adapters.config_store import write_config
from lodestar.adapters.yaml_file import dump, like, load, same
from lodestar.config.models import Rule

FIXED = ("kind", "plan_section")  # never written from the form


def _merge(old: Any, new: Any) -> Any:
    """`new` written over `old`, reusing `old`'s containers so their style and comments stay."""
    if isinstance(old, CommentedMap) and isinstance(new, dict):
        for key, value in new.items():
            if value is None:
                old.pop(key, None)
            elif key in old:
                old[key] = _merge(old[key], value)
            else:
                old[key] = value
        return old
    if isinstance(old, CommentedSeq) and isinstance(new, list):
        for i, value in enumerate(new):
            if i < len(old):
                old[i] = _merge(old[i], value)
            else:
                old.append(like(old[0] if len(old) else None, value))
        del old[len(new) :]
        return old
    return old if same(old, new) else new


def _fields(rule: BaseModel) -> dict[str, Any]:
    """The rule's values by YAML name; a default the file doesn't spell out stays unwritten."""
    data = rule.model_dump(by_alias=True, mode="python")
    for name, info in type(rule).model_fields.items():
        key = info.alias or name
        if key in FIXED:
            data.pop(key, None)
    return data


def write_rules(path: Path, rules: Sequence[Rule]) -> None:
    """Write `rules` over the file's, which must have the same kinds in the same order."""
    raw = path.read_bytes().decode("utf-8")
    doc = load(raw)
    for item, rule in zip(doc["rules"], rules, strict=True):
        defaults = {
            (info.alias or name): info.default for name, info in type(rule).model_fields.items()
        }
        fields = {
            key: value
            for key, value in _fields(rule).items()
            if key in item or not same(defaults.get(key), value)
        }
        _merge(item, fields)
    write_config(path.parent, {path.name: dump(doc, raw)})  # backed up, flushed (#258)
