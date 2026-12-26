"""The plan interview's questions (#196, ADR 0033): what each asks, how its answer is read,
when it applies, and the suggestion code computes for it.

The interview is a fixed workflow over these questions (ADR 0021): the first one that applies
and has no answer yet is asked. The model only says whether the user accepted the suggestion,
answered, skipped or was unclear, and copies the user's words for each slot; `read_answer`
turns the words into values and refuses any value the user did not write. Answers are kept as
JSON values (amounts and rates as strings, dates in ISO form) so the checkpointer stores them.
"""

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Decimal
from difflib import SequenceMatcher
from typing import Any, Literal

from pydantic import BaseModel

from lodestar.config.proposal import PlanProposal
from lodestar.domain.answers import (
    COUNTRIES,
    grounded,
    isin_country,
    parse_amount,
    parse_date,
    parse_int,
    parse_month_date,
    parse_percent,
)
from lodestar.domain.passive import timing_words

Answers = dict[str, dict[str, Any]]  # question id → slot → JSON value; {} when skipped
SlotKind = Literal["text", "amount", "int", "percent", "future_date", "date", "option",
                   "account", "category", "isin"]  # fmt: skip
Section = Literal["profile", "goals", "flows", "emergency", "house", "long_term", "spending",
                  "planned", "disclaimer"]  # fmt: skip
Outcome = Literal["accept", "answer", "skip", "unclear"]

REVIEW_ABOVE = Decimal(10000)  # the template's P4 size for reviewing an emerging-markets ETF

# Words that name each option: the longest match wins ("all world" is VWCE, "world" SWDA).
OPTION_WORDS: dict[str, tuple[str, ...]] = {
    "money_market_etf": ("xeon", "etf monetario", "monetario", "money market"),
    "deposit_account": ("conto deposito", "deposito", "libretto"),
    "short_bonds": ("titoli di stato brevi", "titoli di stato", "titoli brevi", "btp", "bot",
                    "bund", "obbligazioni"),
    "IT": ("italia", "italiani", "italiano", "btp", "bot", "it"),
    "DE": ("germania", "tedeschi", "tedesco", "bund", "de"),
    "FR": ("francia", "francesi", "francese", "oat", "fr"),
    "ES": ("spagna", "spagnoli", "spagnolo", "bonos", "es"),
    "VWCE": ("vwce", "ftse all-world", "all-world", "all world"),
    "SWDA": ("swda", "msci world", "world"),
    "bank": ("banca", "conto corrente", "bancario", "bank"),
    "broker": ("broker",),
    "postal": ("posta", "postale", "bancoposta", "poste"),
}  # fmt: skip


@dataclass(frozen=True)
class Slot:
    name: str
    kind: SlotKind
    required: bool = True
    many: bool = False  # several values, such as categories or countries
    low: int | None = None
    high: int | None = None
    options: tuple[str, ...] = ()
    positive: bool = False  # an amount above zero


def _always(answers: Answers) -> bool:
    return True


@dataclass(frozen=True)
class Question:
    id: str
    section: Section
    slots: tuple[Slot, ...]
    meaning: str  # in English, for the model: what is asked
    optional: bool = False
    items: bool = False  # several groups of the slots, such as planned expenses
    applies: Callable[[Answers], bool] = _always


def _holds(holding: str) -> Callable[[Answers], bool]:
    return lambda answers: holding in answers.get("p2_holdings", {}).get("holding", [])


def _bond(n: int) -> Question:
    return Question(
        f"bond_{n}", "house",
        (Slot("name", "text"), Slot("isin", "isin"), Slot("maturity", "date"),
         Slot("lot", "amount", required=False, positive=True)),
        f"The {'first' if n == 1 else 'second'} government bond of the pair P3 alternates "
        "between: its name, ISIN, maturity date and, if the broker sells it in lots only, the "
        "minimum lot.",
    )  # fmt: skip


def _account_question(qid: str, section: Section, meaning: str, **kw: Any) -> Question:
    kinds = ("bank", "broker", "postal")
    slots = (Slot("account", "account"), Slot("type", "option", required=False, options=kinds))
    return Question(qid, section, slots, meaning, **kw)


