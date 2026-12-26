"""Run the parsing eval set and save the metrics per model and prompt version.

Usage: uv run python -m lodestar.ai.evals.runner [--task parse|bank|plan|knowledge] [--dataset PATH]
       [--results DIR] [--compare]
       [--live [--private] [--config DIR] [--model NAME] [--no-examples] [--no-hint]]

--task parse (default) runs the Telegram parsing set; --task bank the imported bank lines (#137);
--task plan the plan agent on questions about the fake persona (#171); --task knowledge the
retrieval of course pages by search_knowledge (#186).

Without --live the scripted fake answers (CI); with --live the real graph calls the LLM.
"""

import argparse
import json
import tempfile
import time
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

from lodestar.ai.evals.metrics import score
from lodestar.ai.evals.misses import misses_report
from lodestar.ai.evals.predictor import Predictor, ScriptedPredictor
from lodestar.ai.evals.schema import Case, load_cases

if TYPE_CHECKING:
    from lodestar.adapters.db.examples_index import ExampleIndex
    from lodestar.adapters.embeddings import Embedder
    from lodestar.domain.ledger import Catalog

REPO_ROOT = Path(__file__).resolve().parents[5]
DEFAULT_DATASET = REPO_ROOT / "evals" / "datasets" / "parsing" / "cases.jsonl"
DEFAULT_RESULTS = REPO_ROOT / "evals" / "results"
DEFAULT_CONFIG = REPO_ROOT / "config.example"  # the eval cases use the fake persona
PRIVATE_DATASET = REPO_ROOT / "evals" / "data" / "private" / "cases.jsonl"
PRIVATE_RESULTS = REPO_ROOT / "evals" / "results" / "private"
PRIVATE_CONFIG = REPO_ROOT / "config"
PRIVATE_DB = REPO_ROOT / "data" / "lodestar.db"


def paths(private: bool) -> tuple[Path, Path, Path]:
    """(dataset, results dir, config dir): fake persona in git, or the user's git-ignored data."""
    if private:
        return PRIVATE_DATASET, PRIVATE_RESULTS, PRIVATE_CONFIG
    return DEFAULT_DATASET, DEFAULT_RESULTS, DEFAULT_CONFIG


def _slug(text: str) -> str:
    return "".join(ch if ch.isalnum() or ch in ".-" else "-" for ch in text)


def _previous(results_dir: Path, exclude: Path) -> dict[str, float] | None:
    files = sorted(p for p in results_dir.glob("*.json") if p != exclude)
    if not files:
        return None
    metrics: dict[str, float] = json.loads(files[-1].read_text("utf-8"))["metrics"]
    return metrics


def _table(after: dict[str, float], before: dict[str, float] | None) -> str:
    if before is None:
        rows = ["| Metric | Value |", "| --- | --- |"]
        rows += [f"| {k} | {v:.3f} |" for k, v in after.items()]
    else:
        rows = ["| Metric | Before | After |", "| --- | --- | --- |"]
        rows += [
            f"| {k} | {before[k]:.3f} | {v:.3f} |" if k in before else f"| {k} | – | {v:.3f} |"
            for k, v in after.items()
        ]
    return "\n".join(rows)


def run(
    cases: Sequence[Case],
    predictor: Predictor,
    results_dir: Path,
    today: date,
    compare: bool = False,
    misses: Path | None = None,
) -> tuple[Path, str]:
    started = time.perf_counter()
    predictions = [predictor.predict(c) for c in cases]
    pairs = [(c.expected, p) for c, p in zip(cases, predictions, strict=True)]
    elapsed = time.perf_counter() - started
    metrics = score(pairs)
    metrics["seconds_per_case"] = elapsed / len(cases) if cases else 0.0  # addition to §6.5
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
    if misses is not None:
        misses.parent.mkdir(parents=True, exist_ok=True)
        report = misses_report(cases, predictions, getattr(predictor, "examples", {}))
        misses.write_text(report, encoding="utf-8")
    return path, _table(metrics, before)


def with_subcategory_rule(cases: Sequence[Case], catalog: "Catalog") -> list[Case]:
    """Expected lines judged by the user's rule: no specific subcategory means "Altro"."""
    from lodestar.domain.ledger import default_subcategory

    return [
        case.model_copy(
            update={
                "expected": [
                    line.model_copy(
                        update={
                            "subcategory": default_subcategory(
                                line.category, line.subcategory, catalog
                            )
                        }
                    )
                    for line in case.expected
                ]
            }
        )
        for case in cases
    ]


def misses_path(private: bool) -> Path | None:
    """Only private runs get a misses report, in their git-ignored results folder."""
    return PRIVATE_RESULTS / "misses.md" if private else None


