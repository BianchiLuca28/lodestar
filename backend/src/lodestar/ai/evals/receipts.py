"""The receipt eval set: photos and what they say (issue #140, design §6.5, ADR 0027).

Usage: make eval-receipts [ARGS="[--private] [--vision NAME] [--model NAME] [--compare]"]
       make eval-receipts ARGS="--label-private"   (drafts the cases of your own photos)

Each case is a receipt image with the merchant, date, total and payment it shows. The real
two-step reader runs on every image: the OCR model (`models.vision`) then the parse model
(`models.parse`). Metrics per field, exact: the total to the cent, the date, the merchant
normalised (case, accents, legal form; one name may hold the other), the payment; all four
together; the category of the draft the parser makes from the reading, as the Telegram job does
(#156: cases that state one); seconds per receipt. `--fake` runs a scripted perfect reader
instead (no models).

The synthetic set is in git (`evals/datasets/receipts/`, from `make receipt-samples`); your own
photos and their cases stay in `evals/data/private/receipts/`, git-ignored.
"""

import argparse
import datetime as dt
import json
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import TYPE_CHECKING, Literal, Protocol
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ValidationError

from lodestar.adapters.documents import read_document
from lodestar.ai.evals.runner import (
    DEFAULT_CONFIG,
    PRIVATE_CONFIG,
    REPO_ROOT,
    _previous,
    _slug,
    _table,
)
from lodestar.ai.graphs.read_receipt import (
    PROMPT_VERSION,
    Document,
    ReceiptResult,
    read_receipt,
)
from lodestar.domain.receipts import receipt_message, same_merchant

if TYPE_CHECKING:
    from langchain_core.language_models import BaseChatModel

    from lodestar.ai.graphs.parse_message import ParseContext

DEFAULT_DATASET = REPO_ROOT / "evals" / "datasets" / "receipts" / "cases.jsonl"
DEFAULT_RESULTS = REPO_ROOT / "evals" / "results" / "receipts"
PRIVATE_DIR = REPO_ROOT / "evals" / "data" / "private" / "receipts"
PRIVATE_RESULTS = REPO_ROOT / "evals" / "results" / "private" / "receipts"
ROME = ZoneInfo("Europe/Rome")
READABLE = (".jpg", ".jpeg", ".png", ".webp", ".pdf")  # photos, and invoices or bills (#157)


class Expected(BaseModel):
    merchant: str | None = None
    date: dt.date | None = None
    total: Decimal | None = None
    payment: Literal["card", "cash"] | None = None
    category: str | None = None  # of the draft made from the reading; None: not scored


class ReceiptCase(BaseModel):
    id: str
    image: str  # next to cases.jsonl: a photo or a PDF
    sent_at: datetime  # dates on the receipt resolve against this day
    expected: Expected

    @property
    def sent_on(self) -> date:
        return self.sent_at.astimezone(ROME).date()


def load_receipt_cases(path: Path) -> list[ReceiptCase]:
    cases = []
    for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not raw.strip():
            continue
        try:
            cases.append(ReceiptCase.model_validate(json.loads(raw)))
        except ValidationError as exc:
            raise SystemExit(f"{path}:{number}: {exc}") from exc
    return cases


def document_of(path: Path) -> Document:
    document = read_document(path.read_bytes())
    if document is None:
        raise SystemExit(f"{path}: neither an image nor a PDF that opens")
    return document


class ReceiptPredictor(Protocol):
    model: str
    prompt_version: str

    def predict(self, document: Document, sent_on: date) -> ReceiptResult: ...

    def category(self, result: ReceiptResult, sent_at: datetime) -> str | None: ...


class GraphReceiptPredictor:
    """The real reader: OCR model, then parse model, validated in code."""

    def __init__(
        self,
        vision: "BaseChatModel",
        parse: "BaseChatModel",
        model: str,
        ctx: "ParseContext | None" = None,
    ) -> None:
        self.vision, self.parse, self.model, self.ctx = vision, parse, model, ctx
        self.prompt_version = PROMPT_VERSION

    def predict(self, document: Document, sent_on: date) -> ReceiptResult:
        return read_receipt(self.vision, self.parse, document, sent_on)

    def category(self, result: ReceiptResult, sent_at: datetime) -> str | None:
        """The first line's category of the draft the Telegram job would make (no caption)."""
        from lodestar.ai.graphs.parse_message import parse_message

        if self.ctx is None or result.total is None:
            return None
        text = receipt_message(
            result.merchant, result.date, result.total, result.payment, None, result.purpose
        )
        today = sent_at.astimezone(ROME).date()
        ahead = result.date if result.date is not None and result.date > today else None
        lines = parse_message(self.parse, self.ctx, text, sent_at, latest=ahead).lines
        return lines[0].category if lines else None


@dataclass
class ScriptedReceiptPredictor:
    """Answers each case's expected fields, in order: a dry run of the runner (CI)."""

    cases: Sequence[ReceiptCase]
    model: str = "fake"
    prompt_version: str = PROMPT_VERSION
    _next: int = 0

    def predict(self, document: Document, sent_on: date) -> ReceiptResult:
        e = self.cases[self._next].expected
        self._next += 1
        return ReceiptResult(e.merchant, e.date, e.total, e.payment, "", None, 1)

    def category(self, result: ReceiptResult, sent_at: datetime) -> str | None:
        return self.cases[self._next - 1].expected.category