QUESTIONS: tuple[Question, ...] = (
    Question("name", "profile", (Slot("name", "text"),), "The user's name, for the plan."),
    Question("net_income", "profile", (Slot("amount", "amount", positive=True),),
             "The user's net monthly salary in euros."),
    Question("payments_per_year", "profile", (Slot("count", "int", low=12, high=14),),
             "How many salary payments a year: 12, 13 or 14."),
    Question("salary_day", "profile", (Slot("day", "int", low=1, high=31),),
             "The day of the month the salary arrives.", optional=True),
    Question("about", "profile",
             (Slot("age", "int", required=False, low=16, high=100),
              Slot("city", "text", required=False), Slot("job", "text", required=False),
              Slot("notes", "text", required=False)),
             "A few words about the user: age, city, job, and anything else the plan should "
             "say (rent, debts, family).", optional=True),
    Question("goals", "goals", (Slot("goal", "text", many=True),),
             "The user's goals for the plan, each in their words.", optional=True),
    Question("essential_spending", "flows", (Slot("amount", "amount", positive=True),),
             "What a month of living costs the user, in euros."),
    _account_question("liquidity_account", "flows",
             "The current account that receives the salary and pays every expense (P1). It "
             "may be one of the listed accounts or a new one; for a new one, its type if said."),
    _account_question("broker_account", "flows",
             "The broker account that receives the monthly transfer for the house bonds and "
             "the long-term ETF. It may be one of the listed accounts or a new one."),
    Question("transfer_day", "flows", (Slot("day", "int", low=1, high=28),),
             "The day of the month, 1 to 28, by which the monthly transfer to the broker is "
             "made."),
    Question("emergency_months", "emergency", (Slot("months", "int", low=1, high=24),),
             "How many months of spending the emergency fund (P2) holds."),
    Question("p2_holdings", "emergency",
             (Slot("holding", "option", many=True,
                   options=("money_market_etf", "deposit_account", "short_bonds")),),
             "Where the emergency fund is kept: the money-market ETF XEON, a deposit account "
             "(conto deposito), government bonds maturing within a year; one or more."),
    _account_question("deposit_account", "emergency",
             "The deposit account (conto deposito) that holds part of the emergency fund. It "
             "may be one of the listed accounts or a new one.", applies=_holds("deposit_account")),
    Question("short_bond_countries", "emergency",
             (Slot("country", "option", many=True, options=COUNTRIES),),
             "Which countries' government bonds, maturing within a year, the emergency fund "
             "may hold: Italy, Germany, France, Spain.", applies=_holds("short_bonds")),
    Question("house_date", "house", (Slot("date", "future_date"),),
             "When the user expects to buy the house: a month and year, or a date."),
    Question("house_target", "house", (Slot("amount", "amount", positive=True),),
             "How much the house fund (P3) must reach by then, in euros: the down payment and "
             "costs."),
    Question("p3_today", "house", (Slot("amount", "amount"),),
             "What the house fund (P3) holds today, in euros, bonds and cash together."),
    Question("p3_cash", "house", (Slot("amount", "amount"),),
             "How much of P3 is cash on the broker today, in euros."),
    Question("p3_contribution", "house", (Slot("amount", "amount"),),
             "How much goes to the house fund (P3) every month, in euros."),
    _bond(1),
    _bond(2),
    Question("p4_contribution", "long_term", (Slot("amount", "amount"),),
             "How much goes to the long-term fund (P4) every month, in euros, through the ETF "
             "savings plan."),
    Question("p4_instrument", "long_term",
             (Slot("instrument", "option", options=("VWCE", "SWDA")),),
             "The global ETF for the long term: VWCE (FTSE All-World) or SWDA (MSCI World)."),
    Question("savings_plan_day", "long_term", (Slot("day", "int", low=1, high=28),),
             "The day of the month, 1 to 28, the ETF savings plan buys."),
    Question("p4_review_above", "long_term", (Slot("amount", "amount", positive=True),),
             "Above which value of P4, in euros, the plan reviews adding an emerging-markets "
             "ETF."),
    Question("discretionary", "spending", (Slot("category", "category", many=True),),
             "Which spending categories are discretionary (can be cut), from the listed "
             "categories."),
    Question("discretionary_cap", "spending", (Slot("amount", "amount", positive=True),),
             "The monthly limit, in euros, for the discretionary categories together."),
    Question("savings_rate", "spending", (Slot("rate", "percent"),),
             "The share of income the user saves every month, as a percentage."),
    Question("planned", "planned",
             (Slot("name", "text"), Slot("amount", "amount", positive=True),
              Slot("when", "text", required=False)),
             "Large expenses the user already expects (a car, a wedding, a laptop): for each, "
             "what, how much, and when if said.", optional=True, items=True),
    Question("disclaimer", "disclaimer", (Slot("text", "text"),),
             "The sentence that ends every answer about the plan, saying it is not personalised "
             "financial advice."),
)  # fmt: skip
BY_ID = {q.id: q for q in QUESTIONS}


