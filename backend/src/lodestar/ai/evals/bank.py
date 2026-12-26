"""The bank-line eval set: imported movements and the category they must get (issue #137, §6.5).

Usage: make eval ARGS="--task bank [--live [--model NAME] [--no-examples]] [--compare]"

Each case is a movement as Intesa exports it (description, details, the bank's own category,
amount, direction, date) with the category and subcategory the fake persona would give it. Without
--live a scripted perfect predictor runs (CI); with --live the real suggestion graph, with few-shot
examples from the fake persona's ledger.
"""

import json
import time
from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import TYPE_CHECKING, Literal, Protocol

from pydantic import BaseModel, ConfigDict, ValidationError

from lodestar.ai.evals.runner import REPO_ROOT, _previous, _slug, _table

if TYPE_CHECKING:
    from langchain_core.language_models import BaseChatModel

    from lodestar.adapters.db.examples_index import ExampleIndex
    from lodestar.ai.graphs.parse_message import ParseContext
    from lodestar.domain.ledger import Catalog

DEFAULT_DATASET = REPO_ROOT / "evals" / "datasets" / "bank" / "cases.jsonl"
DEFAULT_RESULTS = REPO_ROOT / "evals" / "results" / "bank"


class Pick(BaseModel):
    model_config = ConfigDict(frozen=True)

    category: str  # "" when nothing was suggested
    subcategory: str | None = None


class BankCase(BaseModel):
    id: str
    note: str  # Intesa's "Operazione"
    details: str | None = None  # "Dettagli"
    hint: str | None = None  # "Categoria", the bank's own
    amount: Decimal
    direction: Literal["out", "in"]
    date: date
    expected: Pick


def load_bank_cases(path: Path) -> list[BankCase]:
    cases = []
    for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not raw.strip():
            continue
        data = json.loads(raw)
        try:
            cases.append(BankCase.model_validate(data))
        except ValidationError as exc:
            raise ValueError(
                f"{path.name} line {number} (case {data.get('id', '?')}): {exc}"
            ) from exc
    return cases


def score_bank(pairs: Sequence[tuple[Pick, Pick]]) -> dict[str, float]:
    """(expected, predicted) → category accuracy, subcategory accuracy (both right), and the
    share of cases that got any suggestion."""
    if not pairs:
        raise ValueError("no cases to score")
    n = len(pairs)
    category = sum(e.category == p.category for e, p in pairs)
    both = sum(e == p for e, p in pairs)
    suggested = sum(bool(p.category) for _, p in pairs)
    return {
        "category_accuracy": category / n,
        "subcategory_accuracy": both / n,
        "suggested_rate": suggested / n,
    }


class BankPredictor(Protocol):
    model: str
    prompt_version: str

    def predict(self, case: BankCase) -> Pick: ...


class ScriptedBankPredictor:
    """Preset answers by case id; a perfect predictor from the cases themselves."""

    def __init__(
        self, answers: Mapping[str, Pick], model: str = "fake", prompt_version: str = "v0"
    ):
        self._answers = answers
        self.model = model
        self.prompt_version = prompt_version

    @classmethod
    def from_cases(cls, cases: Sequence[BankCase]) -> "ScriptedBankPredictor":
        return cls({c.id: c.expected for c in cases})

    def predict(self, case: BankCase) -> Pick:
        return self._answers.get(case.id, Pick(category=""))


class LiveBankPredictor:
    """The real suggestion graph, with the persona's default account as the statement's."""

    def __init__(
        self,
        model: "BaseChatModel",
        model_name: str,
        ctx: "ParseContext",
        index: "ExampleIndex | None" = None,
        hints: bool = True,
    ) -> None:
        from lodestar.ai.graphs.suggest_category import PROMPT_VERSION

        self._model = model
        self._ctx = ctx
        self._index = index
        self._hints = hints  # off: the model is not shown the bank's own category
        self.model = model_name
        self.prompt_version = f"suggest-v{PROMPT_VERSION}"

    def predict(self, case: BankCase) -> Pick:
        from lodestar.ai.graphs.parse_message import EXAMPLES
        from lodestar.ai.graphs.suggest_category import BankMovement, suggest_category
        from lodestar.ai.retrieval import bank_search_text
        from lodestar.domain.ledger import LineInput

        account = self._ctx.default_account
        out = case.direction == "out"
        line = LineInput(
            date=case.date,
            amount=case.amount,
            from_account=account if out else None,
            to_account=None if out else account,
            category="",
            subcategory=None,
            note=case.note,
            tag=None,
            exclude_from_stats=False,
        )
        examples = []
        if self._index is not None:
            examples = self._index.nearest(bank_search_text(case.note, case.details))[:EXAMPLES]
        result = suggest_category(
            self._model,
            self._ctx,
            BankMovement(line, case.details, case.hint if self._hints else None),
            examples,
        )
        return Pick(category=result.category, subcategory=result.subcategory)


def with_subcategory_rule(cases: Sequence[BankCase], catalog: "Catalog") -> list[BankCase]:
    """Expected picks judged by the user's rule: no specific subcategory means "Altro"."""
    from lodestar.domain.ledger import default_subcategory

    return [
        c.model_copy(
            update={
                "expected": Pick(
                    category=c.expected.category,
                    subcategory=default_subcategory(
                        c.expected.category, c.expected.subcategory, catalog
                    ),
                )
            }
        )
        for c in cases
    ]


def run_bank(
    cases: Sequence[BankCase],
    predictor: BankPredictor,
    results_dir: Path,
    today: date,
    compare: bool = False,
) -> tuple[Path, str]:
    started = time.perf_counter()
    pairs = [(c.expected, predictor.predict(c)) for c in cases]
    metrics = score_bank(pairs)
    metrics["seconds_per_case"] = (time.perf_counter() - started) / len(cases)
    results_dir.mkdir(parents=True, exist_ok=True)
    name = f"{today.isoformat()}_{_slug(predictor.model)}_{_slug(predictor.prompt_version)}.json"
    path = results_dir / name
    before = _previous(results_dir, exclude=path) if compare else None
    payload = {
        "date": today.isoformat(),
        "model": predictor.model,
        "prompt_version": predictor.prompt_version,
        "cases": len(cases),
        "metrics": metrics,
    }
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return path, _table(metrics, before)


def live_predictor(
    config_dir: Path, model: str | None, examples: bool, work_dir: Path, hints: bool = True
) -> LiveBankPredictor:
    from lodestar.adapters.db.engine import make_engine
    from lodestar.adapters.db.transactions_repo import TransactionRepository
    from lodestar.adapters.embeddings import OpenAICompatEmbedder
    from lodestar.adapters.llm import model_for
    from lodestar.ai.evals.graph_predictor import fake_ledger_index
    from lodestar.ai.graphs.parse_message import ParseContext
    from lodestar.config.loader import load_config
    from lodestar.config.settings import Settings

    config = load_config(config_dir)
    settings = Settings.from_config(config)
    parse = settings.endpoint(config.settings.models.parse, model)
    name = parse.name
    ctx = ParseContext.from_config(config)
    index = None
    if examples:
        embed = settings.endpoint(config.settings.models.embed)
        index = fake_ledger_index(
            config_dir, work_dir, OpenAICompatEmbedder(embed.base_url, embed.name), embed.name
        )
        engine = make_engine(index.db)
        ctx = ctx.with_subcategories(TransactionRepository(engine).used_subcategories())
        engine.dispose()
    return LiveBankPredictor(model_for(parse), name, ctx, index, hints)
