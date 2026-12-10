# Telegram

With a Telegram bot, you log expenses from your phone in plain Italian, send receipt photos, approve drafts with a tap, and receive the monthly digest and alerts. Lodestar reads the bot from your PC; nothing else is involved.

## Set it up

1. In Telegram, open [@BotFather](https://t.me/BotFather), send `/newbot` and follow the steps. It gives you a **token** like `123456:ABC…`. Keep it secret: anyone with it controls the bot.
2. Get your numeric **user ID**, for example from [@userinfobot](https://t.me/userinfobot).
3. In the project folder, copy the example environment file and fill in both values:

   ```
   cp .env.example .env
   ```

   ```
   LODESTAR_TELEGRAM_BOT_TOKEN=123456:ABC...
   LODESTAR_TELEGRAM_USER_ID=123456789
   ```

   `.env` is git-ignored: it never reaches GitHub.
4. Restart Lodestar (`make dev`), open your bot in Telegram and send `/aiuto`.

Without a token, or without the user ID, the bot is simply off and everything else works. Only messages from your user ID are read; anyone else is ignored.

## What you can send

- **An expense or income in Italian:** "pizza 12 contanti", "cena da Zi Nenè 50€, Marco me ne ha ridati 25", "stipendio 2150". The bot answers "📥 Ricevuto", then sends back the draft with ✅ Approva / ❌ Rifiuta. A tap does the same as approving or rejecting in the Inbox.
- **A correction:** reply to a draft's message ("era contanti", "erano 15"): the new version comes back with the buttons and the old message says it was replaced.
- **A receipt, invoice or bill:** as a photo or a PDF. It's read by the OCR model, then turned into a draft like a message. Any other file gets "📄 Leggo solo foto e PDF di scontrini, fatture e bollette".
- **Commands:**
  - `/viaggio <nome> [anno] [giorni]` opens a trip: new expenses get its tag (14 days if you don't give the days; repeat it to extend);
  - `/fine` closes the trip;
  - `/annulla` cancels your last message or rejects the last draft;
  - `/stato` gives a short summary;
  - `/aiuto` lists all this.

Buttons and commands don't need the model, so they work while Ollama is off; messages wait and are read when it's back.

Drafts you decide in the Inbox are updated in the chat too ("✅ Approvata (dall'app)"), so a draft is never decided twice.

## What Lodestar sends you

- **The monthly digest** on the 1st, or at the first start after it: the plan's numbers, the rules not in order, what's due this month, and a short explanation. With Telegram off it's still built and shown on Piano.
- **Alerts** when something needs you, each event once: see [alerts.md](../reference/alerts.md), and `settings.yaml → alerts` to switch kinds off.

## The 24-hour limit

Lodestar reads the bot every 30 seconds while it runs. Telegram keeps messages the bot hasn't read for **24 hours only**: if your PC is off for longer, messages sent in that time may be lost. When Lodestar starts after more than 24 hours, the bot warns you:

> ⚠️ Lodestar è rimasto spento più di 24 ore: alcuni messaggi potrebbero essere andati persi.

What to do:

1. Scroll your chat with the bot back to the last "📥 Ricevuto".
2. Send again every message after it that didn't get one, or add those expenses on Movimenti.

To avoid it, start the PC (or just Lodestar) at least once a day. A later version adds a small cloud relay that keeps messages while the PC is off.

## Limits

- One user per install: the bot reads only the user ID in `.env`.
- The bot never writes to your ledger on its own: every message becomes a draft you approve.
- Photos are kept, shrunk, in `data/receipts/` so the draft can show them; they are included in backups.