@dataclass(frozen=True)
class KnownBond:
    name: str
    isin: str
    maturity: date


@dataclass(frozen=True)
class Figures:
    """What the config and the ledger say, for the suggestions; all computed in code."""

    today: date
    accounts: tuple[tuple[str, str, str, bool], ...]  # name, type, bucket, is_default
    categories: tuple[str, ...]
    discretionary: tuple[str, ...]  # flagged in categories.yaml now
    disclaimer: str
    income: Decimal | None = None  # ledger: a month's income, on average
    spending: Decimal | None = None  # ledger: a month's spending, on average
    category_spending: Mapping[str, Decimal] = field(default_factory=dict)  # a month, by name
    p3_value: Decimal | None = None
    p3_cash: Decimal | None = None
    bonds: tuple[KnownBond, ...] = ()  # government bonds registered under Portafoglio


@dataclass(frozen=True)
class Suggestion:
    values: dict[str, Any]
    why: str  # i18n variant: template, ledger, derived, config, portfolio
    params: dict[str, Any] = field(default_factory=dict)  # name → JSON value, by kind


@dataclass(frozen=True)
class Problem:
    reason: str  # i18n key under piano.interview.retry
    params: dict[str, Any] = field(default_factory=dict)


def _round(amount: Decimal, step: int, rounding: str) -> Decimal:
    return (amount / step).quantize(Decimal(1), rounding=rounding) * step


def _money(amount: Decimal) -> str:
    return str(amount.quantize(Decimal("0.01")))


def _months_until(today: date, day: date) -> int:
    return (day.year - today.year) * 12 + day.month - today.month


def _amount(answers: Answers, qid: str) -> Decimal | None:
    value = answers.get(qid, {}).get("amount")
    return None if value is None else Decimal(value)


def _bonds_for(figures: Figures, answers: Answers, n: int) -> KnownBond | None:
    house = answers.get("house_date", {}).get("date")
    fits = [b for b in figures.bonds if isin_country(b.isin)
            and (house is None or b.maturity <= date.fromisoformat(house))]  # fmt: skip
    fits.sort(key=lambda b: b.maturity, reverse=True)  # closest to the house first
    if n == 2:
        first = answers.get("bond_1", {}).get("isin")
        country = isin_country(first) if first else None
        fits = [b for b in fits if isin_country(b.isin) != country and b.isin != first]
    return fits[0] if fits else None


