# make targets

Every command Lodestar offers, run from the project folder. `make help` prints the same list. Targets that take a file use `FILE=path`; `CONFIG=` and `DATA=` point at other folders than `config/` and `data/`.

## Running the app

| Command | What it does | When |
| --- | --- | --- |
| `make start` | Builds and starts Lodestar in Docker, in the background: closing the terminal doesn't stop it, and Docker starts it again after a reboot. The interface is on <http://127.0.0.1:8080>. Same as `docker compose up -d --build`. | Every day, and after an update. |
| `make stop` | Stops Lodestar (`docker compose down`). Your data stays in `data/`. | Before a restore, or to free the PC. |
| `make logs` | Follows the backend's log (`docker compose logs -f backend`). Ctrl+C stops following; the app keeps running. | When something looks wrong. |
| `make dev` | Builds and starts Lodestar in this terminal, with the log on screen. Ctrl+C stops it. | Developing, or watching a first start. |
| `make demo` | Rebuilds `data-demo/` from the fake persona: `config.example/`, its `ledger.csv` and `planned_expenses.csv`. Deletes the previous `data-demo/`. Runs in Docker, so it needs neither uv nor Ollama. | To try Lodestar, or reset the demo. |
| `make dev-demo` | Starts Lodestar on the fake persona (`config.example/` and `data-demo/`), with Telegram and the relay off. Run `make demo` first; afterwards, `make start` brings your own back. | Trying features without touching your data. |
| `make migrate` | Applies database migrations to `data/lodestar.db`. The app does it at every start, so you rarely need it. | Only if told to. |

## Your data

| Command | What it does | When |
| --- | --- | --- |
| `make import FILE=path.csv` | Imports your history once into an empty ledger (CSV in the `ledger.csv` layout, or the original Sheet's `.xlsx`). Add `ARGS=--dry-run` to check the file without writing anything. See [data-files.md](../configuration/data-files.md). | Once, at the start. |
| `make import-planned FILE=path.csv` | Loads your planned expenses once into an empty list. | Once, at the start. |
| `make backup` | Makes a database backup now, into the folder in `settings.yaml → backup`. | Before an update or a big change. |
| `make restore FILE=data/backups/lodestar-YYYYMMDD-HHMMSS.db` | Puts a backup back. Stop the app first. It asks you to type `si`; the replaced database is kept as `lodestar.db.before-restore-…`. See [backups.md](backups.md). | When something went wrong. |
| `make index-knowledge` | Indexes this manual and the course material in `knowledge/` now, instead of waiting for the hourly run. Needs Ollama running. | After adding or changing a file. |
| `make deploy-relay` | Deploys the Telegram relay to your AWS account; shows what it will create and asks you to confirm. Creates AWS resources (≈ €0 a month). See [relay.md](relay.md). | Once, when setting up the relay, or after updating it. |
| `make relay-webhook MODE=relay` | Points Telegram at the relay (`MODE=polling` points it back). Runs in the backend container, which reads `.env`. See [relay.md](relay.md). | When switching to or from the relay. |
| `make inspect-xlsx FILE=path.xlsx` | Prints the structure of a bank export (sheets, header, column types) without any of its values. | When your bank's export isn't recognised and you want to report it. |

## Checking the AI

| Command | What it does | When |
| --- | --- | --- |
| `make eval` | Runs an eval set on fake data and prints its scores. By default the message parser; `ARGS="--task bank"`, `"--task plan"`, `"--task knowledge"`, `"--task chat"`, `"--task interview"` (the plan interview) or `"--task digest"` (the monthly digest's explanation) for the others. Add `--live` to use the real models (otherwise a scripted model), `--model NAME` to try another model, `--compare` for a before/after against the last result. | Before switching models. |
| `make eval-receipts` | Runs the receipt eval: the OCR model, then the parse model. `ARGS="--vision NAME"` tries another OCR model. | Before switching the OCR model. |
| `make eval-gen-private` | Drafts about 100 eval cases from your real ledger into `evals/data/private/` (git-ignored), for you to review. | To measure the parser on your own messages. |
| `make receipt-samples` | Regenerates the synthetic receipts used by the receipt eval. | Rarely. |
| `make fake-ledger` | Regenerates `config.example/ledger.csv` (deterministic). | Rarely. |
| `make bank-samples` | Regenerates the synthetic bank exports in `config.example/bank/`. | Rarely. |

## For development

| Command | What it does |
| --- | --- |
| `make help` | Lists every target. |
| `make test` | Runs every test (`make test-backend`: pytest; `make test-frontend`: Vitest; `make test-relay`: the Telegram relay's tests, which never touch AWS). |
| `make test-backend` | Backend tests only. |
| `make test-frontend` | Frontend tests only. |
| `make lint` | Every linter and type check (`make lint-backend`: Ruff and mypy; `make lint-frontend`: ESLint and tsc; `make lint-relay`: Ruff and strict mypy on the relay). |
| `make lint-backend` | Backend lint and types only. |
| `make lint-frontend` | Frontend lint and types only. |
| `make test-relay` | The Telegram relay's tests only (`infra/relay/`). |
| `make lint-relay` | The relay's lint and strict types only. |
| `make gen-api` | Regenerates the frontend's API types from the backend. |
