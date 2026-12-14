# Lodestar manual

How to install, configure and run Lodestar. Written for the person using it; the developer's view is in `docs/design.md`. Interface labels are quoted in Italian, as they appear in the app ("Verifica saldo", "Approva tutte").

Examples come from the fake persona in `config.example/` (Marta Esempio), so they match what `make demo` shows.

## Start here

- [Getting started](getting-started.md): install the tools, set up Ollama, create your configuration, start the app.

## The pages

What each page shows, what you can do there, and how its figures are computed. Terms in bold link to the glossary in `CONTEXT.md`.

- [Inbox](pages/inbox.md): drafts and their statuses, Telegram messages, corrections and commands, trips, receipts, bank statements, "Approva tutte".
- [Movimenti](pages/movimenti.md): the ledger, filters, sorting, editing, export, balances and balance checks.
- [Panoramica](pages/panoramica.md): discretionary spending, savings rate, net worth, categories, trips, balances.
- [Portafoglio](pages/portafoglio.md): buckets, positions, coupons and maturities, trades, instruments, prices, the P4 toggle.
- [Piano](pages/piano.md): rule cards, "Modifica regole", "Chiedi al piano", the trajectory, planned expenses, the next P3 order, the digest and alerts.
- [Chat](pages/chat.md): what it answers, how answers are checked and cited, conversations, the step log, the course material.

## Configuration

The files in `config/`: every field, its default and limits, what it changes, and the error you get when it's wrong.

- [How configuration works](configuration/overview.md): the files, validation errors, when changes apply, environment variables.
- [settings.yaml](configuration/settings.md): models, agents, alerts, backups, ledger and portfolio categories, the one-time import.
- [accounts.yaml](configuration/accounts.md)
- [categories.yaml](configuration/categories.md)
- [buckets.yaml](configuration/buckets.md)
- [rules.yaml](configuration/rules.md): every rule kind, how its status is decided.
- [instrument_policy.yaml](configuration/instrument-policy.md): what each bucket may buy, how the P3 bond is picked.
- [plan.md](configuration/plan.md): how to write your plan so it can be cited.
- [Data files](configuration/data-files.md): importing your history and planned expenses, the sample bank exports.

## Operations

- [make targets](operations/make-targets.md): every command.
- [Telegram](operations/telegram.md): setting up the bot, what to send, the 24-hour limit.
- [The Telegram relay](operations/relay.md): keeping messages while the PC is off (AWS, ≈ €0): cost, setup, switching, removal.
- [Backups and restore](operations/backups.md)
- [The data folder and logs](operations/data-and-logs.md): what's stored where, the agents' step logs, what leaves your PC.
- [Updating](operations/updating.md)
- [Troubleshooting](operations/troubleshooting.md): model down, context full, CUDA crashes, Telegram gaps, configuration errors.

## Reference

- [Alerts](reference/alerts.md): every Telegram alert, when it fires and what it says.
- [HTTP API](reference/api.md): every route, for scripts and debugging.