def suggest(q: Question, answers: Answers, figures: Figures) -> Suggestion | None:
    """The answer code proposes for `q`, and why; None when there is nothing to go on."""
    f, a = figures, answers
    match q.id:
        case "net_income" if f.income:
            amount = _round(f.income, 10, ROUND_HALF_UP)
            return Suggestion({"amount": _money(amount)}, "ledger", {"amount": _money(f.income)})
        case "payments_per_year":
            return Suggestion({"count": 13}, "template")
        case "essential_spending" if f.spending:
            amount = _round(f.spending, 10, ROUND_HALF_UP)
            return Suggestion({"amount": _money(amount)}, "ledger",
                              {"amount": _money(f.spending)})  # fmt: skip
        case "liquidity_account":
            default = next((n for n, _, _, d in f.accounts if d), None)
            return Suggestion({"account": default, "new": False}, "config") if default else None
        case "broker_account":
            broker = next((n for n, t, _, _ in f.accounts if t == "broker"), None)
            return Suggestion({"account": broker, "new": False}, "config") if broker else None
        case "deposit_account":
            deposit = next((n for n, t, b, _ in f.accounts if b == "P2" and t != "broker"), None)
            return Suggestion({"account": deposit, "new": False}, "config") if deposit else None
        case "transfer_day":
            salary = a.get("salary_day", {}).get("day")
            if salary is None:
                return Suggestion({"day": 3}, "template")
            day = salary + 6 if salary + 6 <= 28 else max(1, salary + 6 - 30)
            return Suggestion({"day": day}, "derived", {"day": salary})
        case "emergency_months":
            return Suggestion({"months": 6}, "template")
        case "p2_holdings":
            return Suggestion({"holding": ["money_market_etf"]}, "template")
        case "short_bond_countries":
            return Suggestion({"country": ["IT"]}, "template")
        case "p3_today" if f.p3_value is not None:
            return Suggestion({"amount": _money(f.p3_value)}, "ledger")
        case "p3_cash" if f.p3_cash is not None:
            return Suggestion({"amount": _money(f.p3_cash)}, "ledger")
        case "p3_contribution":
            target, now = _amount(a, "house_target"), _amount(a, "p3_today")
            house = a.get("house_date", {}).get("date")
            if target is None or now is None or house is None:
                return None
            months = max(_months_until(f.today, date.fromisoformat(house)), 1)
            need = max(target - now, Decimal(0)) / months
            amount = _round(need, 10, ROUND_CEILING)
            return Suggestion({"amount": _money(amount)}, "derived",
                              {"target": _money(target), "today": _money(now),
                               "months": months})  # fmt: skip
        case "bond_1" | "bond_2":
            bond = _bonds_for(f, a, 1 if q.id == "bond_1" else 2)
            if bond is None:
                return None
            return Suggestion({"name": bond.name, "isin": bond.isin,
                               "maturity": bond.maturity.isoformat()}, "portfolio")  # fmt: skip
        case "p4_contribution":
            income, spending = _amount(a, "net_income"), _amount(a, "essential_spending")
            house = _amount(a, "p3_contribution")
            if income is None or spending is None or house is None:
                return None
            left = _round(income - spending - house, 50, ROUND_FLOOR)
            if left <= 0:
                return None
            return Suggestion({"amount": _money(left)}, "derived",
                              {"income": _money(income), "spending": _money(spending),
                               "house": _money(house)})  # fmt: skip
        case "p4_instrument":
            return Suggestion({"instrument": "VWCE"}, "template")
        case "savings_plan_day":
            transfer = a.get("transfer_day", {}).get("day")
            if transfer is None:
                return None
            return Suggestion({"day": min(28, transfer + 3)}, "derived", {"day": transfer})
        case "p4_review_above":
            return Suggestion({"amount": _money(REVIEW_ABOVE)}, "template")
        case "discretionary" if f.discretionary:
            return Suggestion({"category": list(f.discretionary)}, "config")
        case "discretionary_cap":
            chosen = a.get("discretionary", {}).get("category", [])
            spent = [f.category_spending[c] for c in chosen if c in f.category_spending]
            if not spent:
                return None
            total = sum(spent, Decimal(0))
            return Suggestion({"amount": _money(_round(total, 50, ROUND_CEILING))}, "ledger",
                              {"amount": _money(total)})  # fmt: skip
        case "savings_rate":
            income = _amount(a, "net_income")
            saved = [_amount(a, "p3_contribution"), _amount(a, "p4_contribution")]
            if not income or None in saved:
                return None
            rate = sum(s for s in saved if s is not None) / income
            floored = Decimal(math.floor(rate * 20)) / 20  # down to 5%
            if floored <= 0:
                return None
            return Suggestion({"rate": str(floored.normalize())}, "derived")
        case "disclaimer" if f.disclaimer:
            return Suggestion({"text": f.disclaimer}, "config")
    return None


def next_question(answers: Answers) -> Question | None:
    return next((q for q in QUESTIONS if q.applies(answers) and q.id not in answers), None)


def progress(answers: Answers) -> tuple[int, int]:
    """How many of the questions that apply are answered, and how many apply."""
    asked = [q for q in QUESTIONS if q.applies(answers)]
    return sum(q.id in answers for q in asked), len(asked)


# --- Reading an answer -------------------------------------------------------------------


class SlotText(BaseModel):
    slot: str
    text: str
    item: int = 0  # which group, for questions with several (planned expenses)


class Interpretation(BaseModel):
    outcome: Outcome
    values: list[SlotText] = []


def _plain(text: str) -> str:
    return " ".join("".join(c for c in text.casefold() if c.isalnum() or c in " -'").split())


