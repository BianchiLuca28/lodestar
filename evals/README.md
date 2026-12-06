# Evals

The eval set is the backbone of every AI change (design §6.5).

```
datasets/parsing/cases.jsonl   synthetic cases for the fake persona (config.example/)
datasets/bank/cases.jsonl      synthetic bank-statement lines for the fake persona (#137)
datasets/receipts/             synthetic receipt photos, invoices and bills (photo, PDFs) and cases.jsonl (#140, #157)
results/receipts/              one JSON per receipt run
results/bank/                  one JSON per bank-line run
results/                       one JSON per run: <date>_<model>_<prompt-version>.json
data/private/                  git-ignored: cases built from your real ledger
results/private/               git-ignored: results on private cases
```

## Case format

One JSON object per line:

```json
{"id": "cash", "message": "caffè 1,30 in contanti", "sent_at": "2026-11-05T08:40:00+01:00",
 "expected": [{"date": "2026-11-05", "amount": "1.30", "from_account": "Contanti",
               "category": "🍝 Ristoranti", "subcategory": "Caffè", "note": "Caffè"}]}
```

Optional fields: `trip` (the trip tag; the case runs with trip mode on, as the app does during a trip) and `source_id` (private cases: the real row it came from, left out of its few-shot examples).

`expected` lists the ledger lines in order (`date, amount, from_account, to_account, category, subcategory, note, tag`). Amounts are strings compared as `Decimal`. Relative dates ("ieri", "sabato") resolve against `sent_at`.

## Your private cases

1. `make eval-gen-private` samples ~100 rows from `data/lodestar.db` (every category represented) and has the local model write the message you would have sent for each. It skips rows nobody would text: no note or a note without words, bookkeeping (“Stato iniziale”, “Ricalcolo”) and non-trip tags; only tags starting with “Vacanza” are trips. About 30% of cases are “sent” 1–6 days after the transaction, and their message must say when it happened in words (“ieri”, “giovedì”, “il 2 novembre”), so dates are tested too. A message must also say what its row depends on: “contanti” or the account name when the default account was not used, and a money-back word (“storno”, “rimborso”, “ritorno”, “reso”) for money received, and “amazon” for an Amazon-category row. Money received in a category whose rows are mostly expenses is a refund and needs a money-back word too, even when the note has none. If the model leaves one out, it is added at the end. It writes `data/private/cases.draft.jsonl`.
2. Read every line. Fix the `message` so it sounds like you, fix `expected` if the row itself was odd, and delete cases you do not want.
3. Save the result as `data/private/cases.jsonl`.
4. `make eval ARGS="--live --private"` runs them; results go to `results/private/`. Each case leaves its own row out of its few-shot examples.
5. Each private run also writes `results/private/misses.md`: every wrong case with the examples the model saw. Its top summary (expected → predicted category, names only) is safe to share; the cases below it are not.

## Running

- `make eval` runs the full set and prints a metrics table; `make eval ARGS=--compare` adds a before/after against the last saved result.
- `make eval ARGS="--live"` runs the real parser (`--model NAME` to try another model, `--no-examples` to switch off retrieval).
- Metrics: line count accuracy, exact match per field, category accuracy, amount accuracy, `note_loose` (same words ignoring case and accents) and `seconds_per_case`.
- Without `--live` the predictor is the scripted fake, so scores are 1.000. Results from the fake (`*_fake_*.json`) are git-ignored; commit results from real models to keep the history.
- CI runs the runner with the fake predictor through `pytest` (`backend/tests/unit/test_eval_runner.py`).

## Bank lines (#137)

The category suggestion for imported bank lines has its own set: `datasets/bank/cases.jsonl`, 39 fake movements written in Intesa Sanpaolo's style, with the category and subcategory the fake persona gives them.

```json
{"id": "coop-known", "note": "Coop Bologna Saragozza", "details": "Effettuato Il 03/11/2026 Alle Ore 1842 Mediante La Carta 5167 Xxxx Xxxx Xx01 Presso Coop Bologna Saragozza",
 "hint": "Generi alimentari e supermercato", "amount": "42.10", "direction": "out", "date": "2026-11-03",
 "expected": {"category": "🥦 Spesa", "subcategory": "Supermercato"}}
```

`note`, `details` and `hint` are Intesa's “Operazione”, “Dettagli” and “Categoria”; `direction` is `out` (money out of the account) or `in`. The cases mix places the fake ledger already knows (the few-shot examples should decide), new places clear from their name or the bank's category, online payments, bills, transfers and money in, and six ambiguous ones where the name or the bank's category misleads and only the past lines can decide (a Coop that is a bookshop, SumUp and Satispay payments), and three filling stations (“Distributore …”).

- `make eval ARGS="--task bank"` runs the scripted fake (CI); `make eval ARGS="--task bank --live"` the real suggestion graph, with examples from the fake persona's ledger.
- `--no-examples` switches off retrieval, `--no-hint` hides the bank's category, `--model NAME` tries another model, `--compare` adds a before/after against the last saved result.
- Metrics: `category_accuracy`, `subcategory_accuracy` (category and subcategory both right), `suggested_rate` (lines given any category) and `seconds_per_case`.
- There is no private set for this task: the fake cases follow the user's real spending mix without any of its rows.

## Receipts (#140)

Receipt photos are read in two steps (ADR 0027): the OCR model (`models.vision`, `glm-ocr`) transcribes the photo, the parse model (`models.parse`) picks the fields, code checks them.

```json
{"id": "bar-cash", "image": "bar-cash.jpg", "sent_at": "2026-11-04T21:00:00+01:00",
 "expected": {"merchant": "Bar Centrale", "date": "2026-11-04", "total": "2.80", "payment": "cash"}}
```

`image` sits next to `cases.jsonl`; dates on the receipt resolve against `sent_at`; `payment` is `card`, `cash` or `null` when the receipt doesn't say.

- `make receipt-samples` regenerates the 28 synthetic receipt photos and the 3 invoices and bills (a photo, a digital PDF, a scanned PDF; fixed seed, Pillow's bundled font).
- `make eval-receipts` runs the real reader on them; `--vision NAME` tries another OCR model, `--model NAME` another parse model, `--compare` adds a before/after, `--fake` a dry run without models.
- Metrics: `total_accuracy` (to the cent), `date_accuracy`, `merchant_accuracy` (ignoring case, accents, punctuation and the legal form; one name may hold the other), `payment_accuracy`, `all_fields_accuracy` and `seconds_per_receipt`.

### Your photos and PDFs

1. Put your receipt, invoice and bill photos (`.jpg`, `.png`, `.webp`) and PDFs (`.pdf`) in `data/private/receipts/`.
2. `make eval-receipts ARGS="--label-private"` reads each one and writes `data/private/receipts/cases.draft.jsonl` with what the reader saw. A file's `sent_at` is its date: fix it if the receipt has no year, or to the day a bill arrived (its due date counts only up to 60 days after it).
3. Correct every line against the photo and save the file as `cases.jsonl` in the same folder.
4. `make eval-receipts ARGS="--private"` runs them; results go to `results/private/receipts/`. Nothing there goes to git.