def score_receipts(
    pairs: Sequence[tuple[Expected, ReceiptResult]], categories: Sequence[str | None] = ()
) -> dict[str, float]:
    """Per-field accuracy; `categories`: the drafts' categories, one per pair, when measured."""
    if not pairs:
        return {}
    fields = {
        "total": [r.total == e.total for e, r in pairs],
        "date": [r.date == e.date for e, r in pairs],
        "merchant": [
            same_merchant(r.merchant, e.merchant) if e.merchant else r.merchant is None
            for e, r in pairs
        ],
        "payment": [r.payment == e.payment for e, r in pairs],
    }
    metrics = {f"{name}_accuracy": sum(hits) / len(hits) for name, hits in fields.items()}
    every = [all(hits) for hits in zip(*fields.values(), strict=True)]
    metrics["all_fields_accuracy"] = sum(every) / len(every)
    stated = [(e.category, got) for (e, _), got in zip(pairs, categories, strict=False)
              if e.category]  # fmt: skip
    if stated:
        metrics["category_accuracy"] = sum(e == got for e, got in stated) / len(stated)
    return metrics


def run_receipts(
    cases: Sequence[ReceiptCase],
    images: Path,
    predictor: ReceiptPredictor,
    results_dir: Path,
    today: date,
    compare: bool = False,
) -> tuple[Path, str]:
    started = time.perf_counter()
    results = [predictor.predict(document_of(images / c.image), c.sent_on) for c in cases]
    categories = [predictor.category(r, c.sent_at) for c, r in zip(cases, results, strict=True)]
    elapsed = time.perf_counter() - started
    pairs = [(c.expected, r) for c, r in zip(cases, results, strict=True)]
    metrics = score_receipts(pairs, categories)
    metrics["seconds_per_receipt"] = elapsed / len(cases) if cases else 0.0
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


def label_private(folder: Path, predictor: ReceiptPredictor, sent_on: date | None = None) -> Path:
    """Read every photo and PDF in `folder` and write `cases.draft.jsonl` with what the reader
    saw, for you to correct and save as `cases.jsonl`. A file's send day is its date unless
    given."""
    rows = []
    for path in sorted(p for p in folder.iterdir() if p.suffix.lower() in READABLE):
        day = sent_on or datetime.fromtimestamp(path.stat().st_mtime, ROME).date()
        result = predictor.predict(document_of(path), day)
        sent_at = datetime.combine(day, dt.time(21), ROME)
        expected = Expected(
            merchant=result.merchant,
            date=result.date,
            total=result.total,
            payment=result.payment,
            category=predictor.category(result, sent_at),
        )
        rows.append(
            {
                "id": path.stem,
                "image": path.name,
                "sent_at": f"{day.isoformat()}T21:00:00+01:00",
                "expected": json.loads(expected.model_dump_json()),
            }
        )
    draft = folder / "cases.draft.jsonl"
    draft.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), "utf-8")
    return draft


def live_predictor(config_dir: Path, vision: str | None, model: str | None) -> ReceiptPredictor:
    from lodestar.adapters.llm import model_for
    from lodestar.ai.graphs.parse_message import ParseContext
    from lodestar.config.loader import load_config
    from lodestar.config.settings import Endpoint, Settings

    config = load_config(config_dir)
    settings = Settings.from_config(config)
    models = config.settings.models
    if models.vision is None and vision is None:
        raise SystemExit("no OCR model: set models.vision in settings.yaml or pass --vision")
    ocr = (settings.endpoint(models.vision, vision) if models.vision
           else Endpoint(vision or "", settings.llm_base_url))  # fmt: skip
    parse = settings.endpoint(models.parse, model)
    return GraphReceiptPredictor(
        model_for(ocr, 300),
        model_for(parse, 300),
        f"{ocr.name}+{parse.name}",
        ParseContext.from_config(config),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private", action="store_true", help="your photos (evals/data/private/)")
    parser.add_argument("--label-private", action="store_true", help="draft your photos' cases")
    parser.add_argument("--fake", action="store_true", help="a scripted reader, no models")
    parser.add_argument("--vision", help="override models.vision (the OCR model)")
    parser.add_argument("--model", help="override models.parse")
    parser.add_argument("--config", type=Path)
    parser.add_argument("--compare", action="store_true", help="show before/after vs last result")
    args = parser.parse_args()
    config = args.config or (
        PRIVATE_CONFIG if args.private or args.label_private else DEFAULT_CONFIG
    )
    if args.label_private:
        draft = label_private(PRIVATE_DIR, live_predictor(config, args.vision, args.model))
        print(f"Wrote {draft}: correct it and save it as cases.jsonl")
        return
    dataset = PRIVATE_DIR / "cases.jsonl" if args.private else DEFAULT_DATASET
    results = PRIVATE_RESULTS if args.private else DEFAULT_RESULTS
    cases = load_receipt_cases(dataset)
    predictor: ReceiptPredictor = (
        ScriptedReceiptPredictor(cases)
        if args.fake
        else live_predictor(config, args.vision, args.model)
    )
    path, table = run_receipts(
        cases, dataset.parent, predictor, results, date.today(), args.compare
    )
    print(table)
    print(f"\nSaved {path}")


if __name__ == "__main__":
    main()
