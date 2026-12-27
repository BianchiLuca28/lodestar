# Getting started

From nothing to Lodestar running on your PC with your own configuration. The steps are for Windows; on macOS or Linux the same tools exist and the commands are the same.

## 1. Install the tools

| Tool | Why |
| --- | --- |
| [Docker Desktop](https://www.docker.com/products/docker-desktop/), with the WSL2 backend | Runs Lodestar (backend and interface). |
| [Ollama](https://ollama.com/) | Runs the AI models on your GPU, outside Docker. |
| [uv](https://docs.astral.sh/uv/) and GNU make | Run the `make` commands (backups, import, evals). |
| Git | Gets the code and its updates. |

Then get the code: `git clone https://github.com/BianchiLuca28/lodestar.git` and open a terminal in the `lodestar` folder.

## 2. Set up Ollama

Lodestar talks to Ollama from inside Docker and sends it long prompts, so two settings matter. On Windows, set them as **user environment variables** (Settings → System → About → Advanced system settings → Environment Variables), then quit Ollama from the tray and start it again:

| Variable | Value | Why |
| --- | --- | --- |
| `OLLAMA_HOST` | `0.0.0.0` | Ollama listens only on `127.0.0.1` by default, which Docker can't reach. |
| `OLLAMA_CONTEXT_LENGTH` | `16384` | A question that reads several tools needs about 7,000 tokens; Ollama's default of 4,096 cuts answers off. |

Then pull the models named in `settings.yaml` (the example's are below):

```
ollama pull gpt-oss:20b
ollama pull glm-ocr
ollama pull bge-m3
```

`gpt-oss:20b` needs a GPU with about 16 GB of memory to run well; on less, answers are slow. You can use other models: see `models` in [settings.md](configuration/settings.md).

## 3. Try it on the fake persona (optional)

```
make demo
make dev-demo
```

`make demo` builds a database from the fake persona in `config.example/` into `data-demo/`, inside Docker (it needs Docker only); `make dev-demo` starts Lodestar on it. Without make, the README's "Try it first" has the same steps as plain `docker compose` commands. Open <http://127.0.0.1:8080>. Your own `config/`, `data/` and `knowledge/` aren't touched (the demo's course material is an empty folder in `data-demo/`), and the Telegram bot and the relay are off, so your real messages stay out of the demo. It replaces a running Lodestar while it runs: stop it with Ctrl+C, then `make start` brings yours back. The demo's "Modifica regole" and "Applica" save into `config.example/`: `git checkout config.example` undoes them.

## 4. Create your configuration

The easy way: skip this step. On the first start without `config/`, Lodestar copies `config.example/` into it so it can start, and Piano opens the plan interview ("Costruisci il piano"): answer its questions and press "Applica" on the proposal. See [Piano](pages/piano.md).

By hand, if you prefer:

```
cp -r config.example config
```

Then edit the files in `config/`: accounts, categories, buckets, then your plan and its rules. [configuration/overview.md](configuration/overview.md) explains each file and how they refer to one another. The app checks them when it starts and tells you what's wrong.

## 5. Bring your history in (once)

If you have past movements, write them as a CSV in the layout of `config.example/ledger.csv` and import them into the empty ledger: see [data-files.md](configuration/data-files.md). Coming from the original Google Sheet, follow `docs/cutover.md` instead. You can also start with an empty ledger and a balance check per account ("Verifica saldo" on Movimenti).

## 6. Start Lodestar

```
make start
```

(or `docker compose up -d --build` without make). Lodestar runs in the background: closing the terminal doesn't stop it. `make stop` stops it, `make logs` shows what the backend is doing. To have it back after every reboot, turn on Docker Desktop → Settings → General → "Start Docker Desktop when you sign in": Docker then starts Lodestar on its own (`restart: unless-stopped`), and you can also start or stop it from Docker Desktop's Containers list.

The first build takes a few minutes. Open <http://127.0.0.1:8080>. The sidebar on the left lists the six pages (on a narrow window it folds into a top bar: open it with the menu button), and the badges at its bottom say whether the backend and the models are reachable. Above them, "Sistema", "Chiaro" and "Scuro" choose the theme: by default Lodestar follows your system's light or dark setting, and a choice is remembered by this browser. On a wide window, the panel button next to the logo ("Nascondi menu") hides the sidebar completely, and the button top left ("Mostra menu") brings it back; this is remembered too. Drag the sidebar's right edge to make it wider or narrower (or focus it and use the arrow keys); a double click on the edge restores the default width. When it is narrow, the theme buttons show only their icons.

What happens on its own once it runs:

- a database backup at startup and then once a day (see [backups.md](operations/backups.md));
- prices fetched once a day;
- this manual indexed at startup, and your course material in `knowledge/` a minute after, then both hourly;
- the monthly digest on the 1st (or the first start after it);
- with Telegram set up, messages read every 30 seconds and alerts checked hourly.

## 7. Set up Telegram (optional)

To log expenses from your phone and receive the digest and alerts: [telegram.md](operations/telegram.md).

## 8. Add your course material (optional)

Copy the PDFs and Markdown notes you want the Chat page to quote into `knowledge/` (subfolders are fine). They are indexed within the hour, or at once with `make index-knowledge`. Only `.pdf` and `.md` files are read; `knowledge/` is git-ignored and mounted read-only.

Your interface is only reachable from your PC: Lodestar listens on `127.0.0.1`.