def private_index(embedder: "Embedder", model: str) -> "ExampleIndex":
    """The example index over the real ledger, schema upgraded first (as the app does at start)."""
    from lodestar.adapters.db.engine import migrate
    from lodestar.adapters.db.examples_index import ExampleIndex

    migrate(PRIVATE_DB)
    index = ExampleIndex(PRIVATE_DB, embedder, model)
    index.sync()
    return index


def _live(
    config_dir: Path,
    model: str | None,
    examples: bool,
    work_dir: Path,
    private: bool,
    base_url: str | None = None,
    effort: str | None = None,
) -> Predictor:
    from lodestar.adapters.embeddings import OpenAICompatEmbedder
    from lodestar.adapters.llm import model_for
    from lodestar.ai.evals.graph_predictor import GraphPredictor, fake_ledger_index
    from lodestar.ai.graphs.parse_message import ParseContext
    from lodestar.config.loader import load_config
    from lodestar.config.settings import Endpoint, Settings

    config = load_config(config_dir)
    settings = Settings.from_config(config)
    parse = settings.endpoint(config.settings.models.parse, model)
    if base_url or effort:  # another server without editing settings.yaml (#273)
        parse = Endpoint(parse.name, (base_url or parse.base_url).rstrip("/"),
                         effort or parse.reasoning_effort)  # fmt: skip
    name = parse.name
    index = None
    if examples:
        embed_at = settings.endpoint(config.settings.models.embed)
        embed = embed_at.name
        embedder = OpenAICompatEmbedder(embed_at.base_url, embed)
        if private:  # the real ledger; each case leaves its own row out of its examples
            index = private_index(embedder, embed)
        else:
            index = fake_ledger_index(config_dir, work_dir, embedder, embed)
    ctx = ParseContext.from_config(config)
    if index is not None:  # the ledger the examples come from also gives the subcategory names
        from lodestar.adapters.db.engine import make_engine
        from lodestar.adapters.db.transactions_repo import TransactionRepository

        engine = make_engine(index.db)
        ctx = ctx.with_subcategories(TransactionRepository(engine).used_subcategories())
        engine.dispose()
    return GraphPredictor(model_for(parse), name, ctx, index)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path)
    parser.add_argument("--results", type=Path)
    parser.add_argument(
        "--private", action="store_true", help="your real cases (evals/data/private/)"
    )
    parser.add_argument("--compare", action="store_true", help="show before/after vs last result")
    parser.add_argument("--live", action="store_true", help="run the real parse graph")
    parser.add_argument("--config", type=Path)
    parser.add_argument("--model", help="override models.parse (knowledge: models.embed)")
    parser.add_argument(
        "--no-examples", action="store_true", help="parse without few-shot retrieval"
    )
    parser.add_argument(
        "--task",
        choices=("parse", "bank", "plan", "knowledge", "chat", "interview", "digest"),
        default="parse",
    )
    parser.add_argument("--no-hint", action="store_true", help="bank: hide the bank's own category")
    parser.add_argument("--base-url", help="parse: the model's server, instead of settings.yaml")
    parser.add_argument("--effort", help="parse: the model's reasoning_effort")
    args = parser.parse_args()
    if args.task == "bank":
        run_bank_task(args)
        return
    if args.task == "plan":
        run_plan_task(args)
        return
    if args.task == "chat":
        run_chat_task(args)
        return
    if args.task == "knowledge":
        run_knowledge_task(args)
        return
    if args.task == "interview":
        run_interview_task(args)
        return
    if args.task == "digest":
        run_digest_task(args)
        return
    dataset, results, config = paths(args.private)
    dataset, results, config = (
        args.dataset or dataset,
        args.results or results,
        args.config or config,
    )
    cases = load_cases(dataset)
    predictor: Predictor = ScriptedPredictor.from_cases(cases)
    with tempfile.TemporaryDirectory() as work_dir:
        if args.live:
            examples = not args.no_examples
            predictor = _live(config, args.model, examples, Path(work_dir), args.private,
                              args.base_url, args.effort)  # fmt: skip
            from lodestar.config.catalog import catalog_of
            from lodestar.config.loader import load_config

            cases = with_subcategory_rule(cases, catalog_of(load_config(config)))
        misses = misses_path(args.private)
        path, table = run(
            cases, predictor, results, date.today(), compare=args.compare, misses=misses
        )
    print(table)
    if misses is not None:
        print(f"\nMisses report (stays on this PC): {misses}")
    print(f"\nSaved {path}")


