# Troubleshooting

What you see, why, and what to do. For anything not listed, read the backend's log first: `docker compose logs --tail 100 backend`.

## The app doesn't start

**The page says "Lodestar non è partito".** A configuration file is invalid or half-written, or the database update failed. The page lists each problem with its file and field (the same lines are in `docker compose logs backend`), such as

```
settings.yaml → notifications.digest_day: Input should be less than or equal to 28
accounts.yaml → accounts[4].bucket: unknown bucket 'P5'
```

Until it's fixed the pages stay closed, and Telegram and the scheduled jobs (prices, backups, digest) are stopped. Fix the file (see [configuration/overview.md](../configuration/overview.md)) and run `make dev` again. `Config directory config not found` means you haven't created `config/` yet: `cp -r config.example config`.

If the problem is in `lodestar.db` ("the database update failed"), the message names the copy saved just before the update, in the backups folder (`lodestar-pre-migration-<revision>-<time>.db`). Restore it with `make restore FILE=…` after going back to the version you had, and report the error.

**The page at 127.0.0.1:8080 doesn't load at all.** The backend container isn't running: `docker compose logs backend` says why.

**Docker says the port is in use.** Something else listens on 8080. Stop it, or change `127.0.0.1:8080:80` in `docker-compose.yml` to another port such as `127.0.0.1:8081:80`.

## The page says "Il backend si sta riavviando…"

The backend isn't answering: it's starting up after `make dev`, an update or a crash. Wait: the page asks again every few seconds, and when the backend is back it reloads its data on its own. If it stays for more than a minute, `docker compose logs backend` says why.

## A badge says "⚠ …: errore"

A background job or something Lodestar depends on is failing: "⚠ Telegram: errore", "⚠ Modello locale: errore", "⚠ Backup: errore" and so on. Hover over the badge for the error. It goes away on its own at the first run that works. "⚠ Backup in pausa: unità non trovata" means the backup folder's drive isn't connected (see [backups.md](backups.md)).

## The model doesn't answer

**The badge at the bottom of the sidebar says "LLM non raggiungibile", or an answer says "Il modello non risponde: riprova più tardi."**

1. Is Ollama running? Look for its icon in the tray, or open <http://127.0.0.1:11434> in a browser: it should say "Ollama is running".
2. In Docker, Ollama must listen on every interface: the user environment variable `OLLAMA_HOST=0.0.0.0`, then quit Ollama from the tray and start it again.
3. Are the models pulled? `ollama list` must show every name in `settings.yaml → models`. Pull a missing one with `ollama pull <name>`.

What keeps working meanwhile: the whole interface, Telegram buttons and commands, backups and prices. Telegram messages wait and become drafts once the model is back; bank lines get their category suggestions then too.

A call that can't reach the model, or gets a server error, is tried once more after a second before giving up, which covers Ollama restarting. A few seconds after Lodestar starts, it loads the chat and parse models (the log says "model … loaded"), so the first question doesn't wait for the load. If the first answer after a restart is still slow, the model was evicted by another one: Ollama keeps as many as fit on the GPU.

**An answer stops with "Il modello non risponde" after a few minutes.** It went past `chat_agent.answer_timeout_s` (Chat) or `plan_agent.answer_timeout_s` ("Chiedi al piano"), plus a minute for the final answer. Raise it in `settings.yaml` if your model is slow, or ask a narrower question.

## Running models on Basalt or llama.cpp