def match_option(text: str, options: Sequence[str]) -> str | None:
    """The option the words name; None when none or two equally."""
    words = f" {_plain(text)} "
    best: dict[str, int] = {}
    for option in options:
        for phrase in (option.casefold(), *OPTION_WORDS.get(option, ())):
            if f" {phrase} " in words:
                best[option] = max(best.get(option, 0), len(phrase))
    if not best:
        return None
    top = max(best.values())
    winners = [o for o, n in best.items() if n == top]
    return winners[0] if len(winners) == 1 else None


def match_name(text: str, names: Sequence[str]) -> str | None:
    """A configured name (account, category) the words give, emoji and case aside."""
    wanted = _plain(text)
    found = [n for n in names if _plain(n) == wanted]
    return found[0] if len(found) == 1 else None


_NAMES = ("text", "option", "category", "account", "isin")

# Short names cleaned of the phrase around them (#265): (question, slot) → what to strip.
# Every other text slot keeps the user's words as written (#237).
_LEAD_INS = ("il mio nome è", "il mio nome e", "mi chiamo", "io sono", "sono")
_ARTICLES = ("un'", "un’", "l'", "l’", "una", "uno", "un", "il", "lo", "la", "i", "gli", "le")
_PREPOSITIONS = ("a fine", "entro", "verso", "nel", "per", "ad", "a")
_CLEANED: dict[tuple[str, str], tuple[tuple[str, ...], ...]] = {
    ("name", "name"): (_LEAD_INS,),
    ("planned", "name"): (_ARTICLES,),
    ("planned", "when"): (_PREPOSITIONS,),
}


def _strip_first(text: str, words: tuple[str, ...]) -> str:
    low = text.casefold()
    for w in words:  # longest phrases first in each tuple
        if low.startswith(w) and (w.endswith(("'", "’")) or low[len(w) : len(w) + 1] == " "):
            rest = text[len(w) :].strip()
            if rest:
                return rest
    return text


def clean_value(qid: str, slot: Slot, text: str) -> str:
    """A short name without the phrase around it: "Mi chiamo Giulia Prova" → "Giulia Prova",
    "un'auto" → "auto", "a novembre 2027" → "novembre 2027". Only a leading phrase is removed,
    never a word inside, and never everything; other slots come back unchanged."""
    for words in _CLEANED.get((qid, slot.name), ()):
        text = _strip_first(text, words)
    return text


def _option_written(slot: Slot, text: str, answer: str) -> bool:
    """The words that decide the option are the user's own: the model's "quale BOT" for
    "qualche BOT" still names short bonds through "bot", which the user wrote (#265)."""
    option = match_option(text, slot.options)
    if option is None:
        return False
    said, copied = f" {_plain(answer)} ", f" {_plain(text)} "
    phrases = (option.casefold(), *OPTION_WORDS.get(option, ()))
    return any(f" {p} " in copied and f" {p} " in said for p in phrases)


def _written(slot: Slot, text: str, answer: str) -> bool:
    """The words are in the answer; for names, emoji and punctuation aside ("ristoranti" for
    "🍝 Ristoranti"). Numbers are compared as written, so "18,00" never passes for 1.800."""
    if grounded(text, answer):
        return True
    return slot.kind in _NAMES and bool(_plain(text)) and _plain(text) in _plain(answer)


# A long free text the model copied almost exactly (#237): enough words, most of them in order.
_NEAR_MIN_WORDS = 8
_NEAR_SHARE = 0.85


def _near_copy(text: str, answer: str) -> str | None:
    """The user's own words that `text` copies with small changes ("ho" read as "ha", a word
    dropped), or None. Only for long texts: a short one changed is a different value."""
    wanted = [w for w in (_plain(t) for t in text.split()) if w]
    if len(wanted) < _NEAR_MIN_WORDS:
        return None
    tokens = answer.split()
    plain = [_plain(t) for t in tokens]
    matcher = SequenceMatcher(None, plain, wanted, autojunk=False)
    blocks = [b for b in matcher.get_matching_blocks() if b.size]
    if not blocks or sum(b.size for b in blocks) < _NEAR_SHARE * len(wanted):
        return None
    return " ".join(tokens[blocks[0].a : blocks[-1].a + blocks[-1].size])


