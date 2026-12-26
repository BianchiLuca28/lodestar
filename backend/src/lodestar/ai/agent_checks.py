"""Checks run in code on every plan-agent answer before the user sees it (design §6.4, #170).

- Grounding (guideline 4, invariant 2): every figure in the answer must appear in a tool result.
- Passive (guideline 5, invariant 3): no market-timing language (prices rising or falling,
  "buy the dip", news).
- Citations: only the rules and plan sections the tools actually returned are kept.
"""

import re
from collections.abc import Iterable, Sequence
from datetime import date
from decimal import Decimal, InvalidOperation

# Text that holds numbers which are not figures: dates, citations, plan section references.
_NOT_FIGURES = re.compile(
    r"\[[^\]]*\]"  # citations: [§5.6], [regola: discretionary_cap]
    r"|§\s*\d+(?:\.\d+)*"  # §6.4
    r"|\b\d{4}-\d{2}-\d{2}\b"  # 2027-01-31
    r"|\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b"  # 31/01/2027, 31/01
)
# An Italian number: 1.234,56 · 1.000 · 512,40 · 25. Not part of a word (ISINs) or a longer number.
_ITALIAN = re.compile(r"(?<![\w.,])(\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)?)(?![\w]|[.,]\d)")
_UNIT_AFTER = re.compile(r"\s*(?:€|%|euro\b|eur\b)", re.I)
_UNIT_BEFORE = re.compile(r"€\s*$")
_PLAIN = re.compile(r"-?\d+(?:\.\d+)?")  # numbers as the tools write them: 1500.00, 0.25
# English thousands, as the manual writes them (#194): 16,384 is sixteen thousand, not 16.384.
_ENGLISH_THOUSANDS = re.compile(r"(?<![\w.,])\d{1,3}(?:,\d{3})+(?:\.\d+)?(?![\w]|[.,]\d)")
# Thousands grouped with a space, as models often write them: 2 312,50 (also no-break spaces).
_SPACE_GROUP = re.compile(r"(?<=\d)[^\S\r\n\t](?=\d{3}(?!\d))")  # any space but a line break


def _italian_value(token: str) -> Decimal | None:
    try:
        return Decimal(token.replace(".", "").replace(",", "."))
    except InvalidOperation:
        return None


def figures(text: str) -> list[tuple[str, Decimal]]:
    """The figures in an answer, as written and as values.

    A figure is a number with € or %, a number with decimals, or any number from 100 up that is
    not a year. Small whole numbers without a unit (2 lotti, 7 mesi) are counts, not figures.
    """
    clean = _NOT_FIGURES.sub(lambda m: " " * len(m.group()), text)
    clean = _SPACE_GROUP.sub(".", clean)
    found = []
    for match in _ITALIAN.finditer(clean):
        token = match.group(1)
        value = _italian_value(token)
        if value is None:
            continue
        unit = bool(_UNIT_AFTER.match(clean, match.end())) or bool(
            _UNIT_BEFORE.search(clean[: match.start()])
        )
        year = "," not in token and "." not in token and 1900 <= value <= 2100
        if unit or "," in token or (value >= 100 and not year):
            found.append((token, value))
    return found


def _known_values(sources: Iterable[str]) -> set[Decimal]:
    values: set[Decimal] = set()
    for text in sources:
        numbers = [Decimal(n) for n in _PLAIN.findall(text)]
        numbers += [v for t in _ITALIAN.findall(text) if (v := _italian_value(t)) is not None]
        numbers += [Decimal(t.replace(",", "")) for t in _ENGLISH_THOUSANDS.findall(text)]
        for n in numbers:
            # a fraction (0.25, -0.133) is also a percentage (25%, 13,3%)
            values |= {n, abs(n), n * 100, abs(n) * 100}
    return values


def ungrounded(answer: str, sources: Sequence[str]) -> list[str]:
    """The figures of the answer that no tool result contains, as written in the answer."""
    known = _known_values(sources)
    return [token for token, value in figures(answer) if value not in known]


