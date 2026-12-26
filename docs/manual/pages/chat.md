# Chat

Ask anything about your money, your plan, your portfolio, your course material or how to use Lodestar itself, in plain Italian. The [chat agent](../../../CONTEXT.md#plan) reads your data with tools, writes the answer, and code checks it before you see it. Every source it used is cited under the answer.

Everything runs on your PC: the model is `models.chat` on Ollama (`gpt-oss:20b` by default), and no question or answer leaves it.

The page works like a chatbot: conversations on the left (with your course files under them), the open conversation in the middle, and the message box at the bottom. While the sidebar is shown, the conversations and course files sit in it, under "Chat"; when you hide it ("Nascondi menu"), they move into a column of their own beside the conversation. Enter sends and Shift+Enter starts a new line; the arrow button ("Invia") sends too. Your question shows as a bubble on the right; the agent answers next to the star, first with the steps it's taking ("Sto leggendo il registro…", each ticked when done), then with its answer.

## What it can answer

The agent picks its own tools, as many as the question needs, up to `chat_agent.max_tool_calls` (8 by default). It has nine, all read-only:

| Tool | What it reads | Progress line shown while it runs |
|---|---|---|
| `query_ledger` | your [transactions](../../../CONTEXT.md#ledger): totals and rows for a period, category, account or tag, counted as Panoramica counts them. A name close to yours is understood ("ristorante" for "🍝 Ristoranti", "contanti" for "Contanti", "Lisbona" for a trip tag), and a word also finds the category with that name | "Sto leggendo il registro…" |
| `get_rule_status` | each rule's status and numbers, as on Piano | "Sto leggendo lo stato delle regole…" |
| `get_next_p3_order` | the next quarterly P3 order: date, amount, the bond to buy | "Sto calcolando il prossimo ordine P3…" |
| `get_portfolio` | buckets, positions, values and P/L | "Sto leggendo il portafoglio…" |
| `get_planned_expenses` | your planned expenses | "Sto leggendo le spese previste…" |
| `read_plan_section` | a section of your `plan.md` | "Sto leggendo il piano…" |
| `search_instruments` | your instrument policy and known instruments | "Sto cercando tra gli strumenti…" |
| `search_knowledge` | the [knowledge base](../../../CONTEXT.md#knowledge): the closest passages of your course PDFs and notes (5 by default, at most 8) | "Sto cercando nel materiale del corso…" |
| `search_manual` | this manual: the closest passages of its pages (5 by default, at most 8), for questions about the app itself | "Sto cercando nel manuale…" |

So it answers questions like:
- "Quanto ho speso in ristoranti a novembre?" (ledger);
- "Sono in linea con il piano?" (rules);
- "Cosa compro a fine gennaio?" (next P3 order);
- "Cos'è il fondo emergenza secondo il corso?" (course material);
- "Come importo l'estratto conto di Fineco?" or "Perché «Approva tutte» non ha approvato tutto?" (this manual);
- "Posso permettermi il viaggio a Lisbona?" (several tools at once).

It can't change anything: it never writes to the ledger, the configuration or the plan.

## How an answer is checked

Code computes every number; the model only copies numbers into sentences. Before an answer is shown:
- **Every amount and percentage** must appear in a tool result of this question, or of earlier turns of the same conversation still in the model's context. An invented number fails.
- **No market-timing language**: the plan is passive, so an answer that talks about waiting for the market to fall, trends or the right moment fails.

A failed answer gets one rewrite, with the problem pointed out. If the rewrite fails too, the answer is **withheld** and the page says why:

| Reason | Message |
|---|---|
| figures not found in your data | "Non sono riuscito a dare una risposta con cifre verificate. Controlla le schede del Piano qui sotto." |
| market timing | "La risposta parlava di andamenti di mercato, quindi non la mostro: il piano non segue i prezzi. Riprova o controlla le schede del Piano." |
| empty answer | "Non sono riuscito a dare una risposta. Riprova." |
| cut off by the model's context | "La risposta non entra nella memoria del modello. Aumenta il contesto di Ollama (OLLAMA_CONTEXT_LENGTH=16384) e riprova." |

If the agent runs out of tool calls (`chat_agent.max_tool_calls`) or time (`chat_agent.answer_timeout_s`, 180 s by default), it answers with what it has and says so: "Risposta parziale: ho raggiunto il numero massimo di letture." or "Risposta parziale: ho raggiunto il tempo massimo.". A single tool that takes longer than `chat_agent.tool_timeout_s` (15 s) is reported to the model as failed.

If Ollama is off or the model fails, you get "Il modello non risponde: riprova più tardi." or "La chat non è riuscita a rispondere: riprova.". If the connection to the app drops (the backend restarted, the network went away), you get "Connessione persa: riprova." instead.

## Stopping and interrupted answers

- While the agent works, the send arrow becomes a square, **"Interrompi"**. Pressing it stops the answer: the agent stops on the server too, nothing is kept, and the question stays as "Risposta interrotta" with **"Riprova"**, which asks it again.
- Closing the tab or opening another conversation stops the answer the same way.
- Your question is saved before the agent starts. If the app restarts in the middle, or the answer fails, the conversation shows it again as "Risposta interrotta" with "Riprova". Asking a new question replaces it.
- A conversation answers one question at a time. Asking again in one that's still answering, for example from a second tab, gets "Attendi la risposta in corso.". Opened from another tab while it answers, the question shows "Risposta in corso…".

Every answer that used your data or the course ends with the plan's disclaimer (`plan_agent.disclaimer` in `settings.yaml`). An answer about the app alone, from this manual, doesn't: it gives no financial indication.

## While it works

- One line per tool the agent calls appears under "Cosa sto leggendo".
- Then the answer appears as it's written, in grey, under "Sto verificando…" ("Bozza in verifica"). It hasn't been checked yet.
- When the checks pass, the checked answer replaces the draft. If the draft fails or turns into more tool calls, it disappears and the final answer (or the withheld notice) takes its place.

## Citations

Under each answer, "Fonti" lists what it was built from. Only what a tool actually returned in that conversation can be cited.

Answers are formatted (lists, bold, headings, tables, code), and each citation number in the text, such as `[1]`, is shown as a small badge. Links written by the model show as plain text: the citations below the answer are the links.

- **Course passages** ("Materiale del corso") are numbered `[1]`, `[2]` in the text and listed as file, pages and section, e.g. "[1] Dispensa.pdf, pp. 12-13 › Fondo emergenza". Clicking one opens a popover with the passage's text and "Apri il file a pagina 12", which opens the PDF in a new tab at that page (a Markdown note opens as text, with "Apri il file"). Only files in `knowledge/` that the index has read can be opened this way.
- **Manual passages** ("Manuale") are numbered with the course passages and listed as "[2] Manuale · Inbox › «Approva tutte»". Clicking one opens the passage, with "Apri la pagina del manuale": the whole page, as plain text, from the copy your Lodestar ships with, so it always matches your version. When the manual doesn't answer a question about the app, the agent says so instead of guessing.
- **Ledger reads** ("Movimenti letti") show the period read, e.g. "Registro dal 01/10/2026 fino al 31/10/2026 · 35 movimenti", and open Movimenti filtered to that period.
- **Transactions** ("Movimenti citati") show their date and open Movimenti on that day.
- **Rules** ("Regole citate") open Piano and scroll to the rule's card.
- **Plan sections** ("Sezioni del piano citate"), e.g. "Piano §5.2", open the section's text right under the answer.

Answers from conversations created before passage text was stored show only the link, not the text.

## General knowledge

If the agent answers without reading any of your data, the plan, the course or this manual, the answer starts with the label below. That includes a search of the course or the manual that found nothing (for example, the manual in the first seconds after the very first start).

> ℹ️ Risposta di conoscenza generale: non viene dal tuo piano, dal registro, dal materiale del corso né dal manuale.

It comes from the model's own training, so it may be out of date or wrong, and it isn't checked against anything of yours.

**There is no web search** (ADR 0031): no query ever leaves your PC. Questions about today's news, rates or prices get a general-knowledge answer at best. Prices the plan needs already come from the price providers (see [Portafoglio](portafoglio.md)).

## Conversations

Each question goes into a [thread](../../../CONTEXT.md#plan) ("Conversazione"), listed on the left under "Conversazioni", newest first.
- **"Nuova conversazione"** starts an empty one. It's created by its first question, so empty conversations never pile up.
- A conversation is titled by its first question (cut to about 60 characters) until you rename it with the pencil (1–80 characters).
- The bin deletes it, after "Eliminare la conversazione «…»? Domande e risposte andranno perse.". Its questions, answers and step log go with it.
- The open conversation is in the address (`/chat?thread=…`), so reloading or going back keeps it.
- Conversations are stored in `data/lodestar.db`, so they survive restarts and are part of the daily backup.

**Follow-ups work** ("e a ottobre?"): the agent sees the earlier turns. To fit the model's 16k context, the history sent with each question is cut to `chat_agent.history_tokens` (6,000 by default): old tool results go first, then the oldest questions and answers. The question you're asking is never dropped, and the page always shows the whole conversation. A withheld answer leaves nothing behind for later turns.

## Step log ("Dettagli")

Above each answer, "Dettagli" opens a small timeline of what the agent did, one step under the other with an icon, its figures and the time since your question (steps that went wrong are in yellow):
- "Domanda ricevuta";
- each model call: which tools it asked for, or "Modello: scrive la risposta", its time, tokens (input and output) and why it stopped;
- each tool: its name, its arguments, the size of its result in characters, its time, any error;
- the checks: "Verifica superata", or which figures weren't found, or the market-timing words;
- any limit reached and the tools it couldn't run;
- "Risposta mostrata" or "Risposta trattenuta", with the total time.

The log keeps only names, arguments and sizes, never what a tool returned. It's written to `data/logs/chat_agent.jsonl` and nowhere else: LangChain/LangSmith cloud tracing is turned off at startup. Answers given before the step log existed have no "Dettagli". The log isn't trimmed: it grows by a few KB per question and shrinks only when you delete a conversation.

## Course material

Below the conversations, "Materiale del corso" lists what's in `knowledge/`:
- each file with its pages, passages ("passaggi") and the date it was indexed ("indicizzato il …");
- "In attesa: verrà letto entro un'ora" for a new file, "Modificato: verrà riletto entro un'ora" for a changed one;
- problems: "File illeggibile: è danneggiato o non è un PDF valido", "Nessun testo leggibile, nemmeno con l'OCR", or scanned pages that need an OCR model (`models.vision`);
- "Lettura non riuscita: gli altri file sono stati letti", with the error (an OCR timeout, a page that couldn't be rendered) and "Nuovo tentativo dopo il …". A file that fails doesn't hold up the others. It's tried again after 1 hour, then 2, 4, 8… up to once a day, or at once if you change it. A file read before keeps its passages meanwhile. If the model isn't running at all, nothing is counted and the whole run waits for it.

How indexing works:
- Only `.pdf` and `.md` files are read, subfolders included; the folder's `README.md` is skipped.
- Files are split into passages of about 500 tokens by section, keeping their pages, and embedded locally with `models.embed` (`bge-m3`).
- Pages with no text layer (scans) are read by the OCR model. A long scan can take a while the first time; the app stays usable. Each page read is kept, so a scan stopped halfway (the app closed, an error) resumes from where it stopped, and a renamed file isn't read again.
- Indexing runs a minute after startup and then every hour, or at once with `make index-knowledge`. Only new or changed files are read again.
- If Ollama is down, nothing is half-saved: the next run continues.
- This manual is indexed the same way, but at startup rather than a minute later, then hourly; kept apart from your files: a search of the course never returns a manual page, and the other way round. It isn't listed under "Materiale del corso".
- Docker mounts `knowledge/` read-only: Lodestar never writes there.
- If `knowledge/` is missing, or has no files while the index has some (a folder that isn't mounted), the index is kept as it was and the log says so. Removing a single file removes it from the index at the next run.

Put there the course PDFs and your own notes, nothing personal (bank exports, payslips, passwords): see [data and logs](../operations/data-and-logs.md) for where the folder sits.

## Limits

- Answers take a few seconds to a minute on a local GPU (about 6 s per question in the eval).
- The model can still misread a question or pick the wrong period: the citations and "Dettagli" show what it read.
- It answers from what's in Lodestar: a transaction not yet approved (still a draft in the Inbox) isn't in the ledger.
- Suggestions follow the plan's calendar and thresholds only, never prices or news.
- Chat answers are not financial advice: for decisions outside the plan, the disclaimer points you to an independent advisor.
