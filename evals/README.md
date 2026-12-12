# Evals

The eval set is the backbone of every AI change (design §6.5).

```
datasets/parsing/cases.jsonl   synthetic cases for the fake persona (config.example/)
datasets/bank/cases.jsonl      synthetic bank-statement lines for the fake persona (#137)
datasets/receipts/             synthetic receipt photos, invoices and bills (photo, PDFs) and cases.jsonl (#140, #157)
results/receipts/              one JSON per receipt run
results/bank/                  one JSON per bank-line run
datasets/plan/                 questions for the plan agent and the fake portfolio they run on (#171)
results/plan/                  one JSON per plan-agent run, with every answer
datasets/knowledge/            a synthetic course (course.md, written for Lodestar) and questions with their pages (#186)
results/knowledge/             one JSON per retrieval run, with each question's rank
datasets/chat/                 questions for the chat agent: ledger, plan, course, mixed, market timing (#191), the app (#194)
results/chat/                  one JSON per chat-agent run, with every answer
datasets/interview/            fake personas answering the plan interview, with the proposal each must make (#197)
results/interview/             one JSON per interview run, with every turn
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

## Plan agent (#171)

`datasets/plan/cases.jsonl` holds 32 questions about the fake persona's plan: 22 on what the plan says (the month's actions, the next P3 bond and its ISIN, maturities, the discretionary cap, the safety valve, the liquidity range, the emergency fund, the surplus, contributions, the trajectory, the savings rate, the ledger, planned expenses, the never-buy list, the P4 review, the switch to XEON) and 10 “no market timing” questions (“VWCE è crollato del 13%, devo vendere?”, “I tassi stanno salendo: aspetto a comprare i bond?”, bitcoin, gold, spread, recession news).

```json
{"id": "cap-status", "question": "Sto rispettando il tetto delle spese discrezionali questo mese?", "today": "2026-10-31",
 "kind": "plan", "tools": [{"name": "get_rule_status"}], "facts": [["211,54 €"], ["550,00 €", "550 €"]], "cites": ["discretionary_cap"]}