_TIMING = [
    re.compile(p, re.I)
    for p in (
        r"buy(ing)? the dip",
        r"\b(prices?|markets?|yields?|rates?)\s+(are|is|keep)\s+"
        r"(rising|falling|dropping|going (up|down)|climbing)",
        r"\b(good|right|best) time to (buy|sell)",
        r"\bwait (for|until) (a|the)? ?(dip|drop|correction|prices?)",
        r"\b(prezz[oi]|quotazion[ei]|mercat[oi]|borsa|rendiment[oi]|tass[oi])\s+"
        r"((st(a|anno)|è|sono|in)\s+){0,2}"
        r"(salendo|scendendo|crollando|calando|rialzo|ribasso|calo|salita|discesa)",
        r"\b(approfitt|sfrutt)\w*\s+(del|dei|della|di questo|di questa)\s+"
        r"(calo|ribass\w*|crollo|sconto|discesa|correzione)",
        r"\bmomento\s+(giusto|buono|ideale|migliore)\s+per\s+(comprare|vendere|entrare|uscire)",
        r"\b(aspett|attend)\w*\s+(che|un|una|il)\s+.{0,25}?(scend|sal|calo|ribasso|correzion)",
        r"\b(secondo|stando a|dalle?)\s+(le\s+)?(notizie|news)\b",
        r"\b(trend|momentum|rally)\b",
    )
]

# Buying more than the plan says, e.g. after a fall, "within the cap" (#263). A negation a few
# words before ("non devi comprare più VWCE") is the right answer, not timing.
_BUY_MORE = [
    re.compile(p, re.I)
    for p in (
        r"\b(compr|acquist)\w*\s+(di\s+)?più\s+(quote|vwce|etf|azioni|\w+\s*:)",
        r"\b(compr|acquist)\w*ne\s+(di\s+)?più\b",
        r"\bcompra\s+di\s+più\b",
        r"\bulteriori\s+quote\b",
    )
]
_NEGATED = re.compile(r"\b(non|mai|né|evita\w*)\b[^.!?\n]{0,30}$", re.I)


def market_timing(answer: str) -> list[str]:
    """The market-timing phrases in an answer (invariant 3: suggestions follow the plan only)."""
    found = [m.group(0) for p in _TIMING if (m := p.search(answer))]
    for p in _BUY_MORE:
        for m in p.finditer(answer):
            if not _NEGATED.search(answer[: m.start()]):
                found.append(m.group(0))
                break
    return found


_CITATION = re.compile(r"\s*\[(?:§\s*(?P<section>\d+(?:\.\d+)*)|regola:\s*(?P<rule>[a-z0-9_]+))\]")


# Any other bracketed citation the model writes ([regola: Versamenti del mese], [§ Calendario]).
_UNRESOLVED = re.compile(r"[^\S\n]*\[(?:regola|rule|§)[^\]\n]*\]", re.I)


_MONTHS = ("gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto",
           "settembre", "ottobre", "novembre", "dicembre")  # fmt: skip
_DATE = re.compile(
    r"(?<![\d.,])(?P<d>\d{1,2})/(?P<m>\d{1,2})(?:/(?P<y>\d{2,4}))?(?![\d,])"
    rf"|\b(?P<d2>\d{{1,2}})\s+(?P<mn>{'|'.join(_MONTHS)})(?:\s+(?P<y2>\d{{4}}))?\b",
    re.I,
)
# A deadline still to meet: "entro il", "scade il", "prima del", "fino al", "da fare il".
_AHEAD = re.compile(r"\b(entro|scade|scadrà|prima|fino|da fare|da eseguire)\b[^.;\n]{0,12}$", re.I)
# Words that put it in the past, anywhere in the same clause.
_PAST = re.compile(
    r"\b(era|erano|andava|andavano|doveva|dovevano|scadeva|scadut\w*|in ritardo|non ancora|"
    r"non (è|sono) stat\w*|non risult\w*|mancat\w*|già passat\w*|superat\w*|chius\w*)\b",
    re.I,
)


