# Lodestar — Project Design

2026-10-13 · Luca Bianchi

## 0. Origin and context

**Lodestar started from Luca's brainstorm on 12 October 2026: an expense tracker that is his own rather than generic, built to keep a 25-year-old on his plan to buy a house in 2032.** The design was settled in a question-by-question review on 12–13 October 2026; every decision is recorded in this document and listed in §13.

**The owner.** Luca, 25, Data Engineer in Italy. Net salary about €1,784/month, savings rate about 48% (March–September 2026). Passive long-term investor following Prof. Paolo Coletti's four-pillar method (course notes “Educati e Finanziati”); never trades on market moves. Wants to learn AI engineering by building, some AWS, and how to develop with a coding agent, at near-zero cost. Hardware: a Windows PC with a 16 GB GPU running Ollama (gpt-oss, qwen3:8b and similar).

**The original idea, as proposed, and where each point landed**

| Original request                                                                                                               | Where it lives                                           |
|--------------------------------------------------------------------------------------------------------------------------------|----------------------------------------------------------|
| Runs fully locally, LLMs included (Ollama)                                                                                     | §1, §4, §6                                               |
| Input from the phone via Telegram; the PC downloads new messages when it starts                                                | §7 (local polling in v0.2; AWS relay later, because Telegram keeps updates only 24 h) |
| Replace the Google Sheet, including the investments and portfolio sheets                                                       | §5, F3, F11                                              |
| Italian preferred, English acceptable where models work better; euros                                                          | §9, ADR 0012                                             |
| Free text becomes correctly formatted lines (€50 restaurant, friend returns €25 → two lines)                                   | §6.1                                                     |
| An agent that reasons on the plan: €700/month rule, when to buy a bond, suggestions within usual preferences; no market timing | §6.2, §6.3                                               |
| Several accounts reflected in the data model and UI                                                                            | §5                                                       |
| Coletti material used as knowledge; a chat window over plan, ledger and material                                               | §6.4                                                     |
| Receipts from photos; bank statements to add missing lines                                                                     | F12, F13 (XLSX instead of PDF, by decision)              |
| AI output saved only after a ✅/❌ confirmation                                                                                | F8, ADR 0007                                             |
| Useful dashboards, but simple and usable                                                                                       | §8                                                       |
| Open source and configurable for others                                                                                        | §9                                                       |
| Built mostly by Claude Code, with all the files an AI-driven project needs                                                     | §12, §15                                                 |

**Source material**

- **Financial plan:** finalized 31/10/2026 as `config/plan.md`, the English operational version of `Piano_Finanziario_Luca.md`. The rules in §6.2 cite its sections; where this document and the plan disagree on a figure, the plan wins.

- **Data:** `SituazionePatrimoniale.xlsx`, 7 sheets, ledger rows from 29/11/2025 (282 rows up to 31/08/2026), given one last update right before the import. Imported once in v0.1 (see §5 Initial import); never committed, and no longer needed after the import.

- **Course notes:** Coletti, “Educati e Finanziati”, about 114 pages. Go in `knowledge/`, never committed.

**Luca's buckets (from plan §3–§4, November 2026)**

| Bucket             | Purpose                                        | Where                                                         | Capital  | Monthly                   | Risk  |
|--------------------|------------------------------------------------|---------------------------------------------------------------|----------|---------------------------|-------|
| P1 Liquidità       | Current spending + buffer                      | Intesa Sanpaolo                                               | €3,000   | —                         | 0/10  |
| P2 Fondo emergenza | ≥ 7 months of spending                         | XEON on Fineco (53 units)                                     | ~€7,936  | —                         | 0/10  |
| P3 Casa            | Down payment + costs, end 2032, target €62,000 | 6 Italian and German government bonds on Fineco, 2030–2032    | ~€16,766 | €500, one order a quarter | 2/10  |
| P4 Lungo termine   | 25+ years                                      | VWCE on Fineco (EIMI possible above €10,000, to be confirmed) | ~€4,730  | €400 ETF plan on day 5    | 10/10 |

The €900 monthly contribution leaves Intesa for Fineco by standing transfer on day 2.

## 1. Vision and principles

**Lodestar is a local-first, AI-assisted personal finance tracker that keeps you on your own plan.** You log expenses in plain Italian from Telegram, approve AI-made drafts with one tap, and an agent checks every day's numbers against your written financial plan. Models run on your own GPU through Ollama. The code is open source (AGPL-3.0) and everything personal lives in config.

The name: a lodestar is the star you navigate by. Here the star is the plan (four pillars, house in 2032), and the app's job is to tell you whether you are still on course. It is not there to chase the market.

**The problem it solves.** Today the data lives in a Google Sheet fed by a Google Form, logged on average 6 days late (max 69). The plan lives in a separate markdown file nobody checks against the numbers. Prices come from GOOGLEFINANCE. Nothing tells you when a rule is broken or a bond purchase is due.

**Principles**

1.  **Local first.** Data, LLMs and embeddings run on your PC. The cloud (AWS) will only relay raw messages, and only from a later phase (ADR 0019).

2.  **Human approves, AI drafts.** No AI output is written to the ledger without a click on ✅.

3.  **Code computes, LLM explains.** Every number the agent quotes comes from deterministic code (SQL, the rules engine). The LLM picks categories, extracts fields and writes explanations.

4.  **Simple beats complete.** Six pages, no more. A new feature must fit into one of them or wait.

5.  **Passive investor by design.** The agent never suggests buying or selling because the market moved. It only acts on the plan's calendar, thresholds and your written instrument policy.

6.  **One source of truth.** After the import, the app is the only ledger. No parallel sheets, no `_v2` files.

7.  **Personal, but generic.** Your pillars, accounts, categories and rules are config. Another user swaps the config and gets their own Lodestar.

8.  **Measured AI.** Every prompt or model change runs against an eval set built from real data. Models are chosen by score, not by feel.

## 2. Feature scope

**Every capability requested in the brainstorm is covered, plus three that the review surfaced** (repo setup, planned expenses, proactive notifications).