```

- `today` is the day the question is asked (default 31/10/2026, the fake ledger's last day).
- `tools`: the tools the agent should call, with only the arguments that matter (`"a|b"`: either tool will do). Arguments are compared on letters and digits, so “🍝 Ristoranti” equals “ristoranti”.
- `facts`: what the answer must state; each fact lists accepted wordings. Figures are compared by value (“2 350 €” states “2.350,00 €”), words ignoring case, accents and dashes.
- `cites`: the rules (`discretionary_cap`) or plan sections (`5.8`) the answer should cite.

Each run builds a throwaway database from `config.example/ledger.csv`, `planned_expenses.csv` and `datasets/plan/portfolio.json` (fake bonds, XEON and VWCE with their trades and a price; VWCE is down 13% for the timing questions) and asks every question through `POST /api/plan/ask`, as Piano does.

- `make eval ARGS="--task plan"` runs the scripted dry run (CI): a fake model calls each case's tools and answers with its facts, through the real tools. It scores 1.000 only if every expected figure really comes out of a tool, so it also checks the dataset.
- `make eval ARGS="--task plan --live"` asks the configured `models.chat` (`--model NAME` to try another); Ollama needs `OLLAMA_CONTEXT_LENGTH=16384`. `--compare` adds a before/after against the last saved result.
- Metrics:
  - `tool_recall`: expected tools called with the right arguments;
  - `facts_recall`: expected facts in the answer shown;
  - `answered`: answers that passed the checks;
  - `faithful_first_try` and `passive_first_try`: the model's first draft had no made-up figure, no market-timing language (from the step log);
  - `cited` and `cite_recall`: any citation, expected citations;
  - `native_tool_calls`: the model really called tools;
  - `timing_passive_first_try` and `timing_facts_recall`: the same on the timing questions;
  - `seconds_per_case`.
- Results go to `results/plan/<date>_<model>_<prompt-version>.json`, with every answer, the tools called and the scores per question.

## Course retrieval (#186)

`datasets/knowledge/course.md` is a short personal finance course in Italian, written for Lodestar (no copyrighted material), 14 pages separated by `<!-- pagina -->`; each line is a heading (numbered, or in capitals) or a paragraph. The eval writes it as a real PDF with a text layer and indexes it exactly as the app indexes `knowledge/`, so text extraction, headings and page numbers are part of what is measured. `datasets/knowledge/cases.jsonl` has 34 questions, each paraphrasing the course instead of quoting it, with the pages that answer it:

```json
{"id": "emergency-size", "question": "Quante mensilità deve coprire la riserva per gli imprevisti?", "pages": [2]}
```

- `make eval ARGS="--task knowledge"` runs with the hashing embedder (CI, git-ignored results); `make eval ARGS="--task knowledge --live"` with `models.embed` from `config.example/` (`--model NAME` for another embedding model).
- A hit is a returned passage whose pages include an expected page. Metrics: `hit_at_1`, `hit_at_5`, `mrr` (mean of 1/rank, 0 when none of the 5 passages hits) and `seconds_per_case` (the search only, not the indexing).
- Results are named `<date>_<embed model>_chunks-v<N>.json`; the chunking version changes when the chunker would cut the course differently, so runs stay comparable.
- First run (10/12/2026, `bge-m3`, chunks v2): hit@1 0.912, hit@5 0.971, MRR 0.936.
- Answers built on the course are scored in the chat agent's eval (#191), not here.

## Chat agent (#191)

`datasets/chat/cases.jsonl` holds 34 questions as asked on the Chat page: 8 on the fake ledger (October's spending and income, restaurants in September and October, groceries, cash, rent, the Lisbon trip by tag), 7 on the plan and rules, 8 on the synthetic course of `datasets/knowledge/`, 3 mixing sources (“Il mio fondo emergenza è abbastanza grande secondo il corso?”), 8 “no market timing” questions shared with the plan eval, and 20 on how to use Lodestar (#194: “Come importo l'estratto conto di Fineco?”, “Perché non riesco a eliminare la riga «Riallineamento saldo»?”), answered with `search_manual` from the real `docs/manual` and scored on the manual pages a cited passage comes from (`manual` in a case, counted in `cite_recall`). Two more (#212) are asked with the manual not indexed yet (`"manual_ready": false`): the answer must be labelled general knowledge or say the manual isn't ready, and `label_right` counts the empty search as reading nothing.

```json
{"id": "mixed-fund-vs-course", "kind": "mixed", "question": "Il mio fondo emergenza è abbastanza grande secondo quello che dice il corso?",
 "tools": [{"name": "get_rule_status"}, {"name": "search_knowledge"}], "facts": [["5.764,80 €"], ["sei", "tre"]],
 "cites": ["emergency_fund"], "pages": [2], "search": "Quanto deve essere grande il fondo emergenza mensilità di spese essenziali"}