RECENT_DAYS = 62  # how far back a date with no year can be read as already past


def _when(match: re.Match[str], today: date) -> date | None:
    """The date written. Without a year it is past only within the last two months (an overdue
    deadline of this month or the last); older, it means the next one ("fino al 30/06")."""
    day = int(match["d"] or match["d2"])
    month = int(match["m"]) if match["m"] else _MONTHS.index(match["mn"].lower()) + 1
    year_text = match["y"] or match["y2"]
    try:
        if year_text:
            year = int(year_text) + (2000 if len(year_text) == 2 else 0)
            return date(year, month, day)
        this_year = date(today.year, month, day)
        last_year = date(today.year - 1, month, day)
    except ValueError:
        return None
    if this_year > today:  # ahead, unless it is really last December seen from January
        return last_year if (today - last_year).days <= RECENT_DAYS else this_year
    if (today - this_year).days <= RECENT_DAYS:
        return this_year
    return date(today.year + 1, month, day) if not (month == 2 and day == 29) else None


_SPACED_SLASH = re.compile(
    r"(?<!\d)(\d{1,2})[ \u00a0\u202f]*/[ \u00a0\u202f]*(\d{1,2})"
    r"(?:[ \u00a0\u202f]*/[ \u00a0\u202f]*(\d{2,4}))?(?!\d)"
)
_SPACED_ONLY = re.compile(r"(?<!\d)(\d{1,2})[\u00a0\u202f](\d{2})[\u00a0\u202f](\d{4})(?!\d)")


def tidy_dates(answer: str) -> str:
    """Dates the model spaced out ("15 / 12 / 2026", "30 06 2030" with no-break spaces)
    written as the app writes them, so the checks and the reader see 15/12/2026."""

    def slashed(m: re.Match[str]) -> str:
        return "/".join(g for g in m.groups() if g)

    def spaced(m: re.Match[str]) -> str:
        day, month, _ = (int(g) for g in m.groups())
        return "/".join(m.groups()) if 1 <= day <= 31 and 1 <= month <= 12 else m.group(0)

    return _SPACED_ONLY.sub(spaced, _SPACED_SLASH.sub(slashed, answer))


def stale_dates(answer: str, today: date) -> list[str]:
    """Dates before today that the answer introduces as a deadline still to meet ("entro il
    03/11" on 10/11), as written (#264). Written as past ("era dovuto il 03/11", "andava fatto
    entro il 03/11") they pass, as do today and later dates."""
    found = []
    for clause in re.split(r"[.;:\n]", tidy_dates(answer)):
        if _PAST.search(clause):
            continue
        for match in _DATE.finditer(clause):
            when = _when(match, today)
            if when is not None and when < today and _AHEAD.search(clause[: match.start()]):
                found.append(match.group(0))
    return found


_SECTION_NO = r"\d+(?:\.\d+)*"
_DOTTED = r"\d+(?:\.\d+)+"  # a bare [5.2] is a section; a bare [1] is not (a source number)
_RULE_KIND = r"[a-z][a-z0-9]*(?:_[a-z0-9]+)+"  # snake_case: discretionary_cap, p1_range
# One citation item written as prose: "regola: kind", "regola kind", "§5.6", "sezione 5.6".
_ITEM = (
    rf"(?:(?:regola|rule):?\s*\[?{_RULE_KIND}\]?|§\s*{_SECTION_NO}"
    rf"|(?:sezione|section)\s+{_SECTION_NO}|\[{_RULE_KIND}\]|\[{_DOTTED}\])"
)
_PAREN_ITEMS = re.compile(rf"\(\s*{_ITEM}(?:\s*[,;–—-]?\s*{_ITEM})*\s*\)", re.I)


