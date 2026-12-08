"""rules.yaml written back from the Regole form (issue #169, ADR 0030).

The current file is loaded round-trip with ruamel.yaml and only the values that changed are set
in place, so the user's comments, key order and inline `{ … }` / `[ … ]` style survive.
Decimals are written exactly, never as floats. The previous file is kept as rules.yaml.bak and
the new one replaces it atomically (a temporary file in the same folder, then os.replace).
"""

import os
import re
import shutil
from collections.abc import Sequence
from decimal import Decimal
from io import StringIO
from pathlib import Path
from typing import Any

from pydantic import BaseModel
from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.representer import RoundTripRepresenter

from lodestar.config.models import Rule

FIXED = ("kind", "plan_section")  # never written from the form
_OPEN = re.compile(r"\{(?=[^\s}])")
_CLOSE = re.compile(r"(?<=[^\s{])\}")


def _pad_braces(text: str) -> str:
    """ruamel writes inline maps as {a: b}; the user's file had { a: b }. Comments untouched."""
    lines = []
    for line in text.split("\n"):
        code, hash_, comment = line.partition(" #")
        lines.append(_CLOSE.sub(" }", _OPEN.sub("{ ", code)) + hash_ + comment)
    return "\n".join(lines)


def _decimal(representer: RoundTripRepresenter, value: Decimal) -> Any:
    if value == value.to_integral_value():
        return representer.represent_scalar("tag:yaml.org,2002:int", str(int(value)))
    return representer.represent_scalar("tag:yaml.org,2002:float", str(value))


def _yaml() -> YAML:
    yaml = YAML()
    yaml.preserve_quotes = True
    yaml.width = 4096  # never re-wrap the user's long lines
    yaml.indent(mapping=2, sequence=4, offset=2)
    yaml.representer.add_representer(Decimal, _decimal)
    return yaml


def _same(old: Any, new: Any) -> bool:
    """Equal as values: 550 (int in the file) and Decimal('550.00') are the same."""
    if isinstance(old, bool) or isinstance(new, bool):
        return old is new
    if isinstance(old, int | float | Decimal) and isinstance(new, int | float | Decimal):
        return Decimal(str(old)) == Decimal(str(new))
    return bool(old == new)


def _like(sibling: Any, value: Any) -> Any:
    """A new mapping styled like its siblings (inline when they are)."""
    if isinstance(value, dict):
        item = CommentedMap(value)
        if isinstance(sibling, CommentedMap) and sibling.fa.flow_style():
            item.fa.set_flow_style()
        return item
    return value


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
                old.append(_like(old[0] if len(old) else None, value))
        del old[len(new) :]
        return old
    return old if _same(old, new) else new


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
    yaml = _yaml()
    doc = yaml.load(raw.replace("\r\n", "\n"))  # ruamel drops blank lines in CRLF files
    for item, rule in zip(doc["rules"], rules, strict=True):
        defaults = {
            (info.alias or name): info.default for name, info in type(rule).model_fields.items()
        }
        fields = {
            key: value
            for key, value in _fields(rule).items()
            if key in item or not _same(defaults.get(key), value)
        }
        _merge(item, fields)
    out = StringIO()
    yaml.dump(doc, out)
    text = out.getvalue()
    if "{ " in raw:
        text = _pad_braces(text)
    if "\r\n" in raw:
        text = text.replace("\r\n", "\n").replace("\n", "\r\n")
    shutil.copy2(path, path.with_name(path.name + ".bak"))
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(text.encode("utf-8"))
    os.replace(temporary, path)
