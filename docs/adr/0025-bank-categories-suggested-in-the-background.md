# Imported lines get their category in the background, one line per model call

Builds on ADR 0024 (the LLM's role in imports is the category) and ADR 0021 (fixed sequences are plain workflows).

**Context.** A statement brings tens to a hundred movements at once (#137). Each needs a category from the user's list, which a local model can suggest from the bank's description, the bank's own category ("Ristoranti e bar") and the user's past lines. With `gpt-oss:20b` one suggestion takes a few seconds, so a statement takes minutes. The user should not wait for that to see the import report, and Ollama may be off when the file is uploaded. Only one model fits in 16 GB of VRAM at a time (design §6), and the example search needs the embedder.

**Decision.**
- Each imported draft is **queued** (`drafts.suggestion = "queued"`, migration 0020; lines imported earlier and still untouched are queued by the migration too), and keeps the bank's category as a hint (`drafts.bank_category`). The upload answers with the report at once.
- A background job (`jobs/suggest_categories.py`) starts right after the upload, and every 10 minutes to catch up. One run at a time.
- **One model at a time:** the job first fetches the examples of every queued line with the embedder, then asks the chat model (`models.parse`) about each line in turn. Drafts fill in one by one, and the Inbox refreshes every few seconds while any is still queued.
- **One line per call**, through a small LangGraph workflow (`ai/graphs/suggest_category.py`): extract → validate in code → retry once with the errors. After two invalid answers, or when the model says nothing fits, the category stays empty with a review note. A category is never invented.
- The suggestion is a new draft version by the AI. It is applied only to a draft still pending, still queued and still at the version the model saw: a user's edit or decision meanwhile wins and takes the draft out of the queue.
- **Model down:** the run stops at the first failure. The waiting lines keep an empty category and a note ("the language model did not answer…") and stay queued; the next run fills them in once Ollama is back (the user's choice, 03/12/2026). The import itself never depends on the model.

**Considered:**
- Suggesting during the upload: the report would wait minutes, and fail with Ollama off.
- Several lines per call: faster, but one bad answer spoils a batch, the retry-once rule gets murky, and lines can't be measured one by one in the eval.
- Leaving lines empty for good when the model is down: simpler, but the user would categorise by hand what the model would have done an hour later.

**Consequences.** A statement takes minutes to be fully suggested, visible as "Categoria in arrivo…" on each waiting line. Approved lines feed the example index with the bank's own wording, so the next statement's suggestions follow the user's choices. The eval set for this task is `evals/datasets/bank/` (`make eval ARGS="--task bank"`).