Lodestar talks to any server with an OpenAI-compatible API, one per model if you like ([settings.md](../configuration/settings.md#a-model-on-another-server-273)). Ollama stays the default; [Basalt](https://github.com/jesdga95/basalt) and [llama.cpp](https://github.com/ggml-org/llama.cpp) work the same way. You change `settings.yaml` only.

**For every engine:**

- **Use a port other than 8080:** Lodestar's page is on 8080. Basalt below uses 8081; `llama serve` picks its own (9931 in the examples).
- **From Docker,** the app reaches your PC as `host.docker.internal`: write `base_url: "http://host.docker.internal:8081"`. The server can keep listening on 127.0.0.1: Docker Desktop forwards the request through it. `LODESTAR_LLM_BASE_URL` only changes the default address, so it never moves a model that names its own server. A backend run outside Docker (for development) writes `http://127.0.0.1:8081` instead.
- **`name` must be the model's name on that server:** Basalt's alias (`qwen4`), or the id llama.cpp lists at `http://127.0.0.1:9931/v1/models`.
- **Receipts** keep working with `models.vision: glm-ocr` on Ollama: it reads the photo into text, and `models.parse` picks the fields, wherever it runs.
- **Embeddings** (`models.embed`) need a server that offers `/v1/embeddings`: Ollama, or llama.cpp with the model started with `--embeddings`. Basalt has none.
- **One GPU:** don't let Ollama load a chat model while another engine holds the GPU. Keep only the small models (OCR, embeddings) on Ollama.
- After editing `settings.yaml`, `docker compose restart`. The sidebar shows "LLM attivo" when every server answers, or names the one that doesn't and the tasks on it.
- Compare before you switch: `make eval` with `--config` pointing at a copy of your settings, or `ARGS="--private --live --model NAME --base-url URL --effort none"` for your own messages (see [make-targets.md](make-targets.md)).

### Basalt

Start Basalt on port 8081 and allow requests addressed to `host.docker.internal`. Without `--allowed-host`, Basalt refuses them ("refused Host 'host.docker.internal:8081'"). Don't use `--api-key` instead: Lodestar sends a fixed key (`ollama`), so Basalt would refuse every request.

```powershell
.\bin\basalt.exe serve models\Qwen4-35B-A3B-NVFP4.basalt --alias qwen4 --gpu 0 --kv int8 --max-context 262144 --ple-io direct --port 8081 --allowed-host host.docker.internal
```

The same settings fit in a config file, one per model, so switching model is one command. `basalt_qwen4.json`:

```json
{
  "version": 2,
  "models": [
    {
      "model": "models/Qwen4-35B-A3B-NVFP4.basalt",
      "alias": "qwen4",
      "gpu": 0,
      "kv": "int8",
      "max-context": 262144,
      "ple-io": "direct"
    }
  ],
  "server": {
    "port": 8081,
    "allowed-host": ["host.docker.internal"]
  }
}
```

`basalt_gemma4.json`, a slightly smaller model:

```json
{
  "version": 2,
  "models": [
    {
      "model": "models/Gemma-4-26B-A4B-it-NVFP4-F8.basalt",
      "alias": "gemma4-26b",
      "gpu": 0,
      "max-context": 131072
    }
  ],
  "server": {
    "port": 8081,
    "allowed-host": ["host.docker.internal"]
  }
}
```

Then start one or the other:

```powershell
.\bin\basalt.exe serve --config basalt_qwen4.json
.\bin\basalt.exe serve --config basalt_gemma4.json
```

Both listen on 8081, so `base_url` stays the same; `name` follows the alias. With Qwen4:

```yaml
models:
  parse: {name: qwen4, base_url: "http://host.docker.internal:8081", reasoning_effort: none}
  chat: {name: qwen4, base_url: "http://host.docker.internal:8081", reasoning_effort: high}
  vision: glm-ocr
  embed: bge-m3
```

With Gemma, write `name: gemma4-26b` in both lines and restart Lodestar. `reasoning_effort` takes the levels the model lists at `http://127.0.0.1:8081/v1/models` (`reasoning.supported_efforts`); a level it doesn't know may be refused. Leave it out to use the model's default.

- **"RAM low: … < 2048 MiB guard"** in Basalt's window: Basalt stops a request when your PC has less than 2 GB of free RAM, and Lodestar shows a model error. Close other programs; the next message or question works again.
- Basalt has no embeddings, and reads images only when started with `--vision` (not needed: receipts use `glm-ocr`).

### llama.cpp

`llama serve` with no model starts in router mode: it lists the models in its cache and loads each on its first request.

```yaml
models:
  parse: {name: "ISTA-DASLab/Muse-Glimmer-1.5-30B-GSQ-RCO-GGUF:IQ3_XXS", base_url: "http://host.docker.internal:9931"}
  chat: {name: "ISTA-DASLab/Muse-Glimmer-1.5-30B-GSQ-RCO-GGUF:IQ3_XXS", base_url: "http://host.docker.internal:9931"}
  vision: glm-ocr
  embed: bge-m3
```

- **`name`** is the id from `http://127.0.0.1:9931/v1/models`, quoted (it contains `/` and `:`).
- **The port:** pass `--port 9931` (or another free port) so it doesn't change between starts.
- **Several models at once** (chat, OCR, embeddings) must fit on the GPU together; `--models-max` limits how many stay loaded, and a model swapped out loads again on its next request, which is slow.
- **Embeddings on llama.cpp:** start the embedding model with `--embeddings` (in router mode, through a presets file, `--models-preset`). Changing `models.embed` re-embeds the examples, the course and the manual at the next start.
- **OCR on llama.cpp:** a GLM-OCR GGUF needs its `mmproj` file; leave `models.vision` on Ollama unless you've checked it with `make eval-receipts`.
- Leave `reasoning_effort` out unless you've checked that the model takes it.
- Not tested with Lodestar yet: run the evals before relying on it.

## The answer is cut off ("context full")

**An answer on Piano or Chat says "La risposta non entra nella memoria del modello. Aumenta il contesto di Ollama (OLLAMA_CONTEXT_LENGTH=16384) e riprova."**

Ollama's default context of 4,096 tokens is too small for questions that read several tools. Set the user environment variable `OLLAMA_CONTEXT_LENGTH=16384`, restart Ollama, and ask again. Lodestar never shows a half-written answer.

If it still happens with 16,384, lower `chat_agent.history_tokens` in `settings.yaml`, or start a new conversation.

## The model crashes while loading ("CUDA error")

**The first question after a while fails, and Ollama's log shows a CUDA error or "llama runner process has terminated", then the next try works.**

Ollama's runner can crash while it loads a large model onto the GPU, especially when another model was just loaded or another program uses the GPU (games, video editing, another AI tool).

- Ask again: the second load usually works. The monthly digest's explanation retries on its own, three times a minute apart, and is sent without the explanation if it still fails.
- Close other programs that use the GPU.
- If it happens every time: update Ollama and your GPU driver, or use a smaller model in `settings.yaml → models`.

## Telegram

**The bot doesn't answer.** Check that `.env` has both `LODESTAR_TELEGRAM_BOT_TOKEN` and `LODESTAR_TELEGRAM_USER_ID`, that the ID is yours (only your messages are read), and that you restarted after editing `.env`. The backend's log shows Telegram errors such as a wrong token.

**"⚠️ Lodestar è rimasto spento più di 24 ore: alcuni messaggi potrebbero essere andati persi."** Telegram keeps unread messages for 24 hours only. Find the messages after your last "📥 Ricevuto" and send them again: see [telegram.md](telegram.md#the-24-hour-limit).

**The bot says "📥 Ricevuto" but no draft arrives.** The model is down or slow: the draft comes when it's back. See "The model doesn't answer" above. ✅/❌ and commands keep answering meanwhile, even while a receipt is being read: they run in their own job. `/annulla` on a message that's being read cancels it, and no draft arrives for it.

## Numbers look wrong

**A balance differs from the bank's.** Use "Verifica saldo" on Movimenti: type the real balance, and Lodestar shows the difference and can add an adjustment line (in `ledger.adjustment_category`, excluded from statistics).

**Spending on Panoramica differs from what you expected.** Panoramica leaves out transfers, categories with `stats: false` (such as investment purchases) and lines marked "Escludi dalle statistiche". Check those first.

**A rule card says "Non verificata".** The rule needs data that isn't there yet (no income last month, no balance yet, before the trajectory's first point); the card says which.

**A price is missing or old.** Prices are fetched once a day; an instrument without a fetched price can be given one by hand on Portafoglio, which wins over a fetched price for that day.

## After an update

**The app stops right after `git pull` and `make dev`.** A new version may require a field it didn't before. The log names it; compare your file with `config.example/` and the page of this manual for that file.
