# How configuration works

Everything personal about your finances lives in the `config/` folder at the root of the project: your accounts, categories, buckets, rules, instrument policy and written plan. Lodestar reads it at startup and never asks for the same information anywhere else.

## The files

| File | What it holds | Page |
| --- | --- | --- |
| `settings.yaml` | Models, agents, alerts, backups, the ledger and portfolio categories, the one-time import | [settings.md](settings.md) |
| `accounts.yaml` | Your accounts and which bucket each belongs to | [accounts.md](accounts.md) |
| `categories.yaml` | Categories and subcategories, which count as discretionary, which count in statistics | [categories.md](categories.md) |
| `buckets.yaml` | Your pillars (P1–P4): targets, monthly contributions, the house date | [buckets.md](buckets.md) |
| `rules.yaml` | The plan's rules that code checks every day | [rules.md](rules.md) |
| `instrument_policy.yaml` | What each bucket may buy, the bond pair, the never-buy list | [instrument-policy.md](instrument-policy.md) |
| `plan.md` | Your written financial plan, which the agents read and cite | [plan.md](plan.md) |

`config.example/` holds the same files for a fake persona, Marta Esempio, plus sample data (`ledger.csv`, `planned_expenses.csv`, `bank/`, see [data-files.md](data-files.md)). Every example in this manual comes from there.

## Creating your config

1. Copy the example: `cp -r config.example config`.
2. Edit each file. Start with `accounts.yaml`, `categories.yaml` and `buckets.yaml`, since the other files refer to them.
3. Write your plan in `plan.md`, then point each rule's `plan_section` at the heading it comes from.
4. Start the app (`make start`). If anything is wrong, the page says what, naming the file and the field (below).

`config/` is git-ignored: your files never reach GitHub.

## When changes take effect

- **`rules.yaml`** can also be edited on Piano with the **Regole** form. Saving there checks the new rules exactly as at startup, writes `rules.yaml` back (your comments are kept, the previous file is kept in `config/.backups/`) and uses them at once. The form changes thresholds and amounts only; it can't add or remove rules, change a rule's kind or its `plan_section`.
- **Every other change** needs a restart: `docker compose restart backend` (or `make start` after `make stop`).

## Validation: what happens when something is wrong

Lodestar checks every file when it starts, and it never starts half-configured. If something is wrong, the backend stops and prints every problem it found, one per line, naming the file and the field. Read them with `docker compose logs backend`.

There are four kinds of problem.

**A file is missing or isn't valid YAML:**

```
settings.yaml: file missing in config
rules.yaml: invalid YAML: mapping values are not allowed here (line 12, column 9)
rules.yaml: invalid YAML: day is out of range for month
Config directory config not found. Start from the example: cp -r config.example config
```

**A field has the wrong type, is out of range, or is unknown.** Every file forbids keys it doesn't know, so a typo fails instead of being silently ignored:

```
settings.yaml → notifications.digest_day: Input should be less than or equal to 28
settings.yaml → models.chatt: Extra inputs are not permitted
accounts.yaml → accounts[2].type: Input should be 'cash', 'bank', 'broker' or 'postal'
rules.yaml → rules[0].discretionary_cap.limit: Input should be greater than or equal to 0
```

`accounts[2]` is the third account: positions count from 0.

**A name doesn't match another file.** Accounts, buckets, categories and plan sections are referred to by name, and every reference is checked:

```
accounts.yaml → accounts[1].bucket: unknown bucket 'P5'
settings.yaml → portfolio.trade_account: unknown account 'Broker Ors'
rules.yaml → rules[3].plan_section: plan.md has no section '5.9'
instrument_policy.yaml → buckets.P5: unknown bucket 'P5'
```

The specific checks are listed with each field in the pages of this section.

**Names are compared exactly**, including emoji, accents and capitals: `🍝 Ristoranti` and `Ristoranti` are different categories.

## Amounts, dates and names

- **Amounts** are in euros, positive, with at most two decimals: `550`, `1234.56`. Use a dot for decimals in YAML (`1234.56`, not `1.234,56`).
- **Dates** are `YYYY-MM-DD`: `2026-09-30`.
- **Days of the month** (`by_day`, `digest_day`) go from 1 to 28, so they exist in every month.
- **Text** with a colon, a `#` or a leading emoji is safest in quotes: `"Queste indicazioni…: …"`.

## Environment variables

A few things come from the environment rather than from `config/`, because they are secrets or depend on where the app runs. Put them in `.env` at the project root (git-ignored); Docker Compose reads it.

| Variable | What it does |
| --- | --- |
| `LODESTAR_TELEGRAM_BOT_TOKEN` | The bot's token from BotFather. Without it Telegram is off. See [telegram.md](../operations/telegram.md). |
| `LODESTAR_TELEGRAM_USER_ID` | Your numeric Telegram user ID: only your messages are read. |
| `LODESTAR_RELAY_URL` | The Telegram relay's address (`RelayUrl` from `make deploy-relay`). See [relay.md](../operations/relay.md). |
| `LODESTAR_RELAY_KEY` | The app's key for reading the relay; the same value as the SSM parameter `/lodestar/relay/app-key`. Needed with `telegram.source: relay`. |
| `LODESTAR_RELAY_WEBHOOK_SECRET` | The secret Telegram sends the relay with every update; the same value as the SSM parameter `/lodestar/relay/webhook-secret`. |
| `LODESTAR_LLM_BASE_URL` | Overrides `llm.base_url`. Docker sets it to `http://host.docker.internal:11434` to reach Ollama on the host. |
| `LODESTAR_CONFIG_DIR`, `LODESTAR_DATA_DIR`, `LODESTAR_KNOWLEDGE_DIR` | Where the backend looks for `config/`, `data/` and `knowledge/`. Docker sets them; you don't need to. |
| `LODESTAR_EXAMPLE_CONFIG_DIR` | The example configuration copied into an empty `config/` at the first start. Default: `config.example` in the repository; Docker copies it into the image as `/app/config.example` and sets this. |
| `LODESTAR_MANUAL_DIR` | Where the backend finds this manual, for the chat. Default: `docs/manual` in the repository; Docker copies it into the image as `/app/manual` and sets this. |
| `LODESTAR_CONFIG`, `LODESTAR_DATA`, `LODESTAR_KNOWLEDGE` | Which folders on your PC Docker mounts as config, data and knowledge (default `./config`, `./data`, `./knowledge`). `make dev-demo` sets them in `demo.env` to run on the fake persona. |