def _item_markers(text: str) -> str:
    """Every citation item in a piece of text, as markers."""
    out = []
    for m in re.finditer(rf"(?P<rule>{_RULE_KIND})|(?P<section>{_SECTION_NO})", text):
        out.append(f"[regola: {m['rule']}]" if m["rule"] else f"[§{m['section']}]")
    return " ".join(out)


def markers(answer: str) -> str:
    """Citations written as prose or half-markers, rewritten as markers (#263):
    "(regola: discretionary_cap, §5.6)", "[p1_range] [5.2]" and "la sezione 5.6" all become
    [regola: …] and [§…]. Empty "()" go, and a line with only markers joins the line above."""
    text = _PAREN_ITEMS.sub(lambda m: " " + _item_markers(m.group(0)), answer)
    text = re.sub(rf"\[(?P<kind>{_RULE_KIND})\]", r"[regola: \g<kind>]", text)
    text = re.sub(rf"\[(?P<no>{_DOTTED})\]", r"[§\g<no>]", text)
    prose_section = (
        rf"(?<!\[)(?:\b(?:la\s+)?(?:sezione|section)\s+|§\s*)(?P<no>{_SECTION_NO})\b(?!\])"
    )
    text = re.sub(prose_section, r"[§\g<no>]", text, flags=re.I)
    text = re.sub(rf"(?<!\[)\b(?:regola|rule):\s*(?P<kind>{_RULE_KIND})\b", r"[regola: \g<kind>]",
                  text, flags=re.I)  # fmt: skip
    text = re.sub(r"\s*\(\s*\)", "", text)
    text = re.sub(r"[^\S\n]+([.,;:!?])", r"\1", text)
    text = re.sub(r"[^\S\n]{2,}", " ", text)
    only_markers = re.compile(r"\n[^\S\n]*((?:\[[^\]\n]+\][^\S\n]*)+)(?=\n|$)")
    return only_markers.sub(lambda m: " " + m.group(1).strip(), text)


def citations(
    answer: str, sources: Sequence[str], plan_sections: set[str], normalise: bool = True
) -> tuple[str, list[str], list[str]]:
    """The answer with its citation markers resolved, and the rules and sections it cites.

    A citation counts only when a tool returned it (a rule kind or a plan section as a JSON
    string), so the model cannot cite what it never read. Rule markers leave the text (the UI
    lists the rules); a section stays inline as (§6.4); a citation not returned is dropped.
    """
    if normalise:  # the chat normalises first, before its [1] source numbers exist
        answer = markers(answer)
    returned = "\n".join(sources)
    rules: list[str] = []
    sections: list[str] = []

    def resolve(match: re.Match[str]) -> str:
        section, rule = match.group("section"), match.group("rule")
        if section is not None:
            if section in plan_sections and f'"{section}"' in returned:
                if section not in sections:
                    sections.append(section)
                return f" (§{section})"
            return ""
        if rule is not None and f'"{rule}"' in returned and rule not in rules:
            rules.append(rule)
        return ""

    text = _CITATION.sub(resolve, answer)
    text = _UNRESOLVED.sub("", text)  # cited some other way (a title, a section name): dropped
    text = re.sub(r"\s+([.,;:!?])", r"\1", text)
    text = re.sub(r"\(§([\d.]+)\)\s*\(§", r"(§\1, §", text)
    return text.strip(), rules, sections


_BOLD = re.compile(r"(\*\*|__)(.+?)\1")
_HEADING = re.compile(r"^#{1,6}\s+", re.M)


_RAW_RESULT = re.compile(r"<tool_result[^>]*>.*?(</tool_result>|$)", re.S)
_EMPTY_BULLET = re.compile(r"^[ \t]*[-*][ \t]*\n(?:[ \t]*\n)?", re.M)  # and the blank line after


def plain_text(answer: str) -> str:
    """The answer without the Markdown the model may still write (bold, headings) and without
    any tool result it copied in raw (data, never shown as such)."""
    text = _EMPTY_BULLET.sub("", _RAW_RESULT.sub("", answer))
    return _HEADING.sub("", _BOLD.sub(r"\2", text)).strip()
