# Cutover: from the Google Form to Telegram

A one-time checklist that closes v0.2 (design §11). At the end, Telegram is the only way you log a movement, Lodestar is the only copy of your history, and the Google Sheet and its Form are gone.

It takes one week plus about an hour on day 0 and on the last day. Commands run from the repository root (Git Bash or PowerShell).

> **Before the AWS relay exists, Lodestar must run at least once every 24 hours.** See [The 24-hour limit](#the-24-hour-limit) before you start.

## 0. Before you start

- [ ] Every v0.2 pull request is merged and you are on an up-to-date `main` (`git pull`).
- [ ] `.env` holds your bot token and user ID (copy `.env.example`; see the README, "Telegram bot").
- [ ] `make dev` runs, and <http://127.0.0.1:8080/api/health> shows `"telegram": {"enabled": true, ...}`.
- [ ] Docker Desktop → Settings → General → **Start Docker Desktop when you sign in** is on. Compose restarts Lodestar by itself (`restart: unless-stopped`), so the app is up whenever the PC is on and you are signed in.
- [ ] Ollama starts with Windows (its tray icon is there after a reboot). Without it, messages wait and are parsed when it comes back.
- [ ] Optional: in @BotFather, `/setcommands` → your bot, then paste:

```
viaggio - Apre o prolunga un viaggio: /viaggio <nome> [anno] [giorni]
fine - Chiude il viaggio
annulla - Annulla l'ultimo messaggio o bozza
stato - Riepilogo
aiuto - Elenco comandi
```

## 1. Day 0: freeze the Sheet and re-import it

The Sheet has lines the app does not have yet. The importer runs only into an empty ledger, so you import the whole Sheet again into a fresh database. Whatever exists **only in the app** is not carried over: drafts approved since the first import, balance checks, trips. Real movements among them must be logged again after the import (step 2).

**Freeze.** From now on the Form and the Sheet get nothing new.

- [ ] Log in the Sheet, through the Form as usual, every movement up to today, then stop using the Form.
- [ ] Write down the real balance of every account today (bank apps, wallet). You check against these on the last day.

| Account | Balance | Date |
|---------|---------|------|
|         |         |      |

**Re-import.**

- [ ] Google Sheets → File → Download → Microsoft Excel (.xlsx), into `data/` (git-ignored), for example `data/SituazionePatrimoniale.xlsx`.
- [ ] `make backup`. Keep the printed backup name: it is your way back.
- [ ] `docker compose down`
- [ ] Move the current database aside, so the import starts from an empty ledger. Move `data/lodestar.db` and any `lodestar.db-wal` / `lodestar.db-shm` next to it into a new folder `data/before-reimport/`. Don't delete them until the end of the week.
- [ ] Dry run, then read the report exactly as in [`docs/cutover.md`](cutover.md) step 5:

```bash
make import FILE=data/SituazionePatrimoniale.xlsx ARGS=--dry-run
```

- [ ] Import: `make import FILE=data/SituazionePatrimoniale.xlsx`. It ends with "Imported N rows."
- [ ] `make dev`. The app migrates the new database and rebuilds the parser's example index from the imported rows by itself. Give it a few minutes with Ollama on.
- [ ] Movimenti: the last rows are the Sheet's last rows, and the count matches the Sheet plus the adjustment.

## 2. Days 1–7: Telegram only

- [ ] Re-log through Telegram any real movement that existed only in the old app database (see step 1).
- [ ] Every movement goes to the bot, as soon as it happens: "pizza 12", "benzina 40 ieri", "50 da nonno contanti". The more specific the message, the better the draft.
- [ ] Decide every draft the same day: ✅/❌ in the chat, or in the Inbox. To fix one, reply to it ("era contanti", "categoria Bar") or edit it in the Inbox.
- [ ] Sent something wrong? `/annulla` drops your last message if it is not parsed yet, or rejects the newest draft.
- [ ] Travelling? `/viaggio <nome>` before the first expense and `/fine` when back (it also ends by itself after 14 days, and the bot tells you).
- [ ] Keep a short note of the drafts you had to correct (message → what was wrong). It is the input for tuning the categories later. No amounts needed.
- [ ] Turn the PC on at least once a day (next section).

## The 24-hour limit

Until the AWS relay exists, Lodestar reads Telegram directly from your PC (ADR 0019).

- Telegram keeps a message for the bot **24 hours at most**. If Lodestar does not run for longer, messages older than 24 hours are lost for good.
- When the gap happened, the bot tells you once, when it starts again: "⚠️ Lodestar è rimasto spento più di 24 ore: alcuni messaggi potrebbero essere andati persi."
- **What to do then:** scroll the chat back to before the gap. Every message that got "📥 Ricevuto" arrived; any message without it was lost. Add the lost ones on Movimenti, or simply send them again.
- **Routine that avoids it:** turn the PC on once a day for a few minutes; the app catches up on its own. Travelling without the PC for more than a day: keep sending messages anyway, then resend the ones without "📥 Ricevuto" when you are back.
- The AWS relay, a later phase, keeps messages until the PC is back, for weeks. It costs ≈ €0 but is deployed only with your OK.

## 3. Last day: check

- [ ] Inbox: no pending drafts.
- [ ] Movimenti → **Saldi** → **Verifica saldo** for every account, with today's real balance (bank apps, wallet).
  - Gap 0: done. The re-import plus the week's messages are complete.
  - A gap: find the missing or wrong movement (a lost message, a draft approved with the wrong account) and fix it on Movimenti. Only confirm a "Riallineamento saldo" adjustment if the gap is history you cannot rebuild.
- [ ] Every account checked.
- [ ] `data/backups/` has a backup from today (or run `make backup`).

## 4. Retire the Sheet and the Form

- [ ] Movimenti → **Esporta → Excel** once, and keep it with the downloaded XLSX in `data/` for a month as a safety net.
- [ ] Delete the Google Form (Google Forms → ⋮ → Move to trash), then the Google Sheet. Remove any Form shortcut from your phone.
- [ ] Delete `data/before-reimport/`.
- [ ] After a month without surprises, delete the XLSX files too. From now on the database and its backups are the only copy (ADR 0001).
- [ ] The v0.2 gate is reached: the Form is retired and Telegram is the only manual entry. Close the v0.2 milestone on GitHub.

## If something goes wrong

| What you see | What it means | What to do |
|---|---|---|
| No "📥 Ricevuto" after a message | Lodestar is not running, or Telegram is off | Check <http://127.0.0.1:8080/api/health>; `docker compose ps`; `docker compose logs backend` |
| "📥 Ricevuto" but no draft | Ollama is off or the model is loading | Start Ollama; the message is parsed on the next cycle (30 s) |
| A draft with ⚠️ | The parser was unsure (an amount, a date, a category) | Reply with the correction, or fix it in the Inbox |
| The 24-hour warning | Some messages may be lost | See [The 24-hour limit](#the-24-hour-limit) |
| The re-import report has invalid rows | A Sheet row the importer can't read | Fix the Sheet or `config/`, download again, re-run the dry run |
| The re-import went wrong | | `docker compose down`, put `data/before-reimport/lodestar.db` back in `data/` and start again from step 1 |

Found a bug? Open a `fix/` issue with the step, the command and the message (no real amounts), and finish the cutover after it is merged.