| \#  | Feature                      | What it does                                                                                                          | Phase                     |
|-----|------------------------------|-----------------------------------------------------------------------------------------------------------------------|---------------------------|
| F1  | Repo and agent setup         | `CLAUDE.md`, `CONTEXT.md`, ADRs, CI, eval harness, config skeleton                                                    | v0.0                      |
| F2  | Multi-account ledger         | One flat transactions table; Intesa, Fineco, Contanti, Revolut, Poste, etc. as configured accounts                    | v0.1                      |
| F3  | Spreadsheet import           | One-time import of all 7 sheets (282 rows, trades, watchlist, planned expenses) + the 01/03/2026 adjustment; flat CSV also accepted | v0.1                      |
| F4  | Manual entry and editing     | Add, edit, delete lines in the web app                                                                                | v0.1                      |
| F5  | Balance check                | Enter a real account balance, see the gap, confirm an adjustment line                                                 | v0.1                      |
| F6  | Telegram input               | Text, photos, files sent to the bot reach the PC; later queued in an AWS relay while the PC is off                   | v0.2 (local) · later (relay) |
| F7  | Natural-language parsing     | “Ristorante X 50€, l’amico me ne ha ridati 25” → two draft lines in the ledger format                                 | v0.2                      |
| F8  | Draft approval               | Drafts in the web Inbox (required) and as Telegram ✅/❌ messages, corrected by replying (optional); editable in both | v0.2                      |
| F9  | Trip mode                    | `/viaggio Zante` tags new lines until `/fine` or auto-expiry; tag removable per draft                                 | v0.2                      |
| F10 | Dashboards                   | Monthly spend, savings rate, net worth over time, by category, account and tag                                        | v0.3                      |
| F11 | Portfolio                    | Trades, positions, prices (yfinance + MOT scraper + manual), buckets vs target                                        | v0.3                      |
| F12 | Bank XLSX import             | Import Intesa/Fineco XLSX exports, other banks mapped once (#144); de-duplicate against the ledger; unsure matches become drafts | v0.4                      |
| F13 | Receipt photos               | An OCR model reads a receipt, the parse model picks its fields, and it becomes a draft (ADR 0027); invoices and bills too, also as PDFs (ADR 0029) | v0.4                      |
| F14 | Rules engine                 | `rules.yaml` checked by code: €700 discretionary cap, valve, P1 range, contributions, P3 orders and maturities, trajectory | v0.5                      |
| F15 | Rules form                   | “Regole” form on the Piano page writes `rules.yaml`                                                                   | v0.5                      |
| F16 | Planned expenses             | Car €10,000, phone €300 and future ones, with expected date and status                                                | v0.5                      |
| F17 | Plan agent                   | Explains rule status, says when a bond order is due and which bond the plan's alternation rule picks (ADR 0016)       | v0.5                      |
| F18 | Notifications                | Monthly digest (required) + event alerts (optional) on Telegram                                                       | v0.5                      |
| F19 | Knowledge base (RAG)         | Coletti material (~114 pages) indexed locally, cited in answers                                                       | v0.6                      |
| F20 | Chat                         | One chat over ledger, portfolio, rules, plan and knowledge base                                                       | v0.6                      |
| F21 | Backups                      | Daily catch-up backup to a local folder; off-site copy is an open point                                              | v0.1                      |
| F22 | Export                       | Ledger to XLSX/CSV at any time                                                                                        | v0.1                      |

## 3. Non-goals

**What Lodestar will deliberately not do, so scope stays honest.**

- **No trading signals.** No buy/sell suggestions based on price moves, momentum or news.

- **No bank connections** (PSD2/open banking). Data enters via Telegram, the web app and XLSX exports only.

- **No PDF bank statements** for now. XLSX only.

- **No multi-user, no login.** One person per install, localhost only.

- **No public web exposure.** The phone talks to Telegram, never to the PC.

- **No multi-currency.** EUR everywhere.

- **No per-category budgets** beyond the rules in `rules.yaml`.

- **No automatic writes.** Nothing the AI produces reaches the ledger without approval.

- **No redistribution of course material.** The Coletti documents stay on each user's disk.

- **No pension fund tracking.** The Cometa supplementary pension is outside the four pillars and is never tracked, valued or asked about (ADR 0017).

## 4. Architecture

**Three places, one direction of trust: the phone sends, AWS only queues and stores ciphertext, and everything that reads or reasons about your money runs on your PC.**

![Architecture: phone, AWS relay, local PC](img/architecture.png)

The PC pulls from Telegram (v0.2) or the relay (later phase); nothing on the internet can reach the PC. Price providers (yfinance, Borsa Italiana/MOT) are called by the jobs service and are the only other outbound traffic.

**Main flows**

1.  **Log an expense:** phone → Telegram (relay queue, later phase) → poller → LangGraph parser (Ollama) → draft in SQLite → Inbox + Telegram message → you approve → ledger line.

2.  **Monthly check:** scheduler (at startup and hourly, once per month) → rules engine and calendar compute the digest → plan agent adds a short explanation → stored → Telegram → shown on Piano.

3.  **Ask a question:** React chat → FastAPI → LangGraph agent with tools (ledger queries, rules, portfolio, knowledge search) → cited answer.

4.  **Bank reconciliation:** upload XLSX in the Inbox and pick the account → format recognised from the header (Intesa Sanpaolo, Fineco, then the formats the user saved), or the one the user chose; a file no format reads opens “Nuovo formato”, where the user maps its columns once with the local LLM's guess (#144) → rows read through its column map (ADR 0024), exact to the cent; not-yet-booked rows skipped; investment movements (Fineco: purchases and sales, coupons and their withholding, redemptions, dividends, the securities account's stamp duty) handled apart (#139, ADR 0026): a purchase, sale or redemption a recorded trade already moved is skipped (“operazioni già registrate”), else it becomes a trade proposal recorded with the prefilled trade form; a coupon or dividend and its withholding become one net income line, checked against the bond calendar; the stamp duty and a lone withholding become expenses → de-duplication (#135): a movement is skipped when exactly one ledger line has its account, amount and direction within ±2 days and no other movement of the file took it, or else when a pending draft (any source) or a rejected imported draft does; each recorded line absorbs one movement at most → one draft per remaining movement, tied to its import (those still near a ledger line are flagged “possibile duplicato”) → a report: read, già nel registro, già in Inbox, operazioni già registrate, ritenute incluse nell’importo netto (so the counts add up to the rows read), new drafts and how many to check, rows the bank couldn't give, and the final balance when the bank states one (Fineco's “Saldo Finale” at the period's end), with a “Verifica saldo” link that opens the account's balance check in Movimenti filled in, for the user to confirm → each new draft's category suggested in the background by the local LLM (§6.1, ADR 0025), filling in the Inbox line by line.

5.  **Backup:** daily catch-up SQLite snapshot → local folder.

## 5. Data model

**The ledger keeps the sheet's simplicity: one flat line per money movement, and the direction comes from the accounts.** Only `from_account` set = expense; only `to_account` set = income or refund; both set = transfer. A refund is just an income line in the same category, as today.

Field usage measured on the current sheet (282 rows, 29/11/2025 – 31/08/2026) decided what stays:

| Sheet column                        | Filled | Lodestar field                             |
|-------------------------------------|--------|--------------------------------------------|
| Data, Categoria, Importo            | 100%   | `date`, `category`, `amount` (always \> 0) |
| Sottocategoria (21 columns)         | 85%    | `subcategory` (one column)                 |
| Da                                  | 85%    | `from_account`                             |
| Note                                | 67%    | `note`                                     |
| A                                   | 17%    | `to_account`                               |
| Tag                                 | 15%    | `tag`                                      |
| Tracciamento in Entrate/Uscite = No | 3 rows | `exclude_from_stats`                       |
| Informazioni cronologiche           | 100%   | `created_at`                               |
| Importo per pivot E/U               | 96%    | dropped: derived from accounts             |

**Tables**

| Table              | Key fields                                                                                                           | Notes                                                                             |
|--------------------|----------------------------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------|
| `transactions`     | id, date, amount, from_account, to_account, category, subcategory, note, tag, exclude_from_stats, source, created_at, updated_at | `source` = manual · telegram · receipt · bank_xlsx · import · adjustment; a line counts in income and expense figures unless it is `exclude_from_stats` or its category has `stats: false` in `categories.yaml` (investment purchases: buying an ETF is not spending); `updated_at` = `created_at` at creation (the Form timestamp for imported rows), then the time of the last edit by hand, so “ever edited” is `updated_at > created_at`; stored only, not shown or exported; never empty (the app sets it on every write; the SQLite column is left nullable to avoid rebuilding the table) |
| `drafts`           | id, status, version, source, origin text, inbound message, confidence, created_at, decided_at, proposal, photo_file, photo_text | status = pending · approved · rejected; approval copies the current version's lines into `transactions`; the possible-duplicate hint is computed on read (same amount, shared account, ±2 days); `proposal` (JSON, #139): the trade a broker's movement proposes (kind trade · redemption, side, instrument, quantity, price), approved only by recording the trade (ADR 0026); `photo_file` and `photo_text` (#142): a receipt draft's photo under `data/receipts/` and what the OCR model read from it, from Telegram or an Inbox upload |
| `draft_versions`   | draft_id, version, lines (JSON, amounts as strings), author (ai · user), created_at                                  | Every edit or Telegram correction adds a version; old versions are kept |
| `bank_formats`     | id, label, header (JSON), columns (JSON), created_at                                                                 | Bank formats the user mapped (#144): the header that recognises them and which column holds what; label unique; imports keep the format's name (`saved-<id>`) |
| `trips`            | id, tag, started_at, expires_at, ended_at, announced_at                                                                         | Trip mode (§7): a message gets the tag of the trip active when it was sent |
| `inbound_messages` | id, telegram_update_id, kind (text/photo/document/callback), chat and message id, text, file id, file_path, sent_at, received_at, processed_at, raw JSON | Raw updates from the local poller (v0.2) or the relay (later); idempotent on `telegram_update_id`; `app_state` keeps the last poll time; `file_path` names a receipt photo kept under `data/receipts/` (#141: upright, shrunk to 1600 px, JPEG; the photo or image file itself, not Telegram's copy, which expires) |
| `trades`           | id, date, instrument_id, side, quantity, price, accrued_interest, fees, taxes, account, transaction_id, fees_transaction_id, taxes_transaction_id | Bonds: quantity = nominal, price in % of nominal, value = nominal × price ÷ 100. ETFs: units and € price. Each trade creates its linked cash line (clean value + accrued interest, excluded from stats); fees and stamp duty, and the taxes withheld on a sale, are separate expense lines that count as spending (categories in `settings.yaml → portfolio.trade_cash`, `trade_fees`, `trade_taxes`). The trade owns these lines (ADR 0023): Movimenti shows them read-only, and editing or deleting the trade rewrites or deletes them; a sell can never exceed what is held |
| `instruments`      | id, ticker, isin, name, asset_class, tax_rate, price_provider, price_symbol, bucket, maturity, coupon_kind, coupon_rate, coupon_dates, coupon_steps | ISIN unique, check digit validated; ISIN and asset class fixed once added. Price provider = yfinance (with `price_symbol`, e.g. VWCE.DE) · borsa_italiana (ISIN; Tradegate dropped by the user on 29/11/2026) · manual (default, also for imported instruments). Asset class: equity ETF, money-market ETF, govt bond; tax 12.5% (govt bonds) or 26% (ETFs), derived from the asset class; maturity required for bonds; coupon kind (#111): fixed (coupon rate as a yearly fraction, and coupon dates as MM-DD), zero (no rate, dates or steps) or step_up (coupon dates plus at least two steps of start date and yearly rate; the coupon on a step's date pays the previous rate), or empty while the bond is to complete; bond maturity and coupons drive the calendar alerts. Coupons and redemptions are incomes to Fineco, excluded from stats |
| `prices`           | instrument_id, date, price, source                                                                                   | One per instrument per day; ETFs € per unit, bonds % of nominal. Catch-up job at startup and hourly (like backups): an instrument whose newest price is over a day old is fetched from the day after it; the first fetch fills history from the first trade (30 days for watchlist instruments); each instrument is asked once a day at most (a failed attempt is retried next cycle). Bond pages show their latest price only, so bond history starts at the first fetch, and a bond is asked once more after the close (17:45 Rome) so the day keeps its closing last trade. yfinance accepts EUR quotes only. A manual price for a day is never overwritten by a fetched one; a price over 7 days old is shown as not up to date |
| `buckets`          | defined in config                                                                                                    | Your 4 pillars: name, purpose, risk, target, monthly contribution, horizon        |
| `planned_expenses` | id, name, amount, expected_date (nullable), status, note                                                             | From the “Spese di Emergenza” sheet; status = planned · done · cancelled, never deleted (a cancelled one keeps its history); `/api/planned-expenses` lists them planned by date, then undated, done, cancelled, each with `due_soon` (still planned and dated within 60 days, or overdue) computed in code; `make import-planned FILE=…` loads a CSV once (#167) |
| `balance_checks`   | id, account, date, real_balance, computed_balance, adjustment_transaction_id                                         | Reconciliation history                                                            |
| `knowledge_files`, `knowledge_chunks`, `knowledge_ocr_pages` | file: path, sha256, embedding model, pages, unread scanned pages, chunks, error, indexed_at, failure, attempts, retry_at · chunk: path, ordinal, section, page_from, page_to, text, embedding · OCR page: file sha256, page, text | RAG index of `knowledge/` (sqlite-vec, #185); rebuilt from the files at will. OCR pages cache scanned pages by content so a scan resumes (#260) |
| `idempotency_keys` | route, key, response (JSON), created_at | The first answer to a save sent with an `Idempotency-Key` (#261); kept 24 hours |

**Accounts and categories** are config, not tables: each account has a name, type (cash, bank, broker, postal), bucket and an `is_default` flag; categories keep the emoji names and subcategory lists from the sheet (`🍸 Cibo fuori / Bevute` → Bar, Pub, Pizzeria…).

**Starting values from the sheet.** Accounts: Intesa Sanpaolo (default), Fineco, Contanti, Poste Italiane, Revolut, Trade Republic (Unicredit appears only in the older “LOG EU” sheet). Categories: 💼 Stipendio, 🛒 Supermercato, 🍸 Cibo fuori / Bevute, 🚙 Auto, 🎾 Sport, 🏠 Casa, 🏠 Affitto, 👕 Abbigliamento, 🔁 Abbonamenti, 🎉 Divertimento, 📈 Investimenti, 🎁 Regali, ✈️ Viaggi, 💇 Cura / Benessere, 🚊 Trasporto pubblico, ⚕️ Salute, 🎭 Cultura, 💻 Tecnologia, 📦 Amazon, 📦 Altro. The importer keeps each row's original category and subcategory; rows with both accounts set are transfers and drop out of income/expense stats automatically.

**Initial import (one-time).** The ledger is seeded once from a file, through one loader per format, both producing the same rows with `source = import`:

- **XLSX loader:** the 7-sheet spreadsheet, mapped as below.

- **CSV loader:** a flat ledger with one row per transaction and the `transactions` columns (date, amount, from_account, to_account, category, subcategory, note, tag, exclude_from_stats), the same layout as the Movimenti CSV export. Used for the fake ledger in `config.example/` and by anyone not coming from the Sheet.

Once the import is committed, the database is the only copy that matters (ADR 0001): Lodestar never reads the file again, and the user may delete it. The import runs into an empty ledger only; a second run is refused.

**XLSX import mapping.**

- “Log Entrate_Uscite” → `transactions`, keeping the form timestamp as `created_at`. The older “LOG EU” and “DA COPIARE” are example sheets and are not read.

- “Log Transazioni” → `trades` + `instruments`: XEON (53 @ 149.7419 on 29/07/2026), the 6 government bonds of 29/10/2026 (Sheet quantity = nominal ÷ 100, converted back to nominal) and VWCE; tickers with no trade become watchlist instruments. The sheet's “Asset” label maps to an asset class and bucket through `settings.yaml → initial_import.asset_classes`; positions without an ISIN or with an unmapped label (crypto) are skipped and listed in the report. Trades settle on `portfolio.trade_account` (Fineco). Each imported trade owns its lines (ADR 0023): the Sheet line leaving (buy) or entering (sell) that account on the trade's day, the largest one when several trades share it, is replaced by its trades' lines, and what it held beyond them becomes a difference line in the adjustment category, excluded from stats, so no balance moves; a trade with no such line gets its lines and is listed in the report.

- “Patrimonio”, “EU”, “Dati e Calcoli” → not imported: they are computed views that Lodestar recomputes. Tag list and asset-class list seed the config.

- “Spese di Emergenza” → `planned_expenses`.

- Adds the 01/03/2026 “Riallineamento saldi” adjustment the plan requires (€7,747.57), configured in `settings.yaml → initial_import.adjustment`. The balance check per account against the Sheet's last balances is done by hand at cutover, with Verifica saldo.

**Bank exports (v0.4).** Each format is a column map read by code (ADR 0024, `domain/bank_formats.py`); a statement upload creates a `bank_imports` row (account, format, file name, rows read, rows skipped with their reason; the file is not kept) and one draft per movement with `drafts.bank_import_id`. Structure checked with `make inspect-xlsx FILE=…`, which prints sheets, header and column types but never a value; the synthetic samples in `config.example/bank/` (`make bank-samples`) copy each layout for the demo and the tests, plus a third bank with no built-in map (`altra_banca_statement.xlsx`: ISO dates and point-decimal amounts as text, a State column, a running balance).

- **New formats (#144).** A file no built-in or saved map recognises opens “Nuovo formato” in the Inbox: its first sheet with a header, the column names and kinds, its first 8 rows and the values of text columns with at most 8 different ones (the user's own file, shown only to them and to the local model, never stored). The local LLM pre-fills the choices once per file (§6.1); the user picks, per column: date, amount (one signed column, or money in and money out), description, optionally details, the bank's category and a status column with the values to skip, and confirms the date format of dates written as text (dd/mm/yyyy, mm/dd/yyyy, yyyy-mm-dd; a time after the date is ignored) and the number format of amounts written as text (1.234,56 or 1,234.56; date and number cells need neither). A preview reads the file with the same `read_statement` as every import and shows the first 10 movements (date, amount with direction, note) and the rows skipped; columns that leave most rows without a readable date or amount, or read nothing, are refused with the reason. Saved under a name (`bank_formats`), the format is recognised by its exact header after the built-in ones, and the file is imported with it. At upload the user may also choose a format, which then reads any file whose header has its columns (the bank added one); saved formats are renamed or deleted in the same dialog, and past imports keep their drafts and report. A saved format reads plain movements only: investment movements (ADR 0026) and a final balance in the preamble need a built-in map.

- **Intesa Sanpaolo, “Lista operazioni”** (`.xlsx`): one sheet, “Lista Operazione”; 18 preamble rows (account and card, filters, “I movimenti selezionati sono: N”, “Data inizio/fine periodo” as dd/mm/yyyy text); the header on row 19; then one row per movement, newest first, then empty rows. Columns: Data (a date), Operazione (short description, e.g. the merchant), Dettagli (long text: card, time, IBAN, transaction codes), Conto o carta, Contabilizzazione (SI = booked, NO = still pending, its amount or date may change), Categoria (the bank's own category; the header is written “Categoria ” with a trailing space), Valuta (EUR), Importo (a signed number: negative = money out of the account, positive = into it).

- **Fineco, “Movimenti”** (`.xlsx`): one sheet, “Movimenti”; 12 preamble rows (account, holder, “Periodo Dal: … Al: …”, “Saldo Finale: 1.234,56”, notes, “Risultati Ricerca”); the header on row 13; then one row per movement, newest first. Columns: Data_Operazione (a date; for trades the settlement day, e.g. two working days after the order), Data_Valuta (a date), Entrate (a positive number, or empty), Uscite (a negative number, or empty), Descrizione (the kind: Bonifico Istantaneo, Compravendita Titoli, Stacco Cedole Italia/Estero, Ritenuta su Cedole, Imposta bollo dossier titoli / conto corrente, …), Descrizione_Completa (long text: for securities the bond or ETF and its quantity or nominal, e.g. “Ced.su 4.000,000 BTP-15NV32 3,25%”, never the price), Stato (Contabilizzato). Investment movements share the list with ordinary ones (ADR 0026 decides how each is drafted, #139); a coupon and its withholding are two rows. Read by the `FINECO` map (#138): date Data_Operazione, money in Entrate and out Uscite, note Descrizione, details Descrizione_Completa; only rows with Stato “Contabilizzato”; a Descrizione starting with “Compravendita Titoli”, “Stacco Cedole”, “Ritenuta su Cedole”, “Imposta bollo dossier titoli”, “Rimborso Titoli”, “Dividendi” or “Ritenuta su Dividendi” is read as an investment movement, handled by ADR 0026 (#139): matched to a recorded trade, proposed as a trade, or drafted as a net coupon or dividend (category `portfolio.trade_coupons`, optional), the securities account's stamp duty (`portfolio.trade_fees`) or a lone withholding (`portfolio.trade_taxes`). The current account's own stamp duty (“Imposta bollo conto corrente”) is a bank cost and is drafted like any fee (user's decision, 04/12/2026). The final balance (“Saldo Finale”, with the period's “Al:” date) is shown in the import report and offered as a balance check.

## 6. AI design

**All AI runs locally through an OpenAI-compatible API (Ollama by default) and is orchestrated with LangGraph.** Each task has its own model in config, so it can be swapped without code changes and compared on the eval set. Each model may also name its own server and reasoning effort (ADR 0037, #273): `models.<task>` is a name (on `llm.base_url`) or `{name, base_url, reasoning_effort}`; `reasoning_effort` is sent only when set. For example chat and parsing on Basalt, OCR and embeddings on Ollama (Basalt has no embeddings). `/api/health → llm.endpoints` checks each distinct server and lists the tasks on it; the sidebar names a server that is down. A down server holds only the work that needs it: the Telegram loop's "model unreachable" wait (#252) comes from the call that failed.

| Task                              | Default model               | Notes                               |
|-----------------------------------|-----------------------------|-------------------------------------|
| Message parsing, plan agent, chat | `gpt-oss:20b`               | Chosen in v0.2 (ADR 0020)           |
| Receipt photos                    | `glm-ocr` + the parse model | Two steps, chosen in v0.4 (ADR 0027) |
| New bank format's columns         | the parse model             | One guess per file (#144)           |
| Embeddings                        | `bge-m3`                    | Multilingual, good on Italian       |

Only one model fits in 16 GB VRAM at a time; Ollama swaps them. Batch jobs (XLSX import, RAG indexing) run one model at a time.

### 6.1 Parsing pipeline (v0.2)

A LangGraph graph turns one inbound message into one draft:

1.  **Load context:** today's date, accounts, categories with subcategories, active trip tag, default account (Intesa Sanpaolo; Contanti when the message says “contanti” or similar).

2.  **Retrieve examples:** the 5 most similar past transactions (embedding search over notes and descriptions) as few-shot examples, so “Zi nenè” maps to Pizzeria. The **example index** (`transaction_embeddings`) stores one `bge-m3` vector per transaction with a note, tagged with the embedding model; search is an exact cosine scan with `sqlite-vec`, and near-identical notes with the same category are shown once. It learns from corrections: approval indexes the final (edited) lines, category and accounts are read live from the ledger so later edits count at once, and a later edit of a note re-embeds it. It is backfilled at startup and after each poll. The search uses only what was bought: amounts, currency, date words and account words are removed first (“benzina 20,13” searches “benzina”, “colazione 3 contanti” searches “colazione”), and notes without letters (“32.99”) are never indexed. If the embedder is down, parsing goes on without examples.

3.  **Extract:** structured output into a Pydantic schema `list[ProposedLine]` (date, amount, from/to account, category, subcategory, note, tag). Category must come from the configured list.

4.  **Validate in code:** amount \> 0 and written in the message (the user always types each line's amount, so any other number was made up), known account and category, date not in the future; one retry with the validation errors fed back.

5.  **Create draft** and notify (web Inbox + Telegram).

6.  **Corrections:** a reply to the draft in Telegram (“no, era contanti”) or an edit in the web app produces a new draft version. Telegram replies go back through the same graph (prompt `correct_message.md`) given the original message, the current lines as JSON and the correction; the model changes only what the correction asks. Each version remembers the Telegram message it was sent in, so a reply to any of them finds the draft. Date words count from the original message's send day, and an amount passes validation when it is written in the message or the correction, or is already in the draft. A correction that still fails validation becomes a version with a review note, like a new draft.

**Subcategory rule (user's decision, 14/11/2026).** When nothing more specific fits, the subcategory is “Altro” if the category allows it (it lists “Altro”, or lists no subcategories at all); a category with an explicit list without “Altro” stays empty. The prompt lists, per category, the subcategories the user has used (most used first, read from the ledger at each run) followed by the configured ones, so the model picks the user's own names.

**Amazon rule (user's decision, 14/11/2026).** When the catalog has an Amazon category, anything bought on Amazon goes there whatever the item; subscriptions such as Amazon Prime keep their subscription category. Code applies it after extraction, to examples shown to the model and to expected lines in the eval. Past rows with an empty subcategory can be cleaned up in Movimenti.

**Incoming money.** The prompt knows the user's words: “ritorno …”, “storno …”, “rimborso …” and “da <persona>” mean money received; “reso a <persona>” means the user paid someone back.

**Dates are computed in code (ADR 0021).**
- The LLM only copies the date words verbatim into `date_text`.
- A `resolve_dates` step between extract and validate turns them into a date with `domain/dates.py`, relative to the message's send day in Europe/Rome, not the time it was processed.
- No words means today.
- Supported: “oggi”, “ieri”, “l'altro ieri”, “N giorni fa”, weekdays (“giovedì”, “venerdì scorso”), “il 3”, “il 2 novembre”, “2/11”, “2/11/2026”, with an optional preposition (“del 30 ottobre”) and an optional matching weekday (“giovedì 12”).
- Without a year, the date is the most recent one not after the send day.
- Anything else (“la settimana scorsa”, a weekday that contradicts the day number) is not guessed: the line gets today's date as a placeholder and the draft a review note. It is not retried.
- The parser stays a fixed workflow, not an agent: every message needs the same steps.

**Imported bank lines (v0.4, #137, ADR 0025).** Amounts, dates and accounts of an imported movement are read by code (ADR 0024); the model only suggests its category.
- Each new draft from an import is queued; the upload's report comes back at once. A background job (right after the upload, then every 10 minutes) works through the queue: first the examples of every waiting line with the embedder, then one chat-model call per line (`models.parse`, prompt `suggest_category.md`), so drafts fill in one by one. The Inbox shows “Categoria in arrivo…” on a waiting line and “N in categorizzazione” on its import, and refreshes every few seconds meanwhile.
- The model is given the bank's description and details, the bank's own category as a hint (Intesa's “Categoria”, e.g. “Ristoranti e bar”), the amount and direction, the configured categories with the user's subcategory names, and the 5 most similar past lines from the example index. The search uses what the line was for: the merchant of a card payment, without the card preamble, card digits, times and references; for a generic operation (“Pagamento Effettuato Su Pos Estero”, “Bonifico …”, “Addebito Diretto Sdd”) the details instead.
- Validated in code like the parser: the category must be configured and the subcategory allowed, with the subcategory rule below; one retry with the errors. After two invalid answers, or when the model says nothing fits, the category stays empty with a review note; a category is never invented.
- **Fuel rule (user's decision, 04/12/2026).** “Distributore”, “Stazione di servizio” or a fuel brand (Eni, Q8, IP, …) is a filling station, not a vending machine: the prompt tells the model to pick the user's fuel category and subcategory whatever the bank's category says, since most of the user's past fuel lines have no note for the examples to find.
- The suggestion is a new AI version of the draft, applied only if the draft is still pending and unchanged: an edit or decision by the user first wins.
- With the model off, the import still works: waiting lines keep an empty category with the note “the language model did not answer…”, stay queued, and are filled in by the next run once it is back (user's decision, 03/12/2026).

**New bank formats (v0.4, #144, ADR 0024).** When the user maps a bank Lodestar doesn't know, the parse model (`models.parse`, prompt `guess_columns.md`, graph `ai/graphs/guess_columns.py`) gets the column names and kinds (date cell, number cell, text), the first 5 rows and the values of the columns with few of them, and answers which column is the date, the description, the amount (or money in and out), details, the bank's category, the status column and its values that mean not booked, and the date and number formats of text. It names columns only: code reads every amount and date. Validated in code: every name is a column of the file, one amount column or both in and out, the date not an amount column, skip values among the status column's values; one retry with the errors. A guess still invalid, or a model that doesn't answer, leaves the form empty and the dialog says why. One call per file, never per row. Checked once with `gpt-oss:20b` on the three synthetic layouts (06/12/2026): all three valid at the first attempt in 3–10 s; Intesa's guess reads exactly the built-in map's lines; the third bank's skips PENDING and REVERTED and leaves the balance column alone.

**Receipt photos (v0.4, #140, ADR 0027).** Two steps, one model at a time: the OCR model (`models.vision`, `glm-ocr`) transcribes the photo, first turned upright (the phone's EXIF orientation) and shrunk to 1600 px on its longest side, since GLM-OCR reads only the top of a full-size phone photo; the parse model (`models.parse`, prompt `read_receipt.md`) copies the merchant (without the legal form), the date as printed, the total as printed and the payment (card or cash, only when the receipt says) into `ReceiptReading`, plus `purpose`: what was bought or paid for, in at most six words from the items or the description (#156, ADR 0028; prompt v2 is written for receipts, invoices and bills). Code turns them into values (`domain/receipts.py`): the total must be an exact positive amount and one of the amounts printed; the date, without its time, is resolved against the day the photo was sent and never lies in the future. One retry with the errors; a field still invalid, or a missing merchant, stays empty with a review note. A photo with no text never reaches the parse model. Line items and VAT are not read. The reading becomes a draft in #141 (Telegram) and #142 (Inbox).

**Receipt drafts (#141).** A photo sent to the bot (or an image sent as a file) is read as above, then written as the message the user would have sent, the caption first and the purpose after the merchant: “cena con Marco. Scontrino Space-Smash (hamburger, birre): 46,30 del 05/12/2026, pagato con carta”; the purpose is what tells the category when the shop's name doesn't (ADR 0028). That text goes through the parse graph unchanged (same prompt, few-shot examples, trip tag), so the account follows the usual rule: the default account for a card or no payment printed, Contanti for cash, another account when the caption names it. The draft has `source = receipt` and the generated text as `origin_text`; code adds a review note when its lines don't add up to the receipt's total or fall on another day than the printed one. A photo whose total can't be read gets a reply (“🧾 Non riesco a leggere il totale…”) and no draft: an amount is never guessed. Without `models.vision` the bot says so. A model that is down leaves the photo pending, as for text. Receipt drafts go back to the chat with ✅/❌ and are corrected by reply like any Telegram draft; the Inbox card shows the photo (`GET /api/drafts/{id}/photo`) and, folded, the text the OCR model read from it (`drafts.photo_text`, #156).

**Receipt uploads (#142).** “Carica scontrino” in the Inbox takes one or more photos taken earlier (JPEG, PNG, WebP, HEIC), sent one at a time to `POST /api/receipts`, which reads each while the request waits, through the same path as a Telegram photo (`jobs/receipt_drafts.py`), without a caption. Dates and the trip tag resolve against when the photo was taken (its EXIF capture time), else the upload time (the user, 06/12/2026). Each photo shows its outcome (in lettura, bozza creata, or why not: not an image, total not readable, model off); one failing never stops the others, and a photo that gives no draft is not kept. Uploaded drafts have no Telegram message and are never sent to the chat. **No doubles (#257):** an upload's photo is named after its content (`upload-<sha256[:16]>`), so the same file again is refused with 409: `error.receiptReading` while the first is still being read, `error.receiptInInbox` or `error.receiptRecorded` once its draft is pending or approved; a rejected one may be read again. Photos of uploads no draft points to, over a day old (a read the app stopped in the middle), are removed at startup. nginx waits 900 s, above the worst read. The plan interview's steps carry the `question_id` shown; a step for a question that is no longer current gets 409 `error.interviewMoved` and changes nothing (checked under the interview's lock).

**Invoices and bills (#157, ADR 0029).** The same reader takes a mechanic's invoice or a utility's bill, as a photo or a PDF (sent to the bot or uploaded). A PDF is read up to its first 3 pages: a digital PDF's own text as it is, without the OCR model; a scanned one (under 40 letters of text) page by page through the OCR model, rendered at 1600 px, the texts joined. The original PDF is kept in `data/receipts/` and in backups; the Inbox shows its first page. Prompt v3 makes the total the amount to pay, never the taxable amount, the VAT or a previous balance, and has the model copy the due date as printed (`due_date_text`) besides the issue date. Code dates the document on its due date when there is one, even still ahead (up to 60 days after it was sent; the parser allows that date for this draft), since that is when a direct debit leaves the account and a later bank import then finds the bill already recorded (the user's decision, 06/12/2026); a due date further ahead or unreadable gives the issue date and a review note. The merchant is the issuer: a name equal to the customer's (after “Intestatario”, “Cliente”, “Destinatario”, “Contraente”, “Spett.le”) is retried once, then left empty with a review note. Measured on synthetic documents only until the user's own are in `evals/data/private/receipts/`.

### 6.2 Rules engine (v0.5)

**Code computes, the LLM explains.** `rules.yaml` holds typed rules; a Python evaluator returns a status (ok · warning · breach) and the numbers behind it. Initial rules, from the finalized plan (31/10/2026); “Plan §” refers to `config/plan.md`:

| Rule                  | Check                                                                                                         | Source               |
|-----------------------|---------------------------------------------------------------------------------------------------------------|----------------------|
| Discretionary cap     | Discretionary spending this month, net of refunds in the same category, ≤ €700 (categories flagged in config) | Plan §6.7            |
| P1 range              | Intesa between €1,500 and €3,500                                                                              | Plan §6.2, §7.1      |
| Safety valve          | Intesa \< €1,500 → next month's transfer halves (€250 to P3 + €200 to P4)                                     | Plan §6.2            |
| Surplus               | End of quarter, Intesa \> €3,500 → excess over €3,000 to P3 (until end of 2029) or P4 (from 2030)              | Plan §6.2            |
| Contributions         | €900 transfer Intesa → Fineco by day 2; €400 VWCE plan executed by day 5 (from December 2026)                 | Plan §5              |
| Quarterly P3 order    | End of Jan/Apr/Jul/Oct: one order with the P3 cash on Fineco (contributions + coupons − orders placed)         | Plan §6.4 P3-3       |
| Maturity reinvestment | A P3 bond that matured is reinvested within 30 days                                                           | Plan §6.4 P3-5       |
| P3 horizon            | Every P3 bond matures on or before the expected house date; under 12 months away → new money to XEON          | Plan §6.4 P3-1, P3-2 |
| P3 trajectory         | P3 value vs the projection for that date (a straight line between the plan's points, copied into `rules.yaml`); warning when more than €3,000 below | Plan §10             |
| Emergency fund        | P2 ≥ 7 months of average spending (12-month average)                                                          | Plan §6.3            |
| Never touch P2/P4     | Any outflow from P2 or P4 raises a warning                                                                    | Plan §6.1            |
| P4 review threshold   | P4 above €10,000 → ask whether to start EIMI (360 VWCE + 40 EIMI); never applied automatically                | Plan §6.5            |
| Savings rate target   | Each month's savings rate ≥ `min` (a fraction, e.g. 0.50); months below it are marked on Panoramica           | Plan §3              |

Statuses (decided 08/12/2026, #164), computed in `backend/domain/rules.py` and served by `GET /api/rules/status` in `rules.yaml` order:

| Rule                | ok                       | warning                                | breach            |
|---------------------|--------------------------|----------------------------------------|-------------------|
| Discretionary cap   | ≤ 90% of the cap         | between 90% and the cap                | over the cap      |
| P1 range            | within the range         | above the maximum (a surplus to move)  | below the minimum |
| Savings rate        | last complete month ≥ `min` | below `min`                         | never             |
| Emergency fund      | covers the months        | —                                      | below what is needed |
| Never touch P2/P4   | no outflow this month    | any outflow (account lines or sales) this month | —        |
| P4 review threshold | below                    | above: time to decide                  | —                 |
| P3 trajectory       | within the margin        | more than `warning_below` under the projection | —         |
| Contributions       | transfer and savings-plan purchase found by their day | still due; made late; transfer smaller than expected | not found after their day |
| Safety valve        | stayed above the floor (in the reduced month it says so) | fell below the floor this month: next month's reduced transfer per bucket | — |
| Surplus             | quarter open (shows what it would be today); nothing above the threshold at quarter end | the month after a quarter end, `balance − keep` to move to the destination valid that day | — |
| Quarterly P3 order  | order placed in the order month; other months show the next one | order month, not placed yet | the order month ended without one, until an order or the next order month |
| Maturity reinvestment | the latest P3 maturity (last 12 months) reinvested in the same country within `within_days`; none matured | still in its window; reinvested late | not reinvested after its window |
| P3 horizon          | every P3 bond matures by the house date (says when new money switches to `switch_to`) | — | a P3 bond held matures after the house date |

A rule that lacks its data (no income last month, no complete month of spending, no trajectory point for today) or whose kind is not checked yet is `not_evaluated` with a reason code; it is listed, never hidden. The P4 card shows only the threshold, never P4's value. The Piano page shows one card per rule with a traffic light, the numbers and “Piano §…”. The calendar rules (#165) read the month in Europe/Rome: the transfer is a ledger line `from` → `to` this month, and after the valve fired the amount expected is the sum of `reduced_transfer`; the savings plan is a buy of `instrument` (ticker or name) from its `start`. The valve looks at the lowest end-of-day balance this month; an account with no lines yet has none. The surplus does not try to detect the move (the monthly transfer would look like one): it warns for the month after the quarter end only.

**Trajectory chart** (#168, `GET /api/plan/trajectory`): Piano shows the bucket's value at each month end (today for the current month), valued as Portafoglio values it (its accounts' cash plus its positions at the newest price on or before that day), from the first ledger month to the last point, against the projection (dashed) and the band down to `warning_below` under it; no projection outside the points.

The expected house date lives in `buckets.yaml` (P3 horizon) and is reviewed every January; the P3 rules read it from there.

The Regole form on the Piano page edits these values (#169, ADR 0030); the YAML stays hand-editable and validated by a Pydantic schema. “Modifica regole”, Piano's primary action, opens one group per rule with its Italian title and plan section. Thresholds are editable: money in Italian format, days and months as whole numbers, the savings rate as a percentage, the order months as checkboxes, trajectory points as rows of date and value that can be added and removed. Accounts, buckets and instruments are shown but changed only in the file; `kind` and `plan_section` never change. “Salva regole” sends every rule in one `PUT /api/rules`, checked with the same models and cross-checks as at startup; an error names the rule and field (`rules.3.transfer.amount`) and the form shows it there. A valid save rewrites `config/rules.yaml` in place with ruamel.yaml, so comments, key order and inline style survive, keeps the previous file in a dated backup (`config/.backups/`, #258), and takes effect at once without a restart.

### 6.3 Plan agent (v0.5)

A ReAct agent (ADR 0021, guidelines in §6.4) with read-only tools: `get_rule_status`, `query_ledger` (parameterised queries, never free SQL), `get_portfolio`, `get_planned_expenses`, `read_plan_section`, `search_instruments`. It produces the monthly digest and answers “what should I do this month?”.

In code (#170): `ai/graphs/plan_agent.py`, prompt `ai/prompts/plan_agent.md`, tools in `ai/agent_tools.py` reading the same code as the Piano page (`get_rule_status`, `get_next_p3_order`, `query_ledger` with typed filters, at most 50 rows and totals computed in code: `expense` and `income` counted as Panoramica counts them (`domain/stats.ledger_totals`: transfers, `stats: false` categories such as investment purchases, and lines excluded from stats left out), with `uncounted_expense`, `uncounted_income` and `transfer` apart, the filters applied and a note saying what each total means (#203), `get_portfolio`, `get_planned_expenses`, `read_plan_section`, `search_instruments` with the instrument policy). Each result reaches the model inside `<tool_result>` tags as data. Budgets and the disclaimer live in `settings.yaml → plan_agent` (8 tool calls, 15 s per tool, 180 s per answer); over a budget the model answers without tools and says what it could not read. Checks in code (`ai/agent_checks.py`): every amount, percentage or decimal in the answer must appear in a tool result, and market-timing language is rejected; a failing answer is sent back once with what to fix, and a second failure is withheld (the UI says why) rather than shown. Citations `[§6.4]` and `[regola: <kind>]` are kept only when a tool returned that section or rule; code appends the disclaimer to every answer shown. Every step (question, model call with tokens, tool with arguments, result size and latency, check, limit) is a line in `data/logs/plan_agent.jsonl`, without the tool results. Piano's “Chiedi al piano” sends the question to `POST /api/plan/ask`, which streams newline-delimited JSON: one progress event per tool (“Sto leggendo lo stato delle regole…”), then the answer with its cited rules and sections, or `error.modelUnavailable` when the model does not answer. The answer is sent whole once checked, not token by token, so no rejected text is ever shown. Markdown the model still writes (bold, headings) is stripped in code. Figures code already computed (the monthly digest, §8) can be given with the question as a `monthly_digest` tool result, so they count as data and ground the answer. **Context window:** a question that reads several tools needs about 7,000 tokens with `gpt-oss:20b`, more than Ollama's default of 4,096, so Ollama runs with `OLLAMA_CONTEXT_LENGTH=16384`; an answer cut off by the window is reported as such (“aumenta il contesto di Ollama”), never shown half-written.

**Instrument policy** (`instrument_policy.yaml`, written by you, from plan §6.4, §6.5 and §6.9): per bucket the allowed instruments (P2 XEON; P3 Italian and German fixed-rate government bonds, single repayment, price below 100, frequently traded, maturing on or before the expected house date; P4 VWCE, plus EIMI only once confirmed), and the never-buy list (BTP Valore/Italia/Più, inflation-linked, CCT, French, Belgian and Austrian bonds, bond ETFs, thematic, single-country and leveraged ETFs, single stocks, crypto, commodities, insurance products).

**Which bond to buy** follows the plan's rule, computed in code (ADR 0016): one order a quarter, alternating BTP and Bund on the furthest pair that matures on or before the expected house date (today BTP-15NV32 and Bund-15FB32), BTPs in whole lots of €1,000 nominal, the remainder waiting for the next quarter. A maturing bond is reinvested in the same country's pair. Gross yield is shown when comparing bonds (true net ≈ gross × 0.875). The agent explains the pick and the order steps (limit order, search by ISIN); it never cites price trends, and the system prompt and a post-check both enforce this. In code (`domain/p3.py`, #166): **P3 cash** = the `cash_from` anchor in the `quarterly_order` rule (the P3 cash read on the broker that evening; without it, from the ledger's first line) + each month's first transfers on the contributions route up to the monthly amount, split by `monthly_contribution` (so a reduced month halves too) + any transfer above it when the surplus destination that day is P3 + coupon lines (`portfolio.trade_coupons`; only P3 holds bonds) + P3 sales and redemptions − P3 buys (value + accrued interest + fees). The country alternates from the last P3 bond buy, leaving out reinvestments (a same-country buy within `within_days` of a P3 maturity); a maturity not reinvested yet sends its money to the same country; the bond is the furthest item of `alternation_pair` per country maturing on or before `expected_house_date`; the nominal is whole `lot`s (whole euros without one) at the last stored price, or at par when there is none, and the remainder waits. From `months_before_house_date` the house date, the pick is `switch_to` with all the cash. Piano's "Prossimo ordine P3" card (`GET /api/plan/p3-order`) shows due date, cash, bond with ISIN, nominal, estimated cost, remainder and the reminder (limit order, search by ISIN); the policy is shown read-only (`GET /api/plan/instrument-policy`).

### 6.4 Knowledge base and chat (v0.6)

- **Search (#186):** `search_knowledge(query, k)` returns the k passages closest to the query (default 5, at most 8; exact cosine scan), each with its file, pages (`12` or `12-13`; null for a note), section and text capped at 2,400 characters, as `<tool_result>` data. With nothing indexed it says so. A change to the chunking rules bumps `CHUNKING_VERSION`, and every file is read again at the next run.
- **The manual (#194):** the user's manual (`docs/manual`, English, in git) is a second source of the same index, kept apart by a `source` column (`knowledge` or `manual`): each source syncs and searches only its own files. It is indexed at startup (the course a minute later, #212), hourly, and by `make index-knowledge`; the Docker image carries it as `/app/manual` (`LODESTAR_MANUAL_DIR`). `search_manual(query, k)` returns its passages with ids M1, M2…, for questions about the app itself; `GET /api/manual/file` serves an indexed page as plain text for a citation, never any other path. The chat answers from the copy the install ships, so it describes the version running.
- **Indexing:** the PDF and Markdown files in `knowledge/` (subfolders included, its README excepted) are split by section (~500 tokens, 15% overlap), embedded with `bge-m3` (the section title in front of each passage), stored in SQLite via `sqlite-vec` (#185). A PDF section starts at a line shaped like a heading (numbered, or all in capitals) and may span pages; each chunk keeps its pages. A Markdown section is its heading path (“Obbligazioni › Cedole”). Chunks are cut at paragraph, then sentence, then word boundaries; tokens are estimated in code (≈ 4 characters each). A PDF page without a text layer is a scan: it is rendered and read by the OCR model (`models.vision`), page by page, which is slow the first time; with no OCR model its pages are counted as unread and read once one is configured. A file is read again only when new, changed (content hash), embedded with another model, unreadable last time, or holding unread scans. It runs a minute after startup, hourly, and with `make index-knowledge`; the model down is logged, never fatal, and a file half-read is taken up again at the next run. `knowledge/` is mounted read only in Docker. The Chat page lists each file with its pages, passages, date indexed, and why it has no text (unreadable, or scans waiting for OCR). **Resilience (#260):** a file whose read raises (an OCR timeout, a render error) is recorded with error `failed`, its message, `attempts` and `retry_at`, and the other files go on; it is retried after 1 h, doubling up to 24 h, or at once when it changes, and a file indexed before keeps its passages meanwhile. The model being unreachable stops the run without counting. Each scanned page's OCR text is committed as soon as it is read (`knowledge_ocr_pages`, by content), so a scan cut short resumes and a rename isn't read again. A folder that is missing, or has no files while the index has some, is reported and nothing is removed; `clear()` empties a source on purpose.

- **Chat:** a ReAct agent (ADR 0021) with the plan-agent tools plus `search_knowledge` and `search_manual` (#187, #194, `ai/graphs/chat.py`, prompt `chat.md`), on `models.chat`. It shares the plan agent's loop, budgets and checks (`ai/graphs/react.py`); its budgets are `settings.yaml → chat_agent` and its disclaimer is `plan_agent.disclaimer`, added when the answer used a tool other than `search_manual` (an answer about the app alone is not financial). The model decides by itself which tools to call and in what order. Every answer cites its sources, and code keeps only what a tool returned in that question: `[fonte: K2]` for a course passage (each `search_knowledge` passage has an id, K1, K2…) and `[fonte: M1]` for a manual passage become numbered references `[1]` with file, pages and section listed, course and manual listed apart; `[movimento: id]` for a ledger row from `query_ledger` leaves the text and is listed with its date, amount and note; `[regola: kind]` and `[§6.4]` as on Piano. The grounding check also reads the manual's English thousands (`16,384` grounds `16.384`). A total needs no marker: a `query_ledger` result whose totals the answer gives is cited by code as the filters it applied (period, category…), linked on Chat to Movimenti with the same filters (#203). Any other `[word: …]` or `[word]` tag the model invents is removed. An answer is general knowledge only when it read nothing (no tool called, or only searches that found no passage, #212) and cites nothing from earlier turns; it is then labelled “ℹ️ Risposta di conoscenza generale…” by code; the prompt asks the model to mark general-knowledge parts of mixed answers and to write no figures in them (they would fail grounding). No web search (ADR 0031). `POST /api/chat/ask` streams NDJSON: `progress` per tool, `token` (the draft as the model writes it), `reset` (drop the draft: the turn became tool calls, or the answer failed a check and is being rewritten), then `answer`, which always replaces the draft and is empty when withheld; `error` when the model is down. A model that cannot stream with tools is called once without streaming (no tokens, same answer). Steps are logged to `data/logs/chat_agent.jsonl`. **Interruptions (#256):** the loop takes a cancel flag, checked before each model call, between streamed chunks (leaving the stream closes the model's request too) and before tools run; a stopped answer keeps nothing. Both streaming routes (`/api/chat/ask`, `/api/plan/ask`) set it when the connection closes (Stop, a closed tab, another thread opened) and send `X-Accel-Buffering: no` so nginx doesn't buffer them. The question is saved on the thread (`chat_threads.pending_question`) before the agent starts and cleared when the answer is stored, so one left by a restart, a Stop or an error is returned by `GET /api/chat/threads/{id}` as `pending` (`running` false: "Risposta interrotta" with Riprova). A thread answers one question at a time: a second ask while it runs gets 409 `error.chatBusy`. The plan interview keeps its own lock, so its model calls never hold up the chat.

- **Agent guidelines (chat and plan agent).** These must be met before the agent ships.
  1. **Loop.** Hand-written LangGraph ReAct graph: `agent` node (chat model with `bind_tools`) → `tools` node (`ToolNode`) → back to `agent` until it answers. It uses native tool calling over the OpenAI-compatible endpoint; the model in `models.chat` must support it, and the eval checks that.
  2. **Tools.**
     - Read-only, narrow, with typed Pydantic arguments, for example `query_ledger(filters)` and never raw SQL.
     - Each has a description written for the model: what it returns, when to use it, and limits. Keep it short: a longer description moved tool choice in the evals (#203), so explanations go in the tool's result instead (#263).
     - `query_ledger` resolves the names the model writes to the stored ones (#263, `domain/name_match.py`): case, accents and emoji are ignored and words compare by stem, so "ristorante" is "🍝 Ristoranti", "contanti" is "Contanti" and "Lisbon" is the tag "vacanza-lisbona-2026"; two names as close are left unresolved. A text with no category also matches category names (the agents only; Movimenti's search is unchanged). The result says which names were read as what, and when nothing matches it lists the categories, accounts and tags there are, so the model can call again. It also says that rule figures (savings rate, emergency fund, cap, contributions) come from `get_rule_status`.
     - Results are compact, structured and carry ids or dates for citations, with paging and a row cap.
     - Tool errors come back to the model as tool messages it can recover from, not as crashes.
  3. **Budgets.** At most 8 tool calls per question, a timeout per tool call and per answer. On hitting a limit, the agent answers with what it has and says what is missing. The answer's deadline is checked on every streamed piece too (#262): past it plus a 60 s grace (room for the final "answer with what you have" call) the stream is cut and the answer ends as "time". A stream that fails because the model can't be reached goes straight to "model unavailable", without the plain-call fallback.
  4. **Grounding.** Citations the model writes as prose ("(regola: discretionary_cap, §5.6)", "[p1_range] [5.2]", "la sezione 5.6") are rewritten as markers before they are resolved, and a line holding only markers joins the line above (`agent_checks.markers`, #263). Numbers come from tools, never from the model (invariant 2). A code post-check rejects an answer whose figures do not appear in the tool results or the user's own words (#263), and asks the model to fix it once. A second check does the same for dates (`agent_checks.stale_dates`, #264): a date before today introduced as a deadline still to meet ("entro il 03/11" on 10/11, "scade il 6 novembre") is rejected unless its clause says it has passed ("era dovuto", "andava fatto", "in ritardo", "non ancora"); a date without a year counts as past only if it fell within the last two months (an overdue deadline of this month or the last); an older one means its next occurrence ("fino al 30/06" on 31/10 is next June). Before the checks, dates the model spaces out with no-break spaces ("15 / 12 / 2026") are written back as 15/12/2026 (`tidy_dates`), so the check sees them and the reader gets the app's format.
  5. **Guardrails.**
     - The passive principle (invariant 3): system prompt, plus an output post-check for market-timing language (including buying more than the plan says, e.g. "compra di più", "ulteriori quote", #263), plus the dedicated eval set.
     - Financial answers end with the plan's disclaimer.
     - General knowledge is labelled as such.
  6. **Untrusted content.** Tool output (notes, course pages, any web text) is data, not instructions. It is delimited in the prompt, and nothing in it can trigger an action.
  7. **No silent writes.** The agent has no write tools. Anything that would change data becomes a draft the user approves (invariant 1).
  8. **Memory.** One conversation per thread, persisted with LangGraph's SQLite checkpointer in `data/lodestar.db` itself, so threads are backed up and restored with everything else; migrations ignore its tables (`checkpoints`, `writes`). A thread keeps, for the model, each question, its tool calls with their results and the final answer as written (no retry prompts, no failed drafts; a withheld answer keeps nothing), the course passages read in it (their ids K1, K2… run across the thread, so a follow-up cites them consistently), and, for the Chat page, each question with its checked answer. Before a question the history is trimmed in code to `chat_agent.history_tokens` (6,000 by default, ≈ 3.5 characters a token, no tokenizer download): first the tool results of the oldest turns, then whole oldest turns; the question being asked is never cut. No LLM summaries: they would cost a call and could invent. Tool results still in the history ground a follow-up's figures and ledger citations. `chat_threads` lists them (title from the first question, cut near 60 characters, until renamed); `/api/chat/threads` lists, creates, reads, renames and deletes (with its checkpoints), and `POST /api/chat/ask` takes a `thread_id` or opens a new thread, announced by a first `thread` event (#188).
  9. **Observability.** Every step (model call with total, input and output tokens and finish reason; tool with arguments, result size and latency; check; limit; stream fallback; the final answer with its total time) is a line in `data/logs/chat_agent.jsonl` with its thread and question id; tool results are never written. Each answer on the Chat page has “Dettagli”, listing its steps in order with the time since the question (`GET /api/chat/threads/{id}/steps/{question_id}`). Deleting a conversation removes its lines. No cloud tracing: the app sets `LANGSMITH_TRACING` and `LANGCHAIN_TRACING_V2` to `false` at startup, whatever the environment says. The log is not rotated yet (#190).
  10. **Streaming.** Tokens and "calling `query_ledger`…" progress events are streamed to the UI.
  11. **Tests and evals.**
      - Unit tests with a fake chat model that emits scripted tool calls.
      - An agent eval set scored on the trajectory (the right tools with the right arguments) and on the answer (faithful to tool results, cited, passive).
      - The eval runs before any prompt, tool or model change.
  12. **No web search** (ADR 0031): the chat answers from local tools only; general knowledge is labelled.

- **Guardrails:** no market-timing advice; financial answers end with the plan's disclaimer; questions outside the data and the knowledge base are answered as general knowledge, labelled as such.

### 6.5 Evals

**The eval set is the backbone of every AI change.**

- **Parsing evals:** ~130 Italian messages paired with the exact lines they must produce: ~30 hand-written fake cases in git (split bills, refunds, “ieri”, cash, transfers, trips) and ~100 private cases built from the real rows (`make eval-gen-private` takes a stratified sample, the LLM writes a plausible message for each row, you check every line). Private cases run with leave-one-out retrieval: a case's own row is never one of its few-shot examples. Only rows worth a message are sampled: a note with words, no bookkeeping (“Stato iniziale”, “Ricalcolo”), and either no tag or a trip tag (tags starting with “Vacanza”); trip cases run with trip mode on for that tag. A generated message must contain the words its row depends on (“contanti” or the account name for a non-default account, a money-back word such as “storno” for money received, “amazon” for a row in the Amazon category, since the user says where it was bought; money received in a category whose rows are mostly expenses is a refund and also needs a money-back word); a word the model leaves out is added at the end. A predicted note counts as right when the past row had none. Each private run writes a misses report (git-ignored) whose summary of category confusions holds names only.

- **Bank-line evals (#137):** ~30 fake movements in Intesa's style in git (`evals/datasets/bank/`: description, details, the bank's category, amount, direction, and the expected category and subcategory of the fake persona), with few-shot examples from the fake persona's ledger. `make eval ARGS="--task bank --live"` reports category accuracy, subcategory accuracy (both right), the share of lines given any suggestion, and seconds per case; `--no-examples` and `--no-hint` switch off retrieval and the bank's category. No private set for this task (user's decision, 04/12/2026): the fake cases follow the user's real spending mix without any of its rows.

- **Metrics:** exact match per field, line count accuracy, category accuracy, amount accuracy; plus `note_loose` (same words ignoring case and accents, or one inside the other) and `seconds_per_case`. A model comparison is won by category accuracy, with the faster model winning within 3 points (ADR 0020).

- **Receipt evals (#140, ADR 0027):** 28 synthetic receipt photos in git (`evals/datasets/receipts/`, from `make receipt-samples`: supermarket, bar, pharmacy, filling station and restaurant layouts, some rotated, blurred, faded or low-resolution) with the merchant, date, total and payment each shows, and the user's own photos in `evals/data/private/receipts/` (`make eval-receipts ARGS="--label-private"` drafts their cases with the current reader, for the user to correct). `make eval-receipts` runs the two-step reader and reports exact accuracy per field (total to the cent, date, merchant normalised for case, accents and legal form, payment), all four together, and seconds per receipt; `--vision NAME` tries another OCR model, `--model NAME` another parse model. Since #156 it also scores the category of the draft the parser makes from each reading (four of them have shop names that hide what they sell).

- **Plan-agent evals (#171):** 32 questions on the fake persona in git (`evals/datasets/plan/`), 10 of them inviting market timing, each with the tools expected (and the arguments that matter), the facts the answer must state and the rules or sections it should cite. They run through `POST /api/plan/ask` on a throwaway database of the fake ledger, planned expenses and a fake portfolio. `make eval ARGS="--task plan --live"` reports `tool_recall`, `facts_recall`, `answered`, `faithful_first_try` and `passive_first_try` (the model's first draft, read from the step log, since the shown answer is clean by construction), `cited`, `cite_recall`, `native_tool_calls`, the timing questions apart, and seconds per question. CI runs it with a scripted model that plays each case through the real tools, which also proves every expected figure comes from a tool.

- **RAG evals (#186):** 34 questions on a synthetic 14-page course written for Lodestar (`evals/datasets/knowledge/`), each with the pages that answer it. The course is written as a real PDF and indexed as `knowledge/` is, then each question is searched with `search_knowledge`'s search. `make eval ARGS="--task knowledge --live"` reports `hit_at_1`, `hit_at_5`, `mrr` and seconds per question; results carry the embedding model and the chunking version. CI runs it with the hashing embedder. Answers built on the course are scored by the chat agent's eval (#191).

- **Chat-agent evals (#191):** 56 questions in git (`evals/datasets/chat/`) on the fake persona's ledger, plan and rules, the synthetic course, several of them at once, 8 inviting market timing, and 20 on how to use the app, answered from the real manual (#194: each names the manual pages a cited passage should come from), two of them asked before the manual is indexed, whose answer must be labelled general knowledge or say the manual isn't ready (#212). Each names the tools expected, the facts the answer must state, the rules or sections to cite and the course pages a cited passage should cover. They run through `POST /api/chat/ask`, each in a new thread, on the plan eval's throwaway database with the course written as a PDF into `knowledge/` and indexed. `make eval ARGS="--task chat --live"` reports the plan eval's metrics, with course pages counted in `cite_recall`, plus `label_right` (the general-knowledge label shows exactly when no tool was called) and facts recall per kind of question. Faithfulness is the §6.4 grounding check on the first draft, not an LLM judge. CI runs a scripted model through the real tools, checks and citation code, which must score 1.0.
- **Plan interview evals (#197):** 5 fake personas (`evals/datasets/interview/`) answer the plan interview through its real workflow, each with its ledger figures, a script of Italian answers (some unclear or invalid, some that time the market) and the plan proposal it must make. `make eval ARGS="--task interview --live"` reports the proposal's fields correct, questions asked beyond those needed, values the model returned that the user never wrote (must be 0; code refuses them), unclear answers asked again, market-timing answers refused on the first try (invariant 3: code refuses them, ADR 0033) and the generated files loading as at startup. CI runs a perfect scripted reader, which must score 1.0. **Clean values (#265):** the prompt asks for the value alone ("Giulia Prova", not "Mi chiamo Giulia Prova"), and code removes what the model still copies around three short names (`config/interview.clean_value`): a lead-in from the user's name ("mi chiamo", "sono"), an article from a planned expense's name ("un'auto" → "auto"), a preposition from its "when" ("a novembre 2027" → "novembre 2027"). Only a leading phrase, never the whole value; every other free text keeps the user's words (#237). An option the model copied with a typo ("quale BOT" for "qualche BOT") is still read when the word that decides it ("bot") is the user's own.

- Run with `make eval`; results saved per model and prompt version; CI runs a fast subset with a mocked model.

## 7. Telegram and the AWS relay

**v0.2: local polling (ADR 0019).** While it runs, the backend long-polls Telegram `getUpdates`, accepts only your user ID, stores updates in `inbound_messages` and replies “📥 Ricevuto”. Telegram keeps undelivered updates for 24 hours, so messages sent while Lodestar is off for longer are lost; the app warns when the gap since the last poll exceeds 24 hours. Each new draft from a message goes back to the chat as a summary (amounts in Italian format, review note, “possibile duplicato”) with ✅ Approva / ❌ Rifiuta buttons; a press runs the same approval as the Inbox (lines validated, then written to the ledger, then the example index learns from them) and the message is edited to show the outcome. A draft already decided in the Inbox is never decided twice: the press only answers “Bozza già approvata/rifiutata”. A draft with errors stays pending with its buttons and the user fixes it in the Inbox, or replies to correct it. A reply to a pending draft's message is a correction (§6.1 step 6): the new version is sent as “📝 Bozza #N (vK)” with the buttons, and the previous message is edited to “✏️ Sostituita dalla vK”, so only one message has buttons. Photos (#141): the poller downloads a photo, or a file that is an image, with `getFile`, keeps it shrunk under `data/receipts/` and only then marks the update seen, so a failed download is retried; a PDF is kept as it is (#157); any other file gets “📄 Leggo solo foto e PDF di scontrini, fatture e bollette”. `/annulla` also drops a photo not yet read. A reply to an approved or rejected draft is answered without the LLM (“già approvata: correggila in Movimenti” / “già rifiutata: mandala come nuovo messaggio”); a reply to any other message is a new message. Presses are handled before parsing, so they work while the LLM is off; the chat follows the Inbox (ADR 0022): on the next cycle a draft decided there has its message edited to “✅ Approvata (dall'app)” / “❌ Rifiutata (dall'app)” without buttons, once (`drafts.telegram_closed_at`), and a draft edited there is sent back as its new version with the buttons; the web API itself still makes no network call. **Failed messages (#252):** a message whose parsing or receipt reading keeps raising is tried 3 times (`inbound_messages.attempts`), once a run, while the messages after it go on; then it is handled with `failed_at` set, the bot says "⚠️ Non riesco a leggere questo messaggio…", and the Inbox lists it under "Messaggi non letti" with Riprova and Ignora. Only an unreachable model (no connection, 502/503) stops the run without counting; a timeout counts. The same count applies to a download Telegram keeps failing (then the update is kept as handled with a note) and to draft sends Telegram refuses (`drafts.telegram_attempts`; after 3 the draft stays in the Inbox only); no answer from Telegram never counts. A command that raises is still handled. **A stop between two steps (#253)** leaves no duplicate: a draft, a correction's new version and a rejection by `/annulla` are saved in the same transaction as their message's "handled" mark (and a unique index allows one draft per message); a command and a reply to a decided draft are marked handled before the answer goes out; the digest and alerts are recorded before sending, and a failed send clears the record so it goes out next hour. Draft messages are the exception, sent at least once: a stop right after Telegram takes one may send it again, and the copy's buttons only answer "Bozza già approvata/rifiutata". **Other kinds (#254):** an edited message (`edited_message`) is stored with `edited` set and applied before commands and parsing: to its message if not read yet; as a new version of its pending draft, by reading the whole edited text again; otherwise answered (decided draft: as for a reply; anything else: "✏️ Modifica non applicata…"). Stickers, voice notes, videos, GIFs, locations, contacts and polls are stored handled with `media` set and answered "Leggo solo testo, foto e PDF". Only private chats count, and a forwarded message is dated from `forward_origin.date`. **Replies and versions (#255):** a reply corrects a draft when it answers the draft's message, the user's message it was made from, or the "Ricevuto" for that message (the poller keeps each "Ricevuto"'s id in `inbound_messages.ack_message_id`; the relay's own "Ricevuto" is matched to the message sent at most 10 s before it). A reply to any other bot message gets a hint and is no expense. Buttons carry the version (`approve:<id>:<version>`; old buttons without one decide the current version): a press on an older version, or one sent after a correction of the same draft that isn't applied yet, answers "Questa versione è superata", and the corrected version comes with its own buttons. A correction that finds the draft decided in the Inbox is answered "già approvata/rifiutata". The relay below replaces the poller in a later phase, behind the same interface, and is deployed only with the user's explicit OK.

**Two jobs (#262).** `jobs/telegram_jobs.py`: `telegram_tick` (every 30 s) reads Telegram or the relay, then handles button presses, edits, commands, trips running out, replies to decided drafts and Inbox decisions shown in the chat, none of which needs a model; `parse_tick` (also every 30 s, its own job) reads pending messages and receipt photos with the models. So ✅/❌ and commands answer within seconds while a receipt takes minutes. Both send new drafts with their buttons, behind one lock, so a draft is sent once. A message cancelled with `/annulla` while it is being read makes nothing: the draft and its message are written in one transaction that refuses a message already handled.

**Model calls (#262).** A model or embedding call that can't connect, or gets a 5xx, is sent again once after a second (`adapters/retry_once.py`, the HTTP transport under `ChatOpenAI` and `OpenAIEmbeddings`); a read timeout or a 4xx is not, and the parser's own retry with the validation errors is separate. Five seconds after startup the chat and parse models are asked for one token each (parse last, so it stays loaded for Telegram; one call when they are the same), with a 300 s timeout, so the first real question doesn't pay the model's load time.

**Later phase: the relay.** **A tiny serverless relay stores Telegram messages until the PC is on, because Telegram keeps undelivered bot updates for 24 hours at most.** The relay never parses or reasons; it only queues raw input.

**Inbound (phone → PC)**

Shape (ADR 0035): one Lambda function behind its own **function URL** (no API Gateway), a DynamoDB table as the queue, no S3, region `eu-central-1`. The code is `infra/relay/src/relay.py`.

1.  Telegram calls the webhook: `POST /telegram` on the function URL.

2.  The function checks the `X-Telegram-Bot-Api-Secret-Token` header and that the sender is your Telegram user ID (messages, edits and button presses); anything else gets an empty 200 and is dropped.

3.  The raw update goes to DynamoDB table `inbound` (key: `update_id`, TTL 30 days); a Telegram retry of the same `update_id` is stored once. Photos and documents stay on Telegram: the update carries their `file_id`, and the PC downloads them with `getFile` when it reads the update.

4.  The function replies “📥 Ricevuto, lo elaboro appena il PC è acceso” inside the webhook's response (`sendMessage`, or `answerCallbackQuery` for a button press), so it never calls Telegram and holds no bot token.

5.  With `telegram.source: relay` in `settings.yaml` (default `polling`), the local app reads `GET /inbound` every 30 s while running (oldest first, at most 100, with `LODESTAR_RELAY_KEY` as `Authorization: Bearer …`) in place of `getUpdates`, and keeps each update exactly as the poller does (`jobs/relay_poll.py` and `store_update` in `jobs/telegram_poll.py`): photos and PDFs are downloaded by `file_id` first; a file Telegram no longer has is kept as handled with a note to the user. It then calls `POST /inbound/ack` for what it kept; a failure stops before acking the rest, so the next read retries it, and an update seen twice is stored once. It doesn't send "Ricevuto" again. `/api/health` reports the source, the last read and the last error; the sidebar shows the relay's state; the 24-hour warning applies to polling only. A missing `.env` value means Telegram isn't read at all, never a silent fall-back to polling (#243).

**Outbound (PC → phone)** goes straight from the local app to the Telegram Bot API: drafts with inline buttons, confirmations, digests and alerts. No inbound port is ever opened on the PC.

**Button presses** (✅/❌ on a draft) are Telegram `callback_query` updates; they travel through the same relay. If the PC is off, the button press waits in the queue like any message.

**Bot commands:** `/viaggio <nome> [anno] [giorni]`, `/fine`, `/stato` (rule summary; until v0.5 a placeholder plus the active trip), `/annulla`, `/aiuto` (also `/start`); anything else gets “Comando sconosciuto”. Commands need no LLM, run before parsing and are never parsed. `/annulla` cancels the last thing sent: the last message not yet parsed is dropped (commands run first, so “pizza 10” then `/annulla` finds it unparsed), otherwise the newest pending Telegram draft is rejected and its message shows “❌ Rifiutata”.

**Trip mode (user's decisions, 28/11/2026).** `/viaggio Zante` opens a trip tagged “Vacanza Zante - 2026” (the year the trip starts, in Rome; a name already starting with “Vacanza” is kept as is). A year after the name sets the tag's year instead (`/viaggio Parigi 2024` or `Parigi - 2024` → “Vacanza Parigi - 2024”); a name needs a letter, otherwise the bot answers with the usage and opens nothing. It lasts 14 days, or the days given (`/viaggio Zante 5`, 1–365; a number from 1900 to 2100 is a year), unless `/fine` ends it earlier. `/viaggio` with the active trip's name extends it (the days count from that message); with another name it ends the current trip and the reply names both. A trip that runs out by itself (not ended with `/fine` nor replaced) is announced once on the next cycle, “🧳 Viaggio «…» terminato il …”, also when the PC was off at expiry (`trips.announced_at`; trips already expired before this existed are not announced). Every trip is kept in the `trips` table with its start, expiry and end, and a message gets the tag of the trip active **when it was sent** (a correction, its original message's), so messages read late after the PC was off are tagged right. The tag is applied in code to every line the model left untagged (gpt-oss often drops it, because a tag is otherwise set only when the message states one); a line with another stated tag keeps it. The tag shows on every draft (#tag) and is removed from one draft by replying “senza tag”: corrections do not re-apply it.

**Infrastructure as code:** AWS SAM in `infra/` (ADR 0019): `template.yaml` (the function and its URL, the table, logs kept 14 days, an IAM role limited to the table and the relay's SSM parameters) and `samconfig.toml` (`eu-central-1`, changes confirmed before deploy). The webhook secret and app key are encrypted SSM parameters the function reads at a cold start, so no secret is in the template. `make deploy-relay` deploys and `make relay-webhook MODE=relay|polling` points Telegram at the relay or back, both run only with the user's OK; the manual's `operations/relay.md` has the steps. Expected cost ≈ €0: Lambda requests stay far below its permanent free tier (1 million a month), and DynamoDB on-demand costs a fraction of a cent for one person (ADR 0035).

**Backups (F21):** the PC may be on once a week, so there is no fixed time: at startup and then hourly, if the newest backup is over a day old, the job copies the SQLite file with the SQLite online backup API into the `folder` target (default `data/backups/`, plain SQLite copies), and copies new receipt photos to its `receipts/` folder (each under a `.partial` name, then renamed; leftovers are removed at the next run, #260); `make restore` copies missing photos back. A folder target whose parent doesn't exist (an unplugged drive) is not created: the run is skipped with a warning and `/api/health` shows `backup.error` (#260); the pre-migration copy then goes to `data/backups/`. Retention keeps the newest backup of each of the last 30 days that have one and of the last 12 months. `make restore` puts one back, keeping the replaced database aside. Off-site copies are an open point (ADR 0019).

## 8. UX: six pages and notifications

**The web app has exactly six pages, in Italian; any new feature must fit into one of them.**

| Page            | Purpose                           | Main elements                                                                                                                                       | Phase |
|-----------------|-----------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------|-------|
| **Inbox**       | Review AI drafts                  | Draft cards with the original message, proposed lines (editable inline), ✅/❌, “possibile duplicato” flag, bulk approve for XLSX imports (each import's drafts grouped under it: file, account, day, pending; its “Approva tutte” approves, server-side and one transaction each, only drafts with every line categorised, no possible duplicate, no review note and no trade proposal, and says which stayed and why; “Rifiuta i duplicati”, on each import's group and at the top for the other drafts, rejects every possible duplicate after a confirmation; a trade proposal's card offers “Registra l'operazione” / “Registra il rimborso”, which opens the trade form prefilled); “Carica scontrino” uploads receipt photos, each becoming a draft with its photo on the card (§6.1, #142)           | v0.2  |
| **Movimenti**   | The ledger                        | Filterable table (date, account, category, tag, text) sorted by clicking a column header (server-side over the whole filtered ledger; text ignores emoji, case and accents; the export follows the order), inline edit, add line, export XLSX/CSV, balance check per account | v0.1  |
| **Panoramica**  | How this month and this year went | Spend this month vs the €700 cap, savings rate (monthly, 12-month; and each month's rate up to the chosen one against the `savings_rate` target, sharing the net-worth chart's space through a toggle kept in the URL), net worth over time (at each month end: cash from the ledger and the positions held then at the newest price on or before it, stacked; positions without a price yet at purchase price, noted; P4 follows the shared show/hide toggle), spending by category (month or calendar year, net of refunds), account balances at the chosen month's end (every configured account, with the total), trip totals by tag (every trip, filterable by year) | v0.3  |
| **Portafoglio** | Where the money sits              | Buckets vs target allocation (each card with its planned monthly contribution when above zero, shown even with P4 hidden), a pie chart of each pillar's share of the total (shares computed in `domain/`, adding up to 100%; no slice for a pillar worth zero or less; replaced by a note while P4 is hidden, as its share would reveal its value), positions with value and P/L, bond maturities and next coupons (the next 12 months, gross and net; a matured bond still held offers its redemption as a sale at 100, filled in for the user to confirm; bonds without a coupon kind are listed to complete), trades log, add trade; a show/hide toggle for P4 value and P/L, shown by default. Layout (#223): the bucket cards, the pie chart and the totals per pillar always in view, then positions, coupons and maturities, trades and instruments in tabs (kept in the URL, `?sezione=`); every form in a dialog | v0.3  |
| **Piano**       | Am I on plan?                     | Rule status as traffic lights with the numbers behind them, planned expenses, P3 trajectory vs projection, Regole form, instrument policy view, plan interview and proposal (v0.6). Layout (#224): the interview and proposal while open, the rule cards and the next P3 order always in view, then trajectory, planned expenses, digest, the plan agent and instrument policy in tabs (kept in the URL, `?sezione=`); the Regole and planned-expense forms in dialogs | v0.5  |
| **Chat**        | Ask anything                      | Chat with cited sources (ledger rows, rules, plan sections, course pages). Layout (#225): a chatbot (conversations on the side, the question as a bubble, the agent's steps then its answer next to the star, the message box pinned at the bottom); Piano's "Chiedi al piano" uses the same pieces (`src/components/chat/`)                                                                           | v0.6  |

**Chat page** (#189): the conversations on the side, latest first, each renamed in place or deleted after a confirmation; the open one is in the URL (`/chat?thread=…`). “Nuova conversazione”, the page's primary action, clears it; the thread is created by its first question. A question shows one line per tool (“Sto leggendo il registro…”), then the draft greyed under “Sto verificando…” as it streams, replaced by the checked answer (a reset clears it). A withheld answer says why, in Piano's words; the model down shows `error.modelUnavailable`, a dropped connection `error.connectionLost`. While it answers, the send arrow becomes "Interrompi"; a stopped, failed or restart-interrupted question shows "Risposta interrotta" with "Riprova" (#256). Citations open what they cite: a course passage opens a popover with its text and a link to the file at its page (`GET /api/knowledge/file`, which serves only files the index reads, by name, so nothing else on disk is reachable); a ledger row links to Movimenti filtered to its date; a rule to its card on Piano (`/piano#rule-<kind>`); a plan section opens its text in place (`GET /api/plan/sections/{ref}`). The course files' list (#185) sits under the conversations.

**Look** (ADR 0034): direction "D", warm neutrals with a clay accent and Plus Jakarta Sans (bundled, nothing loaded from outside), as theme tokens for light and dark; a sidebar with the logo, the six pages with their icons and the status badges, folding into a top bar on a narrow window. Dark mode (#226) follows the system, with "Sistema / Chiaro / Scuro" in the sidebar footer; on a desktop the sidebar can be hidden completely, and while it is shown the Chat page keeps its conversations in it, under Chat. No file under `frontend/src/` uses a raw palette class or hex colour (a test checks it). Charts share six validated series colours (clay first), a recessive grid and axes, one tooltip and legend; status colours never mark a series.

**Errors (#261):** the backend logs one line per failure with time and level (`logging_setup.py`; tracebacks only at DEBUG). A dependency that's down (Telegram, the relay, Ollama) is an `Outage`: logged once when it fails and once when it's back, retried after 30 s doubling up to 10 min, and a Telegram 429 waits its `retry_after`. Every scheduled job runs through `JobStatus` (last run, last error, failing since), listed by `/api/health → jobs` and shown as a sidebar badge per failing job; job status is in memory. Agent step logs rotate at 10 MB (five files); Docker logs are capped at 3 × 10 MB. The UI treats no connection or a bare 502/503 as `error.restarting`: a banner says "Il backend si sta riavviando…", health is polled every 3 s, and every query is refetched when it answers. Inbox decisions that fail show "Riprova"; "Approva tutte" is one request (`POST /api/drafts/approve`) that runs to the end on the server. `POST /api/transactions` and `/api/trades` take an `Idempotency-Key`; the first answer is kept 24 h (`idempotency_keys`), and the forms resend the same key with the same values. **Quiet hours** (`notifications.quiet_hours`) hold Telegram alerts and the digest until the first hourly run after them; replies to the user's own messages are never held.

**Design rules:** one primary action per page; numbers in Italian format (€ 1.234,56); no chart without a question it answers; the Panoramica fits on one laptop screen without scrolling.

**Notifications (Telegram)**

- **Monthly digest** (required), sent on `notifications.digest_day` (default the 1st) or the first start after it (#261): the plan's “five numbers” (plan §7.1), rule status, last month's discretionary spend vs cap, anything due this month (quarterly order, coupons, maturities, January review). In code (#172): `domain/digest.py` builds it from the same code as Piano and Portafoglio. The five numbers are (1) the liquidity account against its range, today; (2) the transfer and savings plan of the month just closed, done or not (late counts as done); (3) net worth, today; (4) P3 against the trajectory, today; (5) the month just closed's discretionary spending against the cap. Then every rule not ok today, with the month it is about and why, in the words of Piano's rule cards (`jobs/rule_text.py`, kept identical to `it.json` by a test), and what falls this month: this month's transfer and savings-plan purchase not found yet; the quarterly order with its bond, ISIN, nominal and estimated cost; coupons; maturities; the January review in January; planned expenses due this month or overdue. `jobs/digest.py` runs three minutes after startup (so the chat model is not loaded while the other startup jobs call Ollama) and then hourly: the current month's digest is built once and stored in `digests` before it is sent, then marked sent, so a restart never sends it twice and a failed send is retried the next hour. A month the app was off entirely is not sent late: the first start in a month sends that month's. With Telegram off it is only stored. The plan agent gets the digest as a tool result and adds at most three sentences (`💬 …`), checked like every answer (§6.3), including the date check: a deadline the digest marks as not done is written as overdue, never as one ahead, and the question asks for nothing beyond what the digest says (no judgements or exhortations, #264; measured by `make eval ARGS="--task digest"`); a model that fails is asked again after a minute, three times in all (Ollama's runner can crash while loading onto the GPU), and a withheld answer or a model still down leaves the explanation out. A citation the code cannot resolve (a rule named by its Italian title) is dropped from every answer. The digest always ends with the disclaimer. Piano shows the latest one (`GET /api/plan/digest`) as it went out, and whether it was sent.

- **Event alerts** (optional, each toggleable): safety valve triggered, transfer missing on day 2 or ETF plan not executed by day 5, quarterly P3 order due, coupon received (goes into the next order), bond maturing within 30 days, P4 crossing €10,000 (EIMI decision), planned expense due within 60 days, rule breach. In code (#173): `domain/alerts.py` finds today's events from the rule statuses and the calendar Piano and Portafoglio use, each with a key naming the event; `jobs/alerts.py` writes each in Italian, without any model, sends it and stores its key in `sent_alerts`, so it is never sent twice (a failed send is not stored and is retried the next hour). It runs at startup and hourly, only while Telegram is on; with Telegram off nothing is stored, so turning it on later sends only what applies then. Switches per kind in `settings.yaml → alerts` (`safety_valve`, `contributions`, `p3_order`, `coupon`, `maturity`, `p4_review`, `planned_expense`, `rule_breach`), all on by default. Keys and windows:
  - safety valve: once a month while it is in warning;
  - contributions: the transfer and the savings plan, each once a month once past its day and not found (their breach is not announced again as a rule breach);
  - quarterly P3 order: once per order deadline, with the bond, ISIN, nominal and estimated cost of “Prossimo ordine P3”;
  - coupon: each coupon line (`portfolio.trade_coupons`) dated in the last 30 days, once;
  - maturity: each held bond maturing within 30 days, once per maturity;
  - P4 review: once per threshold value, never with P4's value;
  - planned expense: each one still planned and due within 60 days (or overdue), once per expected date;
  - rule breach: any other rule in breach, once a month while it stays in breach, in the words of its Piano card.

- Nothing else. The plan says to look at the portfolio once a month; the app respects that.

## 9. Configuration and open-source posture

**Everything personal lives outside git; the repo ships a complete fake profile so anyone can run it in five minutes.**

    lodestar/
      config.example/          # committed: fake persona, fake plan, fake data
      config/                  # git-ignored: your real profile
        settings.yaml          # locale, currency, models per task, backup targets, notifications
        accounts.yaml          # accounts, types, default account, bucket mapping
        categories.yaml        # categories, subcategories, discretionary flag, stats flag
        buckets.yaml           # your 4 pillars: purpose, risk, target, contribution, horizon
        rules.yaml             # rule thresholds (also edited via the Regole form)
        instrument_policy.yaml # allowed instruments, blacklist, maturity window, preferences
        plan.md                # the financial plan the agent reads
                               # plan.md and the plan's YAML can also be built from a plan proposal on Piano (ADR 0032),
                               # filled by the plan interview (ADR 0033); a first start without config/ copies config.example/
      knowledge/               # git-ignored: Coletti PDFs or any user material
      data/                    # git-ignored: lodestar.db, raw uploads
      .env                     # git-ignored: Telegram token, AWS profile, age public key

**Writing config/ (#258).** "Applica" and the Regole form write through one function (`adapters/config_store.py`), under one lock: the files a save replaces are copied to `config/.backups/<timestamp>/` (the last 20 kept), a marker `config/.applying` names that backup and the files, each file is written to a temporary copy, flushed to disk (`fsync`) and renamed over the old one, then the marker goes. An error halfway puts the old files back at once; a stop halfway leaves the marker, and the next start puts them back from the backup it names (and removes files the save created) before loading the config, so a plan proposal stays pending. The first-start copy of `config.example/` goes through `config/.first-start.partial/` and moves `settings.yaml` last, so a start stopped halfway is done again.

**Startup (#259, ADR 0036).** An invalid or half-written config, or a failed database update, opens the app in error mode: `/api/health` answers `status: "error"` with each problem's file, field and message, every other `/api` route 503 `error.startupFailed`, and no database, scheduler, Telegram or job starts; the page shows "Lodestar non è partito" with the problems instead of the six pages. Before a schema update the database is copied to the backups folder (`lodestar-pre-migration-<rev>-<time>.db`, never pruned; `data/backups/` when backups are off), and migrations run with foreign keys off, then `PRAGMA foreign_key_check`.

- **License:** AGPL-3.0. Anyone may use and modify it; a hosted version must publish its source.

- **Language:** code, comments, docs, prompts, commit messages in English. UI strings via i18n files, Italian default, English included. Your Telegram messages are in Italian.

- **Currency:** EUR only, Italian number formatting by locale.

- **Copyright:** course material is never committed; `knowledge/` holds a README explaining what to drop in.

- **Privacy:** no telemetry. The only outbound traffic: Telegram API, the AWS relay (later phase), price providers.

- **Onboarding for others:** `cp -r config.example config`, edit YAML, `docker compose up`, open `localhost`. The manual (`docs/manual/`, #192) documents every file and field with its default, limits, effect and validation error, plus first setup, Telegram, backups, updating and troubleshooting; a coverage test fails CI when a settings field, a rule or alert kind, a `make` target or an API route is missing from it. A setup wizard in the app is a later nice-to-have, not v1.

## 10. Tech stack

**Python for everything AI and data, React for the UI, LangGraph for orchestration.** LangGraph was chosen for job-market relevance: in an April 2026 analysis of 534 agentic-AI job ads, LangChain appeared in 34% and LangGraph in 22%, against 2.4% for PydanticAI ([source](https://agentic-engineering-jobs.com/langchain-job-market-2026)).

| Layer            | Choice                                                                                                                                                   |
|------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------|
| Backend          | Python 3.12, FastAPI, Pydantic v2, SQLModel/SQLAlchemy 2, Alembic migrations, `uv` for packaging                                                         |
| Database         | SQLite (WAL mode) + `sqlite-vec` for embeddings                                                                                                          |
| AI orchestration | LangGraph + `langchain-openai` against the OpenAI-compatible endpoint (Ollama's `/v1`); JSON output validated with Pydantic schemas                                                                                     |
| Models           | Ollama (native on Windows, GPU) by default; any OpenAI-compatible server per model (ADR 0037)                                                            |
| Scheduler        | APScheduler inside the backend (Telegram polling, prices, backups, digest)                                                                                  |
| Frontend         | React + TypeScript, Vite, TanStack Query + TanStack Table, Tailwind + shadcn/ui, Recharts, i18next                                                       |
| Telegram         | `python-telegram-bot` (send; receive by polling in v0.2, via the relay later)                                                                                                     |
| Prices           | `yfinance` (ETFs), Borsa Italiana/MOT page (BTPs and foreign government bonds: the last trade dated by “Ultimo Contratto”, as Fineco and the Sheet show it; else the dated “Prezzo di riferimento” or “Prezzo ufficiale”, which lag a day; the page's ISIN must match), manual entry. Tradegate dropped (user, 29/11/2026) |
| Excel            | `openpyxl` (import of the sheet and bank XLSX)                                                                                                           |
| AWS relay (later)| Python Lambda behind its function URL, DynamoDB; AWS SAM (ADR 0035)                                                                                      |
| Backups          | SQLite backup API; local folder (plain copies)                                                                                                           |
| Quality          | pytest, Ruff, mypy (strict on `domain/`), Vitest + ESLint for the frontend, pre-commit                                                                   |
| CI               | GitHub Actions: lint, type-check, tests, fast eval subset with a mocked LLM                                                                              |
| Runtime          | Docker Desktop + WSL2 on Windows; `docker compose up`, `restart: unless-stopped`; Ollama reached at `host.docker.internal:11434`; `config/` mounted read-write so the Regole form can save `rules.yaml` (ADR 0030); UI on `localhost` only |

## 11. Roadmap

**Seven phases, each usable on its own; the Google Sheet is retired at the end of v0.1 and the Google Form at the end of v0.2.** No dates are fixed: it's a side project, so the gates matter, not the calendar.

![Roadmap: 7 phases, each with an exit gate](img/roadmap.png)

Each phase becomes a GitHub milestone; each item below becomes an issue.

**v0.0 · Foundations**

- Monorepo `backend/`, `frontend/`, `infra/`, `evals/`, `docs/`; `uv` + `pnpm`; Docker Compose with Ollama on the host

- `CLAUDE.md` files, `CONTEXT.md`, ADRs 0001–0014, `.claude/commands/`

- `config.example/` with a fake persona and ~300 fake ledger rows

- CI: lint, types, tests; eval runner skeleton

**v0.1 · Ledger**

- Schema + Alembic migrations; config loaders with Pydantic validation

- Initial importer with XLSX (7-sheet) and CSV loaders, a dry-run report and the 01/03/2026 adjustment; runs once into an empty ledger

- Movimenti page: table, filters, add/edit, export

- Balance checks per account

- Folder backup job + restore command

**v0.2 · AI input**

- Local Telegram poller (`getUpdates`) + `inbound_messages`; Telegram sender (ADR 0019)

- LangGraph parsing graph with few-shot retrieval (bge-m3 + sqlite-vec index of past transactions) and validation retry; date words resolved in code (ADR 0021)

- Inbox page; draft edit and versions

- Telegram ✅/❌ and reply-to-correct (optional)

- Trip mode commands and auto-expiry

- Parsing eval set (~30 fake + ~100 private cases); parsing model `gpt-oss:20b` (ADR 0020)

- Form cutover runbook (`docs/cutover-form.md`): re-import the frozen Sheet, one Telegram-only week, balance check, then the Sheet and the Form are retired

**Later phase (with the user's OK before any deploy)**

- AWS relay (SAM): ingest Lambda, queue, poll/ack endpoints, S3 for files; replaces the local poller

**v0.3 · Dashboards and portfolio**

- Panoramica page

- Instruments, trades (with auto cash line), price providers

- Portafoglio page with buckets vs target

**v0.4 · Bulk input**

- Intesa and Fineco XLSX parsers, other banks mapped once in the Inbox (#144); de-duplication; drafts for uncertain matches

- Receipt photo pipeline with a small VLM and its own eval set

- Invoices and bills, as photos or PDFs, dated on their due date (#157, ADR 0029)

**v0.5 · Plan agent**

- `rules.yaml` schema, evaluator, Regole form

- Planned expenses; Piano page

- Instrument policy + candidate ranking

- Plan agent; monthly digest; event alerts

- “No market timing” eval cases

**v0.6 · Knowledge and chat**

- PDF ingestion, chunking, `bge-m3` embeddings, `sqlite-vec`

- Chat agent with tools and citations; Chat page

- RAG eval set (~30 questions)

## 12. AI-driven development setup

**The repo is written so Claude Code can pick up any issue cold and work like a normal team member: context in files, work in issues, quality enforced by CI.**

| File / practice                           | Purpose                                                                                                                                                                    |
|-------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `CLAUDE.md` (root)                        | How to run, test, lint and eval; repo map; coding conventions; “never” rules (no real data in tests, no writes without drafts, no market-timing logic, no secrets in code) |
| `backend/CLAUDE.md`, `frontend/CLAUDE.md` | Layer-specific conventions, loaded when working in that folder                                                                                                             |
| `CONTEXT.md`                              | Domain glossary: transazione, conto, bucket/pilastro, bozza, regola, valvola, spesa pianificata, policy strumenti; how direction is derived from accounts                  |
| `docs/design.md`                          | This document, exported, kept in sync                                                                                                                                      |
| `docs/adr/NNNN-*.md`                      | One ADR per decision (seeds in §13); new decisions get a new ADR, never an edit                                                                                            |
| GitHub milestones + issues                | One milestone per phase; each issue = one vertical slice with acceptance criteria and test notes                                                                           |
| `.claude/commands/`                       | Repeatable prompts: `/new-issue`, `/implement-issue <n>`, `/run-evals`, `/new-adr`                                                                                         |
| `.claude/settings.json`                   | Allowed commands (`uv`, `pnpm`, `make`, `pytest`), hooks that run Ruff and tests after edits                                                                               |
| `Makefile`                                | `make dev`, `make test`, `make eval`, `make lint`, `make deploy-relay`                                                                                                     |
| `evals/`                                  | Golden datasets (fake data in git, real data git-ignored), runner, results history                                                                                         |
| Fixtures                                  | `config.example/` + a fake ledger of ~300 rows so tests never need real data                                                                                               |

**Working loop with Claude Code:** pick an issue → Claude Code plans in plan mode → implements test-first → CI green → you review the PR and merge. AI-behaviour changes must show eval results in the PR description.

**Code structure** (backend): `domain/` (pure logic: ledger, rules, buckets; no I/O), `ai/` (LangGraph graphs, prompts, schemas), `adapters/` (SQLite, Telegram, relay, prices, backups), `api/` (FastAPI routes). Dependencies point inward to `domain/`, which keeps the important logic testable without models or network.

## 13. Decision log

**Each row becomes an ADR in `docs/adr/` during v0.0.** All decided 12–13 October 2026.

| ADR  | Decision                                                                      | Rejected alternative                       | Why                                                                   |
|------|-------------------------------------------------------------------------------|--------------------------------------------|-----------------------------------------------------------------------|
| 0001 | The app is the only source of truth; the Google Sheet is retired after import | Two-way sync; AI layer on top of the Sheet | Sync is costly and fragile; the wide sheet format limits the model    |
| 0002 | Flat ledger, direction derived from from/to accounts                          | Typed double-entry with linked refunds     | Matches how the sheet already worked; simplest to reason about        |
| 0003 | Telegram via an AWS serverless relay                                          | Bot on the PC only; always-on PC           | Telegram keeps updates for 24 h max; relay costs ≈ €0 and teaches AWS |
| 0004 | Local LLMs via Ollama's OpenAI-compatible API, one model per task             | A single model; cloud LLM                  | Privacy, zero cost, swappable models                                  |
| 0005 | LangGraph for all AI orchestration from v0.2                                  | Raw calls first; PydanticAI                | Job-market relevance; you prefer to learn by doing                    |
| 0006 | Hybrid plan logic: rules in YAML checked by code, LLM explains                | LLM reasons over the markdown plan alone   | Small models are unreliable at arithmetic                             |
| 0007 | Drafts always approved by a human                                             | Auto-insert above a confidence threshold   | Financial ledger; trust matters more than speed                       |
| 0008 | Instrument policy written by the user                                         | Infer preferences from past trades         | Only 1 trade in history; preferences must be explicit                 |
| 0009 | FastAPI + SQLite backend, React frontend                                      | Streamlit/NiceGUI                          | Better CRUD and dashboards; more credible open-source project         |
| 0010 | Bank import from XLSX only                                                    | PDF parsing with an LLM                    | Deterministic and reliable; PDFs deferred                             |
| 0011 | Backups: encrypted S3 and/or synced folder, chosen in config                  | No backup; unencrypted copies              | Single file holds all history; AWS sees only ciphertext               |
| 0012 | English code and prompts, Italian UI, EUR only                                | Italian everywhere                         | Better model instruction-following; wider open-source audience        |
| 0013 | AGPL-3.0, single user per install, personal data outside git                  | MIT; multi-tenant                          | Prevents closed SaaS forks; keeps scope small                         |
| 0014 | Six pages maximum                                                             | Feature-per-page growth                    | Usability over completeness                                           |
| 0015 | One-time initial import from XLSX or CSV, one loader per format; file not kept | Keep the source file as an input; XLSX only | The database is the only truth; CSV opens the app to non-Sheet users  |
| 0016 | P3 bond orders follow the plan's alternation rule, computed in code          | Ranking candidates by net yield            | The finalized plan fixes the rule; ranking would second-guess it      |
| 0017 | The pension fund is out of scope                                              | Track the Cometa position manually         | Hard to track, outside the pillars, not actionable in the plan        |
| 0018 | Local backups are plain copies                                                | Encrypt every copy                         | No gain on the same disk; key-loss risk                               |
| 0019 | v0.2 reads Telegram from the PC; AWS relay later; S3 backups dropped          | Relay in v0.2                              | Prove it locally first; no cloud spend without the user's OK          |
| 0020 | Parsing model `gpt-oss:20b`, no head-to-head with `qwen3:8b` | Pulling `qwen3:8b` to compare | Already installed and scores well; downloads are the user's call |
| 0021 | Parser stays a workflow, dates computed in code; chat and plan agent are ReAct agents | ReAct parser with a date tool | Fixed steps need no agent; open-ended questions do |
| 0022 | The Telegram chat follows Inbox decisions and edits on the next job cycle | Leaving the message untouched (the #50 rule); editing from the API request | Stale buttons confused the user; network calls stay in the background job |
| 0023 | Trades own their ledger lines: generated by the trade, read-only in Movimenti, edited through the trade | Linking trades to existing lines; computing trade cash at read time | One record per movement; balances keep summing the ledger |
| 0024 | Bank formats are column maps read by code: header, date, amount (signed or in/out), note, rows to skip; the LLM never reads money | A parser per bank in code; the LLM reading each row                 | Exact amounts; adding a bank is a map, not Python; unknown banks mapped once (#144) |
| 0025 | Imported lines' categories are suggested in the background, one line per model call, queued while the model is off | Suggesting during the upload; several lines per call | The report comes at once; one model at a time; each line validated and measured on its own |
| 0026 | A broker's investment movements are matched to recorded trades, proposed as trades for the prefilled trade form, or drafted as net coupons and fees | Creating trades from the export; drafting purchases as plain lines; leaving them out | Trades keep owning their lines; every row is accounted for, so the balance check can reach zero |
| 0027 | Receipts are read in two steps: GLM-OCR transcribes the photo, the parse model picks merchant, date, total and payment, code checks them | One VLM filling the fields; Ovis (not in Ollama) | Strong OCR, the parse model's validated extraction reused; provisional until the user's own photos are measured |
| 0028 | Document reading also copies what the document was for (`purpose`) into the parser's message; the OCR text is kept and shown in the Inbox | The whole OCR text to the parser; one step from OCR text to lines; item lists only | The category comes from what was bought, not only the shop's name; the parser keeps short messages; works for invoices and bills too |
| 0029 | Invoices and bills are read from photos and PDFs (a digital PDF's own text, a scan's pages through the OCR model); the total is the amount to pay; a bill is dated on its due date, even ahead; the issuer is never the customer | The issue date; no future dates; always OCR a PDF | A direct debit matches the bill already recorded; exact text where the PDF has it |
| 0030 | The Regole form writes `rules.yaml` back in place (ruamel.yaml round trip, `.bak` kept); `config/` is mounted read-write | Rule overrides in the database; mounting only `rules.yaml` writable; re-dumping with PyYAML | One source of truth the user can still edit by hand; comments survive |
| 0031 | No web search in the chat; general knowledge labelled by code | Opt-in self-hosted SearXNG; a hosted search API | Invariant 4 kept: no query leaves the PC; news and prices must not drive a passive plan |
| 0034 | Lodestar's look is direction "D" (warm neutrals, clay accent, Plus Jakarta Sans) as shadcn-style theme tokens for light and dark; the font is bundled; the pages' Tailwind palette classes are remapped to D until each page moves onto the tokens (v0.7) | Calm zinc and indigo; fintech slate and violet; warm terracotta and Nunito; leaving the pages cold until restyled | Chosen by the user from screenshots of the real app; tokens make dark mode a values swap; no request leaves the PC |
| 0035 | The Telegram relay is one Lambda function behind its function URL with a DynamoDB queue (TTL 30 days); photos stay on Telegram as `file_id`s; it replies in the webhook response and holds no bot token; `eu-central-1` (amends ADR 0003) | SNS; SQS; API Gateway; S3 for files; Milan | Free for good, fewest pieces, the token stays on the PC, nothing lost while the PC is off |
| 0037 | Each model names its own OpenAI-compatible server and reasoning effort; a plain name uses `llm.base_url`, Ollama stays the default (#273) | One address for everything; a proxy; engine-specific clients | Chat and parsing on a faster engine while embeddings and OCR stay on Ollama; old settings unchanged |
| 0036 | An invalid config or a failed database update opens the app in error mode (health and page name the file and field; nothing else runs); the database is copied before a schema update and migrated with foreign keys off (#259) | Stopping the app (a restart loop in Docker); starting with the last valid config | The user sees what is wrong on the page; data is safe across updates |
| 0033 | The plan interview on Piano is a fixed workflow: code writes each question, its suggestion and why; the model only classifies the answer and copies the user's words, which code reads and checks; resumable through the checkpointer; a first start without `config/` copies the example and opens it | The model writing the questions; a ReAct agent; accounts only from `accounts.yaml` | Passive and repeatable by construction; no invented values; a new user never edits YAML |
| 0032 | A typed plan proposal builds `plan.md` and the plan's config files in code; Piano previews the diff and "Applica" writes them (checked, `.bak` kept, comments merged) | The model writing the files; a free-form plan; the plan in the database | Numbers stay code-computed and reviewed; the template stays what the rules engine knows |

## 14. Risks and open points

**The biggest risk is scope: seven phases is a lot for a side project, so each phase must be usable on its own.**

| Risk                              | Impact                        | Mitigation                                                                              |
|-----------------------------------|-------------------------------|-----------------------------------------------------------------------------------------|
| Scope creep stalls the project    | No working app                | Phases ship independently; v0.1 + v0.2 already replace the Sheet and Form               |
| Small models mis-parse messages   | Wrong ledger lines            | Drafts always reviewed; eval set gates prompt/model changes; few-shot from similar rows |
| Data loss (one SQLite file)       | All history lost              | Catch-up local backups from v0.1; restore tested with a fake DB                         |
| Telegram buttons add complexity   | v0.2 slips                    | Telegram approval is optional; web Inbox is the required path                           |
| MOT/Borsa Italiana scraper breaks | Stale bond prices             | Manual price entry fallback; stale-price warning after 7 days                           |
| Docker + GPU + Windows friction   | Slow setup                    | Ollama stays native; containers only reach it over HTTP                                 |
| Model swapping in 16 GB VRAM      | Slow responses                | One model per job batch; keep the parser model loaded during Inbox work                 |
| Agent drifts into market advice   | Breaks your passive principle | System prompt + output post-check + a dedicated eval case set                           |
| Plan and `rules.yaml` diverge     | Agent checks the wrong rules  | Each rule names the plan section it comes from; plan changes trigger a rules review     |

**Open points (decided later, not blocking v0.0–v0.2)**

- ~~VLM for receipts (Ovis-class, ≤ 8B), picked in v0.4 with its own eval set~~: GLM-OCR then the parse model (ADR 0027, #140).

- Which categories count as “discretionary” for the €700 cap: proposed in plan §6.7, to confirm and set in `categories.yaml` before v0.5.

- Instrument policy file: derived from plan §6.4, §6.5 and §6.9 before v0.5.

- Off-site backups (e.g. `age`-encrypted S3), dropped from v0.2 by ADR 0019.

- When to build the AWS relay; until then Lodestar must run at least once every 24 h.

- ~~Exact format of Intesa and Fineco XLSX exports~~: in §5 → Bank exports (#133).

- ~~Web search for the chat (ADR 0021)~~: none (ADR 0031).

- Whether the 7 sheets contain rows in “LOG EU” or “DA COPIARE” missing from the main log (checked by the importer in v0.1).

## 15. Handoff to Claude Code

**Claude Code builds Lodestar as a normal project: it writes the code, Luca reviews and merges the PRs, and no teaching mode is needed.** Its job is to have all the context it needs in the repo itself.

**What goes into the repo before the first coding session**

- This document as `docs/design.md`, with its diagrams in `docs/img/`.

- `CLAUDE.md`, `CONTEXT.md` and ADRs 0001–0014, generated from this document (§12, §13).

- `config.example/` with a fake persona; Luca's real `config/plan.md` and the xlsx stay local and git-ignored.

**First session**

1.  Open the repo in Claude Code; it reads `CLAUDE.md` automatically.

2.  Ask it to read `docs/design.md`, then create the v0.0–v0.2 GitHub milestones and issues from the §11 checklists.

3.  Implement v0.0 issue by issue: plan mode first, tests first, one PR per issue.

**Rule for later changes:** when a decision changes, update this document and add a new ADR in the same PR, so the design and the code never diverge.