def run_bank_task(args: argparse.Namespace) -> None:
    from lodestar.ai.evals import bank

    if args.private:
        raise SystemExit("--task bank has no private set: the fake cases are the eval set")
    cases = bank.load_bank_cases(args.dataset or bank.DEFAULT_DATASET)
    config = args.config or DEFAULT_CONFIG
    predictor: bank.BankPredictor = bank.ScriptedBankPredictor.from_cases(cases)
    with tempfile.TemporaryDirectory() as work_dir:
        if args.live:
            from lodestar.config.catalog import catalog_of
            from lodestar.config.loader import load_config

            predictor = bank.live_predictor(
                config, args.model, not args.no_examples, Path(work_dir), not args.no_hint
            )
            cases = bank.with_subcategory_rule(cases, catalog_of(load_config(config)))
        path, table = bank.run_bank(
            cases, predictor, args.results or bank.DEFAULT_RESULTS, date.today(), args.compare
        )
    print(table)
    print(f"\nSaved {path}")


def run_plan_task(args: argparse.Namespace) -> None:
    from lodestar.ai.evals import plan

    if args.private:
        raise SystemExit("--task plan has no private set: the fake persona's questions only")
    cases = plan.load_plan_cases(args.dataset or plan.DEFAULT_DATASET)
    config = args.config or plan.DEFAULT_CONFIG
    results = args.results or plan.DEFAULT_RESULTS
    if args.live:
        chat, name = plan.live_chat(config, args.model)
        path, table = plan.run_plan(cases, chat, name, results, date.today(), args.compare,
                                    config_dir=config)  # fmt: skip
    else:
        path, table = plan.run_scripted(cases, results, date.today(), args.compare)
    print(table)
    print(f"\nSaved {path}")


def run_chat_task(args: argparse.Namespace) -> None:
    from lodestar.ai.evals import chat, plan

    if args.private:
        raise SystemExit("--task chat has no private set: the fake persona and the course only")
    cases = chat.load_chat_cases(args.dataset or chat.DEFAULT_DATASET)
    results = args.results or chat.DEFAULT_RESULTS
    if args.live:
        path, table = chat.run_live(cases, results, date.today(), args.model, args.compare,
                                    args.config or plan.DEFAULT_CONFIG)  # fmt: skip
    else:
        path, table = chat.run_scripted(cases, results, date.today(), args.compare)
    print(table)
    print(f"\nSaved {path}")


def run_interview_task(args: argparse.Namespace) -> None:
    from lodestar.ai.evals import interview

    if args.private:
        raise SystemExit("--task interview has no private set: the fake personas only")
    personas = interview.load_personas(args.dataset or interview.DEFAULT_DATASET)
    results = args.results or interview.DEFAULT_RESULTS
    if args.live:
        path, table = interview.run_live(
            personas,
            results,
            date.today(),
            args.model,
            args.compare,
            args.config or interview.DEFAULT_CONFIG,
        )
    else:
        path, table = interview.run_scripted(personas, results, date.today(), args.compare)
    print(table)
    print(f"\nSaved {path}")


def run_digest_task(args: argparse.Namespace) -> None:
    from lodestar.ai.evals import digest

    if args.private:
        raise SystemExit("--task digest has no private set: the fake persona only")
    cases = digest.load_cases(args.dataset or digest.DEFAULT_DATASET)
    results = args.results or digest.DEFAULT_RESULTS
    if args.live:
        config = args.config or digest.DEFAULT_CONFIG
        path, table = digest.run_live(cases, results, date.today(), args.model, args.compare,
                                      config)  # fmt: skip
    else:
        path, table = digest.run_scripted(cases, results, date.today(), args.compare)
    print(table)
    print(f"\nSaved {path}")


def run_knowledge_task(args: argparse.Namespace) -> None:
    from lodestar.adapters.embeddings import Embedder, HashingEmbedder, OpenAICompatEmbedder
    from lodestar.ai.evals import knowledge

    if args.private:
        raise SystemExit("--task knowledge has no private set yet: the synthetic course only")
    cases = knowledge.load_cases(args.dataset or knowledge.DEFAULT_DATASET)
    embedder: Embedder = HashingEmbedder()
    model = "fake"
    if args.live:
        from lodestar.config.loader import load_config
        from lodestar.config.settings import Settings

        config = load_config(args.config or DEFAULT_CONFIG)
        embed_at = Settings.from_config(config).endpoint(config.settings.models.embed, args.model)
        model = embed_at.name
        embedder = OpenAICompatEmbedder(embed_at.base_url, model)
    path, table = knowledge.run_knowledge(
        cases, knowledge.DEFAULT_COURSE, embedder, model,
        args.results or knowledge.DEFAULT_RESULTS, date.today(), args.compare,
    )  # fmt: skip
    print(table)
    print(f"\nSaved {path}")


if __name__ == "__main__":
    main()
