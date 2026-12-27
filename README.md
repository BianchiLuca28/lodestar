# Lodestar

[![CI](https://github.com/BianchiLuca28/lodestar/actions/workflows/ci.yml/badge.svg)](https://github.com/BianchiLuca28/lodestar/actions/workflows/ci.yml)

**A local-first, AI-assisted personal finance tracker that keeps you on your own plan.**

A lodestar is the star you navigate by. Here the star is your written financial plan, and Lodestar tells you whether you are still on course: not by chasing markets, but by checking every euro you spend and save against the rules you set for yourself.

> **The interface and the Telegram bot speak Italian**, and amounts are in euro. The code, the docs and the manual are in English.

![Panoramica: the month at a glance](docs/images/panoramica.png)

| Inbox: drafts from a bank statement | Chat: answers with their source |
| --- | --- |
| ![Inbox](docs/images/inbox.png) | ![Chat](docs/images/chat.png) |

<details>
<summary>Piano: the rules checked by code, the next order, the trajectory</summary>

![Piano](docs/images/piano.png)

</details>

<sub>Screenshots from the demo's fake persona (see "Try it first").</sub>

## What it does

- **Log expenses in plain language.** Message a Telegram bot ("cena da Zi Nenè 50€, Marco me ne ha ridati 25"), or send a photo of a receipt, and get ready-made ledger lines back.
- **You approve everything.** AI output is always a draft; one tap to accept, reject or correct.
- **Runs on your machine.** Your data, the language models and the embeddings stay on your PC (Ollama). An optional AWS relay, free at this volume, only holds Telegram messages while the PC is off.
- **Checks your plan.** Rules like "discretionary spending ≤ €700/month" or "liquidity between €1,500 and €3,500" are evaluated by code; a local agent explains the results, sends a monthly digest and tells you when a planned purchase is due.
- **Tracks buckets and portfolio.** Savings split into buckets (liquidity, emergency fund, house, long term) with targets, contributions, positions and daily prices.
- **Reconciles your bank.** Import a bank statement (XLSX) and match it line by line against the ledger.
- **Answers questions with sources.** Chat over your ledger, your plan, your own course material and the manual, with citations.
- **Never times the market.** Suggestions act only on your plan's calendar and thresholds, within an instrument policy you write yourself.

## Try it first

See Lodestar working on a fake persona (Marta) before setting anything up. You need only [Docker Desktop](https://www.docker.com/products/docker-desktop/) and git:

```
git clone https://github.com/BianchiLuca28/lodestar.git
cd lodestar
docker compose --env-file demo.env run --rm --build backend python -m lodestar.jobs.initial_import /app/config/ledger.csv --config /app/config --data /app/data
docker compose --env-file demo.env run --rm backend python -m lodestar.jobs.planned_import /app/config/planned_expenses.csv --data /app/data
docker compose --env-file demo.env up -d
```

The first command builds Lodestar (a few minutes) and loads ten months of Marta's movements; the second her planned expenses. Open <http://127.0.0.1:8080>: Panoramica, Movimenti, Portafoglio and Piano work without any AI. With Ollama set up (step 1 below), Chat, "Chiedi al piano" and drafts from a bank statement (samples in `config.example/bank/`) work too. The demo keeps its data in `data-demo/` and has the Telegram bot off.

When you're done, `docker compose down`. To use Lodestar for real, follow Install below; the demo stays in `data-demo/` (`make demo` resets it).

## Install

You need [Docker Desktop](https://www.docker.com/products/docker-desktop/), [Ollama](https://ollama.com/) and git. A GPU with about 16 GB of memory runs the default models well; smaller models work on less, more slowly.

1. **Set up Ollama.** Set two environment variables (on Windows: user environment variables), then quit Ollama and start it again: `OLLAMA_HOST=0.0.0.0`, so Docker can reach it, and `OLLAMA_CONTEXT_LENGTH=16384`, since long questions need it. Then pull the models:
   ```
   ollama pull gpt-oss:20b
   ollama pull glm-ocr
   ollama pull bge-m3
   ```
2. **Get Lodestar and start it:**
   ```
   git clone https://github.com/BianchiLuca28/lodestar.git
   cd lodestar
   docker compose up -d --build
   ```
3. **Open <http://127.0.0.1:8080>.** Lodestar starts on an example plan (Marta, a fake persona). On the Piano page, press **"Costruisci il piano"** to build your own in a short interview, with no files to edit. Accounts and categories are in `config/`, explained in the [manual](docs/manual/configuration/overview.md).

The first build takes a few minutes. Lodestar then runs in the background and comes back after a reboot whenever Docker Desktop starts.

**Optional:**
- **Telegram bot:** create a bot with [@BotFather](https://t.me/BotFather), copy `.env.example` to `.env`, fill in the token and your numeric user ID, then `docker compose restart backend`. See [Telegram setup](docs/manual/getting-started.md#7-set-up-telegram-optional).
- **Your past movements:** import a CSV once; see [data files](docs/manual/configuration/data-files.md).
- **Course material** for the chat: put PDFs or Markdown files in `knowledge/`.
- **Other engines:** any OpenAI-compatible server works, one per model if you like (Basalt, llama.cpp, …). See [Running models on Basalt or llama.cpp](docs/manual/operations/troubleshooting.md#running-models-on-basalt-or-llamacpp).

## Daily use

| | |
| --- | --- |
| Start, or update after `git pull` | `docker compose up -d --build` (or `make start`) |
| Stop | `docker compose down` (or `make stop`) |
| Logs | `docker compose logs -f backend` (or `make logs`) |
| Backups | automatic, into `data/backups/`; `make backup` makes one now |

You can also start and stop it from Docker Desktop's Containers list. The `make` shortcuts need GNU make, and backups and imports also need [uv](https://docs.astral.sh/uv/).

**Something wrong?** The badges at the bottom of the sidebar say whether the backend and each model server are reachable, and a broken config file opens a page naming the file and the field. See [troubleshooting](docs/manual/operations/troubleshooting.md).

## Documentation

- **[The manual](docs/manual/README.md):** installation, every page, every configuration field, operations and troubleshooting.
- [`docs/design.md`](docs/design.md): the full design. [`docs/adr/`](docs/adr/): why things are the way they are. [`CONTEXT.md`](CONTEXT.md): the domain language.

## How it works

```
Phone (Telegram) ──▶ Telegram Bot API ──▶ optional AWS relay (holds messages while the PC is off)
                                │  read by
                                ▼
Your PC (Docker Compose, bound to 127.0.0.1)
  FastAPI · SQLite · LangGraph agents · rules engine · React UI
                                │
                                ▼
          Ollama (or any OpenAI-compatible server) on your GPU
```

**Stack:** Python 3.12 · FastAPI · SQLite + sqlite-vec · LangGraph · Ollama · React + TypeScript + Vite · Tailwind + shadcn/ui · AWS SAM (Lambda, API Gateway, DynamoDB, S3) · Docker Compose

Developed and used daily on Windows 11. macOS and Linux should work, but aren't tested.

## Roadmap

Every phase below is done; v1.0.0 is the first public release.

| Phase | Scope |
| --- | --- |
| v0.0 | Repo, agent context, CI, config skeleton, eval harness |
| v0.1 | Ledger, spreadsheet import, balance checks, export, backups |
| v0.2 | Telegram bot, LangGraph parser, Inbox, evals |
| v0.3 | Dashboards, portfolio, prices |
| v0.4 | Bank XLSX reconciliation, receipt photos |
| v0.5 | Rules engine, plan agent, digest and alerts |
| v0.6 | Knowledge base (RAG) and chat |
| v0.7 | Visual refresh |
| v0.8 | AWS relay: messages wait while the PC is off |
| v0.9 | Robustness: no message, crash or bad file breaks the app or the ledger |
| Tuning | Agents, digest and plan interview tuned against their evals; one server per model |

## Development

Needs [uv](https://docs.astral.sh/uv/), [pnpm](https://pnpm.io/), Node 24 and GNU make.

```bash
cd backend && uv sync && cd ..
cd frontend && pnpm install && cd ..
make help          # every target
make lint test     # what CI runs
make dev           # the stack in this terminal, with its logs
```

Pre-commit runs Ruff on `backend/` and ESLint on `frontend/` before each commit:

```bash
uv tool install pre-commit
pre-commit install
```

## Contributing

The project is built issue by issue with an AI coding agent; [`CLAUDE.md`](CLAUDE.md) describes the workflow and the invariants every change must respect. Issues and PRs are welcome.

## Disclaimer

Lodestar is a personal tool for tracking and education. It is not financial advice, and nothing it says is a recommendation to buy or sell any security.

## License

[GNU Affero General Public License v3.0](LICENSE)
