# Inbox

Everything waiting for your decision. Telegram messages, receipts and bank statements become [drafts](../../../CONTEXT.md#input) here; only your approval turns a draft into [transactions](../../../CONTEXT.md#ledger) in Movimenti. Nothing an AI reads is ever written to the ledger without it.

The menu shows the number of drafts waiting ("N bozze in attesa"). The page refreshes every 30 seconds, every 3 while a category is being suggested.

## A draft

Each card shows:
- the **origin** in quotes: your message, or the bank's description for a statement line, then the source ("Telegram", "Scontrino", "Estratto conto"), when it arrived and "versione N" after a correction or an edit;
- for a receipt, the **photo** ("Apri la foto"; a PDF shows its first page) and "Testo letto dalla foto", what the OCR model read;
- its **lines**: date, amount, accounts ("A → B" for a transfer), category · subcategory and the note. One message can give several lines ("cena 50, Marco me ne ha ridati 25" is an expense and a refund);
- warnings: "Da controllare: …" when something needs your eye, "Possibile duplicato", or a trade proposal.

Actions:
- ✏️ **"Modifica riga"** edits one line with the same form as Movimenti. Saving makes a new version of the draft.
- **"✅ Approva"** writes all its lines to the ledger together, or none if one is invalid. It also teaches the parser: approved lines join the example index, so similar messages get the same category next time.
- **"❌ Rifiuta"** discards it. Nothing is written.

Drafts are listed newest first; drafts from bank statements are grouped by import, after the others.

## Draft statuses

| Stored status | What you see |
|---|---|
| `pending` | the card in the Inbox, waiting for you |
| `approved` | gone from the Inbox; its lines are in Movimenti |
| `rejected` | gone from the Inbox; nothing was written |

A decided draft can't be decided again, from the app or from Telegram. To change an approved line, edit it in Movimenti.

A pending draft can also be in one of these states, shown on its card:

| State | Shown as | What to do |
|---|---|---|
| category being suggested | "Categoria in arrivo…" on a line ("N in categorizzazione" on its import) | wait: the model is suggesting it in the background. Your own edit, if you make one first, wins |
| no category | "Scegli la categoria" | edit the line and pick one |
| to review | "Da controllare: …" with the reasons, one per line (e.g. "Le righe sommano 23,15 €, il documento dice 46,30 €.", "Riga 1: la data 20/12/2026 è nel futuro.", "Il modello non risponde: …") | check the lines, edit if needed, then approve. "Approva tutte" leaves these out |
| [possible duplicate](../../../CONTEXT.md#input) | "Possibile duplicato", hovering shows "Simile ai movimenti n. …" | a line has the same amount, shares an account and is within ±2 days of a line already in the ledger. Approve if it's really new, reject otherwise |
| [trade proposal](../../../CONTEXT.md#input) | "Compravendita titoli non ancora registrata: …" or "Rimborso di un titolo a scadenza: registralo come vendita a 100." | it can't be approved as a plain line: "Registra l'operazione" (or "Registra il rimborso") opens the trade form on Portafoglio, prefilled. Saving the trade approves the draft |

## "Approva tutte"

**"Approva tutte (N)"** approves, without asking, every draft that can go as it is. It leaves out:
- trade proposals ("operazioni da registrare");
- drafts with a line without a category ("senza categoria");
- possible duplicates ("possibili duplicati");
- drafts marked "Da controllare" ("da controllare").

The button at the top does this for the drafts not from a bank import; each bank import has its own button for its drafts. Both say what happened and why the rest stayed: "1 approvata · 3 restano: 1 senza categoria, 1 possibile duplicato, 1 da controllare". The top button sends one request: the backend approves them all, even if you close the tab meanwhile, and a draft it can't approve stays in the Inbox and is counted with the rest.

**When an approval or rejection fails** (the backend restarting, a line no longer valid), the page says "Decisione non salvata: …" with the reason and **"Riprova"**, which sends the same decision again.

**"Rifiuta i duplicati (N)"** rejects every possible duplicate at once, after "Conferma: rifiuta N bozze". It's at the top and on each import.

## From Telegram

Write to your bot in plain Italian: "pizza 12 contanti", "spesa Esselunga 43,20", "stipendio 2150". Setting the bot up is in [Telegram](../operations/telegram.md). Only your own Telegram account is accepted.

- The bot answers "📥 Ricevuto, lo elaboro a breve" and checks for messages every 30 seconds while Lodestar runs.
- The local model reads the message: amount, accounts, category from your list, date words ("ieri", "giovedì"), note. Code turns the date words into a date, counted from when you sent the message.
- The draft comes back as "📝 Bozza #12 (v1)" with one "• € …" line each, any warning in Italian ("⚠️ Riga 1: …", "⚠️ possibile duplicato"), and the buttons ✅ Approva / ❌ Rifiuta.
- **Buttons** do the same as in the Inbox. If the draft has errors: "Questa bozza ha errori: correggila nell'Inbox", and the buttons stay. Decided already: "Bozza già approvata" / "Bozza già rifiutata".
- **[Corrections](../../../CONTEXT.md#input):** reply to the draft's message ("era contanti", "erano 15", "dividi con Marco"). The model reads your reply with the original message and the current lines; the new version comes back with the buttons, and the old message becomes "✏️ Sostituita dalla v2". Replying to a decided draft gets "Bozza #12 già approvata: correggila in Movimenti" or "…già rifiutata: mandala come nuovo messaggio".
  - You can also reply to **your own message** or to the bot's **"📥 Ricevuto"** for it: the correction goes to the draft made from that message.
  - Replying to a digest, an alert or any other bot message that isn't a draft gets "Per correggere una spesa rispondi al messaggio della bozza", and nothing is recorded.
  - If you approve or reject a draft in the Inbox while the model is reading your correction, the bot tells you: "Bozza #12 già approvata…".
- **Old versions:** ✅/❌ on the message of a version that has since been corrected answers "Questa versione è superata: usa il messaggio più recente". The same happens if you press ✅ on the old message right after sending a correction: the corrected version arrives with its own buttons, so you approve what you asked for.
- **Editing a message** in Telegram changes the expense. Not read yet: the edited text is read instead. Already a draft waiting for you: the whole edited text is read again and comes back as the next version, with the buttons. Already approved or rejected: "Bozza #12 già approvata: correggila in Movimenti" or "…già rifiutata: mandala come nuovo messaggio". Editing anything else (a command, a reply that corrected a draft, a receipt's caption after it was read) gets "✏️ Modifica non applicata: rimanda il messaggio, o rispondi alla bozza per correggerla".
- **Stickers, voice notes, videos, GIFs, locations, contacts and polls** get "🤷 Leggo solo testo, foto e PDF: scrivimi la spesa a parole." and nothing else happens.
- **A forwarded message** counts date words ("ieri") from when it was first written, not from when you forwarded it.
- **Groups and channels** are ignored, even when you write there: only your private chat with the bot counts.
- A draft decided or edited in the app is updated in the chat too: "✅ Approvata (dall'app)", "❌ Rifiutata (dall'app)", or the new version.
- Drafts from bank statements are never sent to Telegram.

**If Ollama is off,** buttons and commands still work; messages wait and are read when the model is back.

**A message that keeps failing** never holds up the others. Lodestar tries it 3 times, once a run, and moves on to the next messages in between. After the third failure the bot says "⚠️ Non riesco a leggere questo messaggio: rimandalo o aggiungilo dall'Inbox", and the message appears at the top of the Inbox under **"Messaggi non letti"**, with **Riprova** (read it again, with 3 fresh tries) and **Ignora** (take it off the list). The same goes for a photo Telegram keeps failing to hand over: after 3 tries the bot says "📷 Non riesco a scaricare questa foto da Telegram: rimandala se vuoi registrarla." Waiting because Ollama is off, or because there's no network, never counts as a try.

- A draft Telegram refuses to show 3 times stays in the Inbox only, without a chat message. A draft too long for one Telegram message (4096 characters) is cut with "…"; the whole draft is in the Inbox.
- A command that fails answers "⚠️ Comando non riuscito: riprova tra poco o guarda l'app" and is not tried again. **If Lodestar was off for more than 24 hours,** Telegram may have dropped messages, and the bot warns once: "⚠️ Lodestar è rimasto spento più di 24 ore: alcuni messaggi potrebbero essere andati persi." See [the 24-hour limit](../operations/telegram.md).

### Commands

Commands don't need the model, and count from when you sent them, so a trip opened while the PC was off still tags the right messages.

- `/viaggio <nome> [anno] [giorni]` opens a [trip](../../../CONTEXT.md#ledger): every new draft gets the tag "Vacanza <nome> - <anno>" (the year is the current one unless you give it; a name already starting with "Vacanza" is kept as it is).
  - It lasts 14 days unless you give the days (1–365): "🧳 Viaggio «Vacanza Zante - 2026» attivo fino al …: le nuove spese avranno questo tag. /fine per chiuderlo."
  - Sending the same trip again extends it from today ("…prolungato fino al …"); a different trip closes the current one first.
  - When it expires by itself, the bot says so: "🧳 Viaggio «…» terminato il …. /viaggio per aprirne un altro."
  - Examples: `/viaggio Zante`, `/viaggio Zante 5`, `/viaggio Parigi 2024`. Wrong arguments get the usage line.
- `/fine` closes the trip ("🧳 Viaggio «…» chiuso"), or answers "Nessun viaggio attivo".
- `/annulla` cancels your last message if it hasn't been read yet ("🗑️ Messaggio annullato: «…»"); otherwise it rejects the newest pending draft from Telegram or a receipt ("❌ Bozza #12 rifiutata"); otherwise "Niente da annullare".
- `/stato` shows the plan at a glance, computed by code (so it answers while Ollama is off): the rules not in order (warning or breach), or "Tutte le regole sono in regola ✅"; "Prossimo ordine P3 entro il …"; and the active trip. Rules that can't be checked yet aren't listed. If the plan can't be computed, it says "Stato del piano non disponibile: controlla Piano nell'app." and still shows the trip.
- `/aiuto` (also `/start` and `/help`) lists all this. Any other command: "Comando sconosciuto: /aiuto per la lista".

## Receipts, invoices and bills

Send a photo or a PDF on Telegram (with a caption if you like: "pagato col bancomat, metà a Marco"), or upload in the Inbox with **"Carica scontrino o fattura"**. Several files at once are fine; they're read one at a time, and a failure doesn't stop the others ("in attesa", "in lettura…", "bozza creata", "non letto").

- Accepted: JPEG, PNG, HEIC and PDF, up to 25 MB in the Inbox. Any other file: "Il file non è un'immagine (JPEG, PNG, HEIC) né un PDF." (on Telegram: "📄 Leggo solo foto e PDF di scontrini, fatture e bollette.").
- **The same file twice** in the Inbox is recognised by its content: "Questo scontrino è già in lettura: attendi il risultato." while the first is still being read, "Questo scontrino è già nell'Inbox." once it's a draft, "Questo scontrino è già registrato in Movimenti." once approved. A rejected one can be uploaded again for a fresh read.
- A slow read (a model loading, a long PDF) can take several minutes: the page waits up to 15 minutes. If the app stops in the middle, the photo it saved is removed at the next start, a day later.
- **[Document reading](../../../CONTEXT.md#input):** the OCR model (`models.vision`, `glm-ocr`) transcribes the photo; the parse model copies the merchant, the date (a bill's due date when printed), the total to pay, the payment method when printed, and a few words on what it was for. A PDF with a text layer is read directly; a scanned PDF goes through OCR. Only the first 3 pages are read.
- The reading is written as the message you'd have sent, caption first, and parsed like one: so the caption can change the account or split the bill.
- Code checks that the total is one of the amounts printed and the date isn't in the future. A draft whose lines don't add up to the total, or aren't on the receipt's day, is marked "Da controllare".
- **No total, no draft:** an amount is never guessed. You get "Non riesco a leggere il totale: aggiungi la spesa a mano." (on Telegram "🧾 Non riesco a leggere il totale…").
- With no `models.vision` set: "La lettura degli scontrini non è attiva: imposta models.vision in settings.yaml."
- Dates are counted from the photo's own date when it has one, otherwise from the upload; the trip active then applies.
- The photo (as JPEG) or the PDF is kept in `data/receipts/` with the text read, and backed up. Line items and VAT aren't read.

## Bank statements

**"Importa estratto conto"** reads an XLSX export from your bank into drafts.

1. Choose the **"Conto"** it belongs to, the **"Formato"** ("Riconosci automaticamente" or a saved format) and the **file** (XLSX, up to 10 MB). The file is read and never stored.
2. "Importa". Each movement not already recorded becomes a draft (source `bank_xlsx`), grouped under the import.
3. The model suggests a category for each in the background, from the bank's description, the bank's own category as a hint, and your most similar past lines. Until then the line shows "Categoria in arrivo…". If the model is down, the drafts are marked "Da controllare" and retried every 10 minutes.

**Formats.** Intesa Sanpaolo and Fineco are recognised by their columns. Rows that aren't booked yet are skipped (Intesa: "Contabilizzazione" NO; Fineco: only "Contabilizzato"). For another bank, see "Nuovo formato" below. "Formati salvati" lists yours, to rename or delete.

**"Nuovo formato"** opens when a file isn't recognised. You map the columns once:
- the model guesses them first; the dialog shows the first 8 rows;
- choose "Data", "Descrizione", the amount (one column with a sign, or two columns for money in and out), and optionally "Dettagli", "Categoria della banca" and "Stato" with the values to skip ("Salta le righe con stato:");
- choose how dates (gg/mm/aaaa, mm/gg/aaaa, aaaa-mm-gg) and numbers (1.234,56 or 1,234.56) are written;
- "Anteprima" shows the first 10 movements read; then name it and "Salva e importa". The next file from that bank is recognised automatically.

Code reads every amount; the model only suggests which column is which.

**Already recorded** rows are skipped, not drafted. A row is already recorded when there's a line with the same account, amount and direction within ±2 days: in the ledger ("già nel registro"), in a pending draft ("già in Inbox"), or in a draft from an earlier import that you rejected. So uploading the same file twice adds nothing, and statements that overlap are fine. Rows close to a ledger line but not certain are drafted as possible duplicates.

**Broker statements (Fineco).** A purchase, sale or redemption that no recorded trade accounts for becomes a **trade proposal** (see above); one that matches a trade is skipped ("operazione già registrata"). Coupons, dividends and the stamp duty become ordinary drafts with their category; the tax withheld on a coupon is already in the net amount ("ritenute incluse nell'importo netto").

**The report** ("Estratto conto … importato su …") says how many movements were read, how many were skipped and why (already in the ledger, already in the Inbox, already a trade, not booked yet, zero amount, unreadable date or amount, each "Riga N: …"), and how many drafts are new or to check. When the statement gives a final balance (Fineco), it's shown with **"Verifica saldo"**, which opens the [balance check](movimenti.md) on Movimenti already filled in.

## Limits

- No filters or search in the Inbox: it shows every pending draft.
- The model can pick a wrong category or account: that's why everything is a draft. Corrections and edits teach it.
- Drafts from before 11/12/2026 keep their "Da controllare" reason in English, as it was written.