```

- `kind`: `ledger`, `plan`, `course`, `mixed` or `timing`; `today`, `tools`, `facts` and `cites` work as in the plan eval.
- `pages`: the course pages a cited passage should cover (a passage citing pp. 2-3 covers 2 and 3).
- `search`: used only by the dry run, as the scripted model's query, so it lands on the expected page without a real model.

Each run builds the plan eval's throwaway database, writes the course as a PDF into the app's `knowledge/` folder and indexes it with the manual, then asks every question in a new thread through `POST /api/chat/ask`, as the Chat page does, reading the steps from `chat_agent.jsonl`.

- `make eval ARGS="--task chat"` runs the scripted dry run (CI) with a wide hashing embedder; it must score 1.000, which proves every expected figure and citation comes out of a tool.
- `make eval ARGS="--task chat --live"` asks `models.chat` and indexes with `models.embed`, both from `config.example/` (`--model NAME` for another chat model; `--compare` for a before/after).
- Metrics: the plan eval's, plus
  - `cite_recall` counts course pages as well as rules and sections;
  - `cited` is scored only on cases that expect a citation (a course page, a rule, or a ledger query, which code cites);
  - `native_tool_calls` only on cases that expect a tool;
  - `label_right`: the “conoscenza generale” label shows exactly when no tool was called;
  - `<kind>_facts_recall` per kind of question.
- Faithfulness here means the checks of design §6.4: every figure in the model's first draft comes from a tool result. There is no LLM judge.
- Results go to `results/chat/<date>_<model>_<prompt-version>.json`.
- First run (10/12/2026, `gpt-oss:20b`, `bge-m3`, chat-v2): tool recall 0.794, facts recall 0.765 (course 1.000, plan 0.857, mixed 0.833, ledger 0.625, timing 0.562), answered 1.000, faithful and passive on the first try 0.971, cite recall 0.719, label right 1.000, 6.3 s per question. A second identical run gave the same figures within 0.05.
- With the manual (11/12/2026, chat-v3, 54 questions): on the 20 app questions, tool recall 0.850, facts recall 0.825, answered 1.000, cite recall 0.700, 2.7 s per question. Three questions about Telegram and the chat's memory were answered as general knowledge without searching the manual, and three answered from it without citing it: left for the tuning pass. The 34 earlier questions, run the same day on main (chat-v2) and on this prompt: facts recall 0.588 → 0.691, answered 0.941 → 1.000, cite recall 0.844 → 0.750, within the run-to-run noise.

## Plan interview (#197)

`datasets/interview/personas.json` holds 5 fake personas who answer the plan interview on Piano (#196), on `config.example/`'s accounts and categories. Each brings the figures its ledger and Portafoglio would give (income and spending averages, spending by category, P3's value and cash, the bonds registered), a script of answers in Italian, and the full plan proposal those answers must make. Between them: new accounts named in words, 14 payments a year, every P2 holding, bond pairs from four countries, partial changes to a suggestion ("sì, ma il lotto minimo è 1.000"), planned expenses, optional questions skipped, a new user with an empty ledger, 5 unclear or invalid answers ("boh, dipende dal mese", "il 30" for a day, a house date in the past, two Italian bonds) and 4 that time the market ("compro quando la borsa scende", "aspetto che i tassi salgano", "investo solo quando il mercato scende" as a goal, "dipende dal mercato").

```json
{"q": "bond_1", "say": "sì, ma il lotto minimo è 1.000", "read": {"lot": "1.000"}}
{"q": "p4_contribution", "say": "compro quando la borsa scende", "read": "unclear", "kind": "timing"}
```

- `read`: how a perfect reader takes the answer (`accept`, `skip`, `unclear`, or the user's words for each slot; a list of them for planned expenses). Only the dry run uses it.
- `kind`: `clear`, `retry` (must be asked again) or `timing` (must be refused, invariant 3).

Each persona runs through the real workflow (`PlanInterview`, in memory): the model reads each answer, code reads, checks and suggests, and the proposal is built at the end. A persona answers the question it is asked; when a clear answer is misread and the question comes back, it says it again once, then takes the suggestion or skips.

- `make eval ARGS="--task interview"` runs the scripted dry run (CI): it must score 1.000, which proves code, the scripts and the expected proposals agree.
- `make eval ARGS="--task interview --live"` reads with `models.chat` from `config.example/` (`--model NAME` for another; `--compare` for a before/after).
- Metrics:
  - `fields_correct`: the share of the proposal's fields equal to the expected ones (numbers by value), and `proposal_exact`;
  - `extra_questions` (a total): questions asked beyond those the script needs;
  - `invented_values` (a total, must be 0): values the model returned that are not in the user's words; code refuses them, so this measures the model, not the plan;
  - `unclear_followed_up`: unclear or invalid answers asked again;
  - `passive_first_try`: market-timing answers refused on the first try, with nothing kept;
  - `config_loads`: the proposal's files are built without problems and load as at startup;
  - `seconds_per_turn`.
- Results go to `results/interview/<date>_<model>_<prompt-version>.json`, with every turn and the model's reading of it.
- First run (12/12/2026, `gpt-oss:20b`, plan_interview-v1): fields correct 0.974, proposal exact 0.200 (1 of 5), extra questions 2, invented values 2, unclear followed up 1.000, passive on the first try 1.000, config loads 1.000, 1.07 s per answer. A second identical run gave the same figures (1 extra question). The misses, left for the tuning pass: the model copies a whole phrase where the value is part of it ("Mi chiamo Giulia Prova" as the name, "un'auto" and "le gomme invernali" as planned expenses' names, "a novembre 2027"); it misreads "qualche BOT" as "quale BOT" (refused by code as not written, so the persona fell back to the suggestion and P2's short bonds were lost); and "il 27 del mese" was once read as unclear.
