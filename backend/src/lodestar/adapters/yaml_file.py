"""YAML config files written back in place (ADR 0030, ADR 0032).

ruamel.yaml round trip: the user's comments, key order and inline `{ … }` / `[ … ]` style
survive. Decimals are written exactly, never as floats. The previous file is kept as `.bak` and
the new one replaces it atomically (a temporary file in the same folder, then os.replace).
"""

import os
import re
import shutil
from decimal import Decimal
from io import StringIO
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap
from ruamel.yaml.representer import RoundTripRepresenter

_OPEN = re.compile(r"\{(?=[^\s}])")
_CLOSE = re.compile(r"(?<=[^\s{])\}")


def pad_braces(text: str) -> str:
    """ruamel writes inline maps as {a: b}; the user's file had { a: b }. Comments untouched."""
    lines = []
    for line in text.split("\n"):
        code, hash_, comment = line.partition(" #")
        padded = _CLOSE.sub(" }", _OPEN.sub("{ ", code))
        if hash_:  # the comment stays where it was: give back the spaces the braces took
            grown = len(padded) - len(code)
            trimmed = padded.rstrip(" ")
            padded = trimmed + " " * max(len(padded) - len(trimmed) - grown, 0)
        lines.append(padded + hash_ + comment)
    return "\n".join(lines)


def _decimal(representer: RoundTripRepresenter, value: Decimal) -> Any:
    if value == value.to_integral_value():
        return representer.represent_scalar("tag:yaml.org,2002:int", str(int(value)))
    return representer.represent_scalar("tag:yaml.org,2002:float", str(value))


def _null(representer: RoundTripRepresenter, value: None) -> Any:
    return representer.represent_scalar("tag:yaml.org,2002:null", "null")


def roundtrip_yaml() -> YAML:
    yaml = YAML()
    yaml.preserve_quotes = True
    yaml.width = 4096  # never re-wrap the user's long lines
    yaml.indent(mapping=2, sequence=4, offset=2)
    yaml.representer.add_representer(Decimal, _decimal)
    yaml.representer.add_representer(type(None), _null)
    yaml.representer.ignore_aliases = lambda data: True  # an equal value twice: no &id001
    return yaml


def same(old: Any, new: Any) -> bool:
    """Equal as values: 550 (int in the file) and Decimal('550.00') are the same."""
    if isinstance(old, bool) or isinstance(new, bool):
        return old is new
    if isinstance(old, int | float | Decimal) and isinstance(new, int | float | Decimal):
        return Decimal(str(old)) == Decimal(str(new))
    return bool(old == new)


def like(sibling: Any, value: Any) -> Any:
    """A new mapping styled like its siblings (inline when they are)."""
    if isinstance(value, dict):
        item = CommentedMap(value)
        if isinstance(sibling, CommentedMap) and sibling.fa.flow_style():
            item.fa.set_flow_style()
        return item
    return value


def load(raw: str) -> Any:
    """A file's text loaded for a round trip (ruamel drops blank lines in CRLF files)."""
    return roundtrip_yaml().load(raw.replace("\r\n", "\n"))


def dump(doc: Any, raw: str) -> str:
    """`doc` as text in the style of the file it came from (`raw`)."""
    out = StringIO()
    roundtrip_yaml().dump(doc, out)
    text = out.getvalue()
    if "{ " in raw:
        text = pad_braces(text)
    if "\r\n" in raw:
        text = text.replace("\r\n", "\n").replace("\n", "\r\n")
    return text


def replace_file(path: Path, text: str) -> None:
    """Write `text` over `path` atomically, keeping the previous file as `<name>.bak`."""
    if path.exists():
        shutil.copy2(path, path.with_name(path.name + ".bak"))
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(text.encode("utf-8"))
    os.replace(temporary, path)
