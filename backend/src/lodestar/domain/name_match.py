"""Names the model writes matched to the names the user configured (#263).

The agents' ledger filters must match exactly, but the model writes "ristorante" for
"🍝 Ristoranti", "contanti" for "Contanti" or "Lisbon" for the tag "vacanza-lisbona-2026". Words
are compared without case, accents or emoji, and by stem: a word of four letters or more loses
its final vowels ("ristoranti" and "ristorante" are both "ristorant")."""

import re
import unicodedata
from collections.abc import Sequence

_WORD = re.compile(r"[a-z0-9]+")
_MIN_STEM = 4


def _words(text: str) -> list[str]:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().casefold()
    return _WORD.findall(plain)


def _stem(word: str) -> str:
    if len(word) < _MIN_STEM or word.isdigit():
        return word
    return word.rstrip("aeiou") or word


def _stems(text: str) -> set[str]:
    return {_stem(w) for w in _words(text)}


def _score(wanted: set[str], name: str) -> int:
    """How many of the wanted words the name has (a short word must match whole)."""
    have = _stems(name)
    return sum(1 for w in wanted if w in have or (len(w) >= _MIN_STEM and any(
        h.startswith(w) or w.startswith(h) for h in have if len(h) >= _MIN_STEM)))  # fmt: skip


def best_match(wanted: str, names: Sequence[str]) -> str | None:
    """The configured name the model meant, or None when none is close or two are as close."""
    if not wanted.strip():
        return None
    if wanted in names:
        return wanted
    plain = " ".join(_words(wanted))
    same = [n for n in names if " ".join(_words(n)) == plain]
    if len(same) == 1:
        return same[0]
    stems = _stems(wanted)
    scored = sorted(((_score(stems, n), n) for n in names), reverse=True)
    if not scored or scored[0][0] == 0:
        return None
    if len(scored) > 1 and scored[1][0] == scored[0][0]:
        return None
    return scored[0][1]


def mentions(text: str, names: Sequence[str]) -> list[str]:
    """The names a free text refers to (a text search that also matches category names)."""
    stems = _stems(text)
    return [n for n in names if stems and _score(stems, n) > 0]
