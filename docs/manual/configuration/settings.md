# settings.yaml

How Lodestar runs: which models it uses, how the agents are budgeted, which Telegram alerts you get, where backups go, which categories the ledger and the portfolio write to, and how the one-time spreadsheet import maps your history.

Required sections: `llm`, `models`, `ledger`, `portfolio`. Every other section can be left out and takes its defaults. Unknown keys are rejected at startup.

A few fields are accepted but **not used yet**: they are marked *reserved* below. Setting them changes nothing today.

## General

| Field | Type, default | What it changes |
| --- | --- | --- |
| `locale` | `it` or `en`, default `it` | *Reserved.* The interface is in Italian. |
| `currency` | `EUR` only, default `EUR` | *Reserved.* Lodestar works in euros only; any other value is rejected. |
| `timezone` | a timezone name, default `Europe/Rome` | What "today" means: the month on Panoramica and Piano, "ieri" and "sabato" in your Telegram messages, the day rules are checked, when the digest's month starts. Use a name such as `Europe/Rome`; an unknown name stops the app. |

Example: `timezone: Europe/Rome`.

## `llm`: where the models run

| Field | Type, default | What it changes |
| --- | --- | --- |
| `llm` | section, required | |
| `llm.base_url` | URL starting with `http://` or `https://`, required | The OpenAI-compatible endpoint every model call goes to: Ollama by default. In Docker the environment variable `LODESTAR_LLM_BASE_URL` overrides it with `http://host.docker.internal:11434`, so keep `http://127.0.0.1:11434` here. |

Error without the scheme: `settings.yaml → llm.base_url: String should match pattern '^https?://'`.

All AI runs on this endpoint. Nothing is sent to a cloud model.

## `models`: one model per task

| Field | Type, default | What it changes |
| --- | --- | --- |
| `models` | section, required | |
| `models.parse` | model name, required | Reads your Telegram messages into drafts, suggests categories for imported bank lines, picks fields from a receipt's text. Example: `gpt-oss:20b`. |
| `models.chat` | model name, required | The plan agent ("Chiedi al piano" on Piano), the digest's explanation, and the Chat page. Example: `gpt-oss:20b`. |
| `models.vision` | model name, optional | The OCR model that reads receipt photos and scanned pages of your course PDFs. Example: `glm-ocr`. Without it, photos sent to the bot can't be read, and scanned PDF pages in `knowledge/` are listed as waiting for OCR. |
| `models.embed` | model name, required | The embedding model for the examples the parser learns from and for searching your course material. Example: `bge-m3`. Changing it re-embeds everything on the next start (it takes a few minutes with a large course). |

### A model on another server (#273)

Each model can also be written as a mapping, to run it on another OpenAI-compatible server (Basalt, llama.cpp, vLLM…) or to set how much it thinks. A plain name, as above, is the same as a mapping with `name` only.