def _read_slot(slot: Slot, text: str, answer: str, f: Figures, qid: str = "") -> Any:
    """The value of `text` for `slot`, or a Problem."""
    if not _written(slot, text, answer) and not (
        slot.kind == "option" and _option_written(slot, text, answer)
    ):
        # free text keeps the user's words, never the model's copy of them
        near = _near_copy(text, answer) if slot.kind == "text" else None
        if near is None:
            return Problem("not_written", {"words": text})
        text = near
    match slot.kind:
        case "text":
            return clean_value(qid, slot, " ".join(text.split()))
        case "amount":
            amount = parse_amount(text)
            if amount is None:
                return Problem("no_amount", {"words": text})
            if slot.positive and amount <= 0:
                return Problem("not_positive")
            return _money(amount)
        case "int":
            n = parse_int(text)
            if n is None:
                return Problem("no_number", {"words": text})
            if (slot.low is not None and n < slot.low) or (slot.high is not None and n > slot.high):
                return Problem("out_of_range", {"low": slot.low, "high": slot.high})
            return n
        case "percent":
            rate = parse_percent(text)
            return Problem("no_rate", {"words": text}) if rate is None else str(rate)
        case "future_date":
            day = parse_month_date(text, f.today)
            return Problem("no_future_date", {"words": text}) if day is None else day.isoformat()
        case "date":
            day = parse_date(text)
            return Problem("no_date", {"words": text}) if day is None else day.isoformat()
        case "option":
            option = match_option(text, slot.options)
            return Problem("not_an_option", {"words": text}) if option is None else option
        case "category":
            name = match_name(text, f.categories)
            return Problem("unknown_category", {"words": text}) if name is None else name
        case "isin":
            code = text.strip().upper()
            if isin_country(code) is None:
                return Problem("isin_not_allowed", {"words": text})
            return code
        case "account":
            return text  # resolved by the question, with its type
    raise AssertionError(slot.kind)


def _group(q: Question, texts: Sequence[SlotText], answer: str, f: Figures,
           suggestion: Mapping[str, Any]) -> dict[str, Any] | Problem:  # fmt: skip
    out: dict[str, Any] = {}
    for slot in q.slots:
        mine = [t.text for t in texts if t.slot == slot.name and t.text.strip()]
        if not mine:
            if slot.name in suggestion:
                out[slot.name] = suggestion[slot.name]
            elif slot.required:
                return Problem("missing", {"slot": slot.name})
            continue
        if not slot.many and len({_plain(m) for m in mine}) > 1:
            return Problem("two_values", {"slot": slot.name})
        values = []
        for text in mine if slot.many else mine[:1]:
            value = _read_slot(slot, text, answer, f, q.id)
            if isinstance(value, Problem):
                return value
            if value not in values:
                values.append(value)
        out[slot.name] = values if slot.many else values[0]
    return out


_DEFAULT_TYPE = {"liquidity_account": "bank", "broker_account": "broker",
                 "deposit_account": "bank"}  # fmt: skip


def _resolve_account(q: Question, value: dict[str, Any], f: Figures) -> dict[str, Any] | Problem:
    known = match_name(value["account"], [a[0] for a in f.accounts])
    if known is not None:
        return {"account": known, "new": False}
    if value.get("new") is False:  # a suggestion: always a configured account
        return {"account": value["account"], "new": False}
    kind = value.get("type") or _DEFAULT_TYPE[q.id]
    if q.id == "broker_account":
        kind = "broker"
    return {"account": " ".join(value["account"].split()), "new": True, "type": kind}


def _cross(q: Question, value: dict[str, Any], answers: Answers) -> Problem | None:
    """Checks that need earlier answers: the bond pair against the house date and each other."""
    if q.id in ("bond_1", "bond_2"):
        house = answers.get("house_date", {}).get("date")
        if house is not None and value["maturity"] > house:
            return Problem("after_house_date", {"date": house})
        if q.id == "bond_2":
            first = answers.get("bond_1", {}).get("isin", "")
            if isin_country(first) == isin_country(value["isin"]):
                return Problem("same_country")
    return None


