# The data folder and logs

Where Lodestar keeps what you enter, what it writes on its own, and how to see what it did.

## Folders at the project root

| Folder | Holds | In git? |
| --- | --- | --- |
| `config/` | Your configuration and plan. Lodestar only reads it, except when you save the Regole form or press "Applica" on a plan proposal. Each save keeps the files it replaced in `config/.backups/<date-time>/` (the last 20 saves). A save writes all its files or none: if the app stops in the middle, the next start puts the previous files back. | No |
| `data/` | Everything Lodestar writes (below). | No |
| `knowledge/` | Your course PDFs and notes for the Chat page. Mounted read-only: Lodestar never writes there. | No (only its README) |
| `data-demo/` | The fake persona's database, from `make demo`. Safe to delete. | No |
| `config.example/` | The fake persona. | Yes |

## Inside `data/`

| Path | What it is |
| --- | --- |
| `data/lodestar.db` | The database: ledger, drafts, trades, prices, planned expenses, digests, chat conversations, the index of your course material and of this manual. Plus `lodestar.db-wal` and `lodestar.db-shm` while the app runs: don't delete or copy them by hand. |
| `data/backups/` | Backups and a copy of receipt photos (see [backups.md](backups.md)). |
| `data/receipts/` | Receipt photos and PDFs sent to the bot, shrunk, so a draft can show what it was read from. |
| `data/logs/plan_agent.jsonl` | One line per step of every "Chiedi al piano" question and digest explanation. |
| `data/logs/chat_agent.jsonl` | One line per step of every Chat question. |

To copy your data by hand, stop the app first, or use `make backup`, which is safe while it runs.

## The agents' step logs

Each line records one step: the question received, each model call (time taken, tokens in and out, how it ended), each tool (its name, arguments, how much it returned, time taken, any error), the checks on the answer, any limit reached, and the final answer's outcome. **Tool results are never written**: the log says the ledger was read for October, not what's in it.

On the Chat page, "Dettagli" under an answer shows its steps in order. Deleting a conversation also removes its lines from `chat_agent.jsonl`. The files aren't trimmed otherwise: they grow by a few kilobytes per question.

Nothing is sent to a cloud tracing service: Lodestar turns LangChain/LangSmith tracing off at startup, whatever the environment says.

## The app's own log

What the backend prints (startup, configuration errors, jobs, failures) goes to Docker:

```
docker compose logs backend          # everything since start
docker compose logs -f backend       # follow live
docker compose logs --tail 100 backend
```

Start here when something doesn't work: see [troubleshooting.md](troubleshooting.md).

## What leaves your PC

Only:

- Telegram's API, when the bot is set up;
- price providers (Yahoo Finance for ETFs, Borsa Italiana for bonds), once a day per instrument;
- your backup folder, if it's a synced drive.

The models run in Ollama on your PC. No telemetry.