| Field | Type | Meaning |
| --- | --- | --- |
| `models.parse.name`, `models.chat.name`, `models.vision.name`, `models.embed.name` | model name, required in a mapping | The model, as the server calls it (Basalt: its alias; llama.cpp: the id in `/v1/models`). |
| `models.parse.base_url`, `models.chat.base_url`, `models.vision.base_url`, `models.embed.base_url` | URL starting with `http://` or `https://`, optional | The server this model runs on, without `/v1`. Without it, `llm.base_url` (or Docker's `LODESTAR_LLM_BASE_URL`). |
| `models.parse.reasoning_effort`, `models.chat.reasoning_effort`, `models.vision.reasoning_effort`, `models.embed.reasoning_effort` | `none`, `minimal`, `low`, `medium`, `high` or `xhigh`, optional | How much the model thinks before answering, sent with every request. Without it nothing is sent and the server's default applies. `none` suits parsing (fast, one field at a time); `high` suits the chat. Not every server or model knows every level. |

```yaml
models:
  parse: {name: qwen4, base_url: "http://host.docker.internal:8081", reasoning_effort: none}
  chat: {name: qwen4, base_url: "http://host.docker.internal:8081", reasoning_effort: high}
  vision: glm-ocr   # still on Ollama: llm.base_url
  embed: bge-m3     # still on Ollama: Basalt has no embeddings
# From Docker (make start, make dev); a backend run outside Docker writes http://127.0.0.1:8081.
```

Errors name the field, e.g. `settings.yaml → models.chat.base_url: String should match pattern '^https?://'` or `models.parse.reasoning_effort: Input should be 'none', 'minimal', …`. The badge at the bottom of the sidebar checks each server; when one is down it names its address and the models on it. See [Running models on Basalt or llama.cpp](../operations/troubleshooting.md#running-models-on-basalt-or-llamacpp) for each engine's commands, Docker included.

Each name must be pulled in Ollama first (`ollama pull gpt-oss:20b`). A name Ollama doesn't have isn't caught at startup: the calls fail, and the status badges at the bottom of the sidebar and the pages say the model doesn't answer. Compare models with `make eval` before switching (see [make-targets.md](../operations/make-targets.md)).

## `plan_agent`: the plan agent's budgets and disclaimer

The plan agent answers "Chiedi al piano" on Piano and writes the digest's short explanation.

| Field | Type, default | What it changes |
| --- | --- | --- |
| `plan_agent` | section, optional | |
| `plan_agent.disclaimer` | text, default "Queste indicazioni applicano il tuo piano: non sono una consulenza finanziaria personalizzata." | Added by code under every answer of the plan agent, the digest and the Chat page. Write it as your plan says. |
| `plan_agent.max_tool_calls` | whole number 1–20, default 8 | How many tools the agent may call for one question. Past it, the agent answers with what it has read and says what it couldn't read. |
| `plan_agent.tool_timeout_s` | seconds above 0, default 15 | How long one tool may take before it's stopped and reported to the agent as failed. |
| `plan_agent.answer_timeout_s` | seconds above 0, default 180 | The time for a whole answer, all model and tool calls included. Past it the agent is told to answer with what it has; an answer still being written a minute later stops with a message. |

Example (the fake persona's disclaimer): `disclaimer: "Queste indicazioni applicano il piano di Marta: non sono una consulenza finanziaria personalizzata."`

## `chat_agent`: the Chat page's budgets

| Field | Type, default | What it changes |
| --- | --- | --- |
| `chat_agent` | section, optional | |
| `chat_agent.max_tool_calls` | whole number 1–20, default 8 | As `plan_agent.max_tool_calls`, for each chat question. |
| `chat_agent.tool_timeout_s` | seconds above 0, default 15 | As `plan_agent.tool_timeout_s`. |
| `chat_agent.answer_timeout_s` | seconds above 0, default 180 | As `plan_agent.answer_timeout_s`. |
| `chat_agent.history_tokens` | whole number 500–100000, default 6000 | How much of the earlier conversation is sent with each question, so follow-ups like "e a ottobre?" work. Older tool results are dropped first, then the oldest questions and answers; the question you're asking is always kept. The page still shows the whole conversation. Raise it only if Ollama's context is above 16,384 tokens. |

The chat uses `plan_agent.disclaimer`.

## `alerts`: Telegram alerts

One switch per kind of alert, all on by default. Alerts are sent only while Telegram is set up (see [telegram.md](../operations/telegram.md)), each event once. What each one says and when it fires is in [alerts.md](../reference/alerts.md).

| Field | Type, default | Alert |
| --- | --- | --- |
| `alerts` | section, optional | |
| `alerts.safety_valve` | `true`/`false`, default `true` | The liquidity account went under the safety valve this month: next month's transfer is reduced. |
| `alerts.contributions` | `true`/`false`, default `true` | The month's transfer or savings-plan purchase wasn't found after its day. |
| `alerts.p3_order` | `true`/`false`, default `true` | The quarterly P3 order is due, with the bond to buy. |
| `alerts.coupon` | `true`/`false`, default `true` | A coupon was received: it goes into the next P3 order. |
| `alerts.maturity` | `true`/`false`, default `true` | A bond matures within 30 days. |
| `alerts.p4_review` | `true`/`false`, default `true` | P4 crossed its review threshold. |
| `alerts.planned_expense` | `true`/`false`, default `true` | A planned expense is due within 60 days. |
| `alerts.rule_breach` | `true`/`false`, default `true` | Any other rule in breach. |

Example: `alerts: { coupon: false }` turns off coupon alerts and keeps the rest.

## `ledger`

| Field | Type, default | What it changes |
| --- | --- | --- |
| `ledger` | section, required | |
| `ledger.adjustment_category` | a category name, required | The category of the "Rettifica" line written when you confirm a balance check ("Verifica saldo" on Movimenti) and the real balance differs from Lodestar's. The line is excluded from statistics, so it moves the balance without counting as income or spending. Example: `❓ Varie`. |

Error: `settings.yaml → ledger.adjustment_category: unknown category '…'` when it isn't in `categories.yaml`.

## `portfolio`: the lines a trade writes

When you record a trade on Portafoglio, Lodestar writes its money into the ledger as lines. These fields say which account and categories those lines use.

| Field | Type, default | What it changes |
| --- | --- | --- |
| `portfolio` | section, required | |
| `portfolio.trade_account` | an account name, required | The broker account trades settle on, unless a trade names another. Example: `Broker Orsa`. |
| `portfolio.trade_cash` | section, required | The line that moves a trade's value (and the accrued interest of a bond). It's a transfer of savings, not spending. |
| `portfolio.trade_cash.category` | a category name, required | Its category. Pick one with `stats: false`, so purchases never count as spending. Example: `📊 Investimenti`. |
| `portfolio.trade_cash.subcategories` | map of asset class → subcategory, default none | The subcategory by asset class: `govt_bond`, `equity_etf`, `money_market_etf`. Example: `{ govt_bond: Bond, equity_etf: ETF, money_market_etf: ETF }`. |
| `portfolio.trade_fees` | section, required | Commissions and stamp duty on a trade. They are real spending. |
| `portfolio.trade_fees.category` | a category name, required | Must count in statistics (`stats: true`). Example: `🏦 Banca`. |
| `portfolio.trade_fees.subcategory` | a subcategory of it, optional | Example: `Commissioni`. |
| `portfolio.trade_taxes` | section, required | Taxes withheld on a sale. Real spending too. |
| `portfolio.trade_taxes.category` | a category name, required | Must count in statistics. Example: `🏦 Banca`. |
| `portfolio.trade_taxes.subcategory` | a subcategory of it, optional | Example: `Imposte`. |
| `portfolio.trade_coupons` | section, optional | Coupons and dividends received, net. Without it, the local model suggests a category for each one. |
| `portfolio.trade_coupons.category` | a category name | Example: `📊 Investimenti`. |
| `portfolio.trade_coupons.subcategory` | a subcategory of it, optional | Example: `Cedole`. |

Errors:
- `settings.yaml → portfolio.trade_account: unknown account '…'`;
- `settings.yaml → portfolio.trade_cash.category: unknown category '…'`, and the same for the other sections;
- `settings.yaml → portfolio.trade_cash.subcategories.govt_bond: 📊 Investimenti has no 'Bonds'`;
- `settings.yaml → portfolio.trade_fees.category: 📊 Investimenti has stats: false, but this counts as spending` (the same for `trade_taxes`).

## `initial_import`: the one-time import of your history

Read only by `make import`, which loads your history once into an empty ledger (see [data-files.md](data-files.md) and [make-targets.md](../operations/make-targets.md)). The running app ignores this section.

| Field | Type, default | What it changes |
| --- | --- | --- |
| `initial_import` | section, optional | |
| `initial_import.asset_classes` | map of the spreadsheet's "Asset" label → mapping, default none | Which positions of your old spreadsheet become instruments, of which class and bucket. Labels not listed are skipped and named in the report. |
| `initial_import.asset_classes.<key>.asset_class` | `equity_etf`, `money_market_etf` or `govt_bond` | The instrument's class. |
| `initial_import.asset_classes.<key>.bucket` | a bucket id | The bucket its value counts in. Error: `unknown bucket '…'`. |
| `initial_import.asset_classes.<key>.isin` | text, optional | Not used for labels; see `instruments` below. |
| `initial_import.asset_classes.<key>.ticker` | text, optional | Not used for labels; see `instruments` below. |
| `initial_import.instruments` | map of ticker → mapping, default none | Overrides the label mapping for one ticker. |
| `initial_import.instruments.<key>.asset_class` | as above | |
| `initial_import.instruments.<key>.bucket` | a bucket id | |
| `initial_import.instruments.<key>.isin` | text, optional | Fills a missing ISIN. |
| `initial_import.instruments.<key>.ticker` | text, optional | The ticker to keep in Lodestar, if it should differ from the spreadsheet's. |
| `initial_import.skip_tickers` | list of tickers, default none | Positions and their trades left out on purpose. |
| `initial_import.watchlist` | list of tickers, optional | Positions never traded are imported only if listed here. Leave the key out to keep them all. |
| `initial_import.adjustment` | section, optional | One extra line the plan asks the import to add, such as a realignment of balances before tracking started. |
| `initial_import.adjustment.date` | date | Example: `2026-03-01`. |
| `initial_import.adjustment.amount` | amount | Example: `1234.56`. |
| `initial_import.adjustment.account` | an account name | Example: `Banca Aurora`. Error: `unknown account '…'`. |
| `initial_import.adjustment.direction` | `in` or `out` | Money into or out of that account. |
| `initial_import.adjustment.category` | a category name | Example: `❓ Varie`. Error: `unknown category '…'`. |
| `initial_import.adjustment.note` | text | Example: `Riallineamento saldi`. |

Example:

```yaml
initial_import:
  asset_classes:
    ETF Monetario: { asset_class: money_market_etf, bucket: P2 }
    Titolo di Stato: { asset_class: govt_bond, bucket: P3 }
    ETF Azionario: { asset_class: equity_etf, bucket: P4 }
```

## `backup`

| Field | Type, default | What it changes |
| --- | --- | --- |
| `backup` | section, optional | Without it, no automatic backups are made. |
| `backup.schedule` | `daily` only, default `daily` | A backup is made at startup and checked hourly, whenever the newest one is over a day old. |
| `backup.targets` | list, default none | Where backups go. |
| `backup.targets[].kind` | `folder` or `s3` | `folder` is a folder on your PC. `s3` is *reserved* for a later phase: it's accepted and does nothing. |
| `backup.targets[].enabled` | `true`/`false`, default `false` | Only the first enabled `folder` target is used. |
| `backup.targets[].path` | folder path | For `folder`: a relative path is under `data/` (`backups` means `data/backups/`); an absolute path also works, such as a synced cloud folder. |
| `backup.targets[].bucket` | text | *Reserved* for `s3`. |
| `backup.targets[].region` | text | *Reserved* for `s3`. |

What a backup contains, how many are kept and how to restore one: [backups.md](../operations/backups.md).

## `telegram`: where messages are read from

| Field | Type, default | What it changes |
| --- | --- | --- |
| `telegram` | section, optional | |
| `telegram.source` | `polling` or `relay`, default `polling` | `polling`: Lodestar reads the bot directly while it runs; Telegram keeps unread messages 24 hours. `relay`: Lodestar reads them from your [Telegram relay](../operations/relay.md) on AWS, which keeps them 30 days; needs `LODESTAR_RELAY_URL` and `LODESTAR_RELAY_KEY` in `.env`. Point Telegram at the relay first with `make relay-webhook MODE=relay`. Read at startup: restart after changing it. |

## `notifications`

| Field | Type, default | What it changes |
| --- | --- | --- |
| `notifications` | section, optional | |
| `notifications.telegram` | `true`/`false`, default `false` | *Reserved.* Telegram is on when `.env` has the bot token and your user ID, whatever this says. |
| `notifications.digest_day` | whole number 1–28, default 1 | The day the monthly digest (about the month just closed) is built and sent: on that day, or the first start after it. `5` waits until the 5th, for example to include a salary paid on the 3rd. |
| `notifications.quiet_hours` | two times `"HH:MM"`, default none | Telegram alerts and the digest wait while it's quiet: `["22:00", "08:00"]` holds them from 22:00 to 08:00, and the first hourly check after 08:00 sends them. Replies to what you send (drafts, "Ricevuto", commands) are never held. An empty list, or the same two times, means never quiet; anything else stops the app with an error naming the field. |