def read_answer(
    q: Question,
    interpretation: Interpretation | None,
    answer: str,
    suggestion: Suggestion | None,
    answers: Answers,
    figures: Figures,
) -> dict[str, Any] | Problem:
    """The answer's values for `q`, or why it must be asked again."""
    if interpretation is None:
        return Problem("model_unreadable")
    suggested = suggestion.values if suggestion else {}
    if interpretation.outcome != "skip" and timing_words(answer):
        return Problem("market_timing")  # the plan follows its calendar (invariant 3)
    match interpretation.outcome:
        case "unclear":
            return Problem("unclear")
        case "skip":
            return {} if q.optional else Problem("required")
        case "accept":
            if not suggestion:
                return Problem("no_suggestion")
            value: dict[str, Any] | Problem = dict(suggestion.values)
        case "answer":
            if q.items:
                groups: dict[int, list[SlotText]] = {}
                for t in interpretation.values:
                    groups.setdefault(t.item, []).append(t)
                items = []
                for _, texts in sorted(groups.items()):
                    item = _group(q, texts, answer, figures, {})
                    if isinstance(item, Problem):
                        return item
                    items.append(item)
                if not items:
                    return {} if q.optional else Problem("missing", {"slot": q.slots[0].name})
                return {"items": items}
            value = _group(q, interpretation.values, answer, figures, suggested)
    if isinstance(value, Problem):
        return value
    if q.slots[0].kind == "account":
        value = _resolve_account(q, value, figures)
        if isinstance(value, Problem):
            return value
    return _cross(q, value, answers) or value


# --- The answers as a plan proposal ------------------------------------------------------


def _new_accounts(answers: Answers) -> list[dict[str, Any]]:
    buckets = {"liquidity_account": "P1", "broker_account": "P3", "deposit_account": "P2"}
    out: list[dict[str, Any]] = []
    for qid, bucket in buckets.items():
        value = answers.get(qid, {})
        if value.get("new") and value["account"] not in {a["name"] for a in out}:
            out.append({"name": value["account"], "type": value["type"], "bucket": bucket,
                        "is_default": qid == "liquidity_account"})  # fmt: skip
    return out


def build_proposal(answers: Answers, figures: Figures) -> PlanProposal:
    """The answers of the questions that apply, as a plan proposal; defaults fill the rest."""
    a = {q.id: answers[q.id] for q in QUESTIONS if q.applies(answers) and q.id in answers}
    about = a.get("about", {})

    def bond(qid: str) -> dict[str, Any]:
        b = a[qid]
        return {"country": isin_country(b["isin"]), "name": b["name"], "isin": b["isin"],
                "maturity": b["maturity"], "lot": b.get("lot")}  # fmt: skip

    holdings = a["p2_holdings"]["holding"]
    planned = [{"name": i["name"], "amount": i["amount"], "expected": i.get("when"),
                "expected_date": (d.isoformat() if (d := parse_month_date(i.get("when") or "",
                                  figures.today)) else None)}
               for i in a.get("planned", {}).get("items", [])]  # fmt: skip
    data = {
        "profile": {"name": a["name"]["name"], "age": about.get("age"), "city": about.get("city"),
                    "job": about.get("job"), "notes": about.get("notes"),
                    "net_income": a["net_income"]["amount"],
                    "payments_per_year": a["payments_per_year"]["count"],
                    "salary_day": a.get("salary_day", {}).get("day")},
        "goals": a.get("goals", {}).get("goal", []),
        "flows": {"essential_spending": a["essential_spending"]["amount"],
                  "liquidity_account": a["liquidity_account"]["account"],
                  "broker_account": a["broker_account"]["account"],
                  "transfer_day": a["transfer_day"]["day"]},
        "emergency": {"months_of_spending": a["emergency_months"]["months"],
                      "holdings": holdings,
                      "deposit_account": a.get("deposit_account", {}).get("account"),
                      "short_bond_countries": a.get("short_bond_countries", {}).get("country", [])},
        "house": {"house_date": a["house_date"]["date"], "target": a["house_target"]["amount"],
                  "monthly_contribution": a["p3_contribution"]["amount"],
                  "current_value": a["p3_today"]["amount"], "cash": a["p3_cash"]["amount"],
                  "cash_date": figures.today.isoformat(),
                  "pair": [bond("bond_1"), bond("bond_2")]},
        "long_term": {"monthly_contribution": a["p4_contribution"]["amount"],
                      "instrument": a["p4_instrument"]["instrument"],
                      "savings_plan_day": a["savings_plan_day"]["day"],
                      "review_above": a["p4_review_above"]["amount"]},
        "spending": {"discretionary": a["discretionary"]["category"],
                     "cap": a["discretionary_cap"]["amount"],
                     "savings_rate": a["savings_rate"]["rate"]},
        "planned": planned,
        "disclaimer": a["disclaimer"]["text"],
        "new_accounts": _new_accounts(a),
    }  # fmt: skip
    return PlanProposal.model_validate(data)
