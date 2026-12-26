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

## Running models on Basalt

[Basalt](https://github.com/jesdga95/basalt) serves a model with an OpenAI-compatible API, like Ollama. Lodestar can send some tasks there and keep the rest on Ollama ([settings.md](../configuration/settings.md#a-model-on-another-server-273)):

- **Pick a port other than 8080:** Lodestar's page is on 8080. Start Basalt with `--port 8081` (or any free port) and write `base_url: "http://127.0.0.1:8081"`.
- **From Docker,** the app reaches your PC as `host.docker.internal`: write `base_url: "http://host.docker.internal:8081"`, and start Basalt listening beyond 127.0.0.1 (see `basalt serve --help`). `LODESTAR_LLM_BASE_URL` only changes the default, so it doesn't move a model that names its own server.
- **Receipts** keep working with `models.vision: glm-ocr` on Ollama: it reads the photo into text, and `models.parse` (on Basalt) picks the fields. Basalt's `--vision` is only needed to point `models.vision` at Basalt itself.
- **Embeddings stay on Ollama** (`models.embed`): Basalt doesn't serve them. Keep Ollama running for them, and don't let it load a chat model on the same GPU.
- Compare before you switch: `make eval` with `--config` pointing at a copy of your settings (see [make-targets.md](make-targets.md)).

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
