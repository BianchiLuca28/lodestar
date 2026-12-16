# Lodestar

A personal ledger and plan checker for one person: money movements between their accounts, the buckets their savings are split into, and the rules of their written financial plan. UI labels are Italian; the Italian label follows each term.

## Ledger

**Transaction** (_Movimento_):
One movement of money on a given date: a positive amount, a category, and at least one of a source account and a destination account.
_Avoid_: entry, record, line, expense (an expense is one direction of a transaction)

**Account** (_Conto_):
A place where the user's money sits: a bank account, a broker, cash, a postal account. Each belongs to one bucket.
_Avoid_: wallet, balance

**Direction**:
What a transaction does, derived from its accounts: only a source account = **expense** (_uscita_); only a destination account = **income** (_entrata_); both = **transfer** (_trasferimento_). Never stored.
_Avoid_: type, sign

**Refund**:
An income in the same category as the expense it compensates (a friend paying back their share, a returned item). Not linked to the original transaction.
_Avoid_: reimbursement record, storno line

**Category** (_Categoria_) / **Subcategory** (_Sottocategoria_):
The user-configured classification of a transaction, e.g. "🍸 Cibo fuori / Bevute" / "Pizzeria". Subcategories belong to exactly one category.

**Discretionary category**:
A category flagged in config as optional spending; their expenses count towards the monthly discretionary cap.

**Discretionary spending** (_Spese discrezionali_):
Expenses in discretionary categories in a month, minus the refunds in those same categories (never below zero). Compared with the cap from `rules.yaml`.

**Savings rate** (_Tasso di risparmio_):
(Income − expenses) ÷ income for a month, or over the last 12 months. Every income line counts as income, refunds included (as in the original Sheet); transfers and lines excluded from stats never count. No income, no rate. The plan's monthly target is the `savings_rate` rule; Panoramica marks the months below it.

**Tag**:
A free label grouping transactions across categories, typically a trip ("Vacanza Zante - 2026").

**Trip** (_Viaggio_):
A period in which every new draft gets the trip's tag by default, opened with `/viaggio` and closed with `/fine` or by expiry (14 days unless the user gives the days; the bot says when it expires). Opening the same trip again extends it. What counts is when a message was sent, not when it was parsed. A trip's total is the spending, net of refunds, of every transaction whose tag starts with "Vacanza" (any case); its dates are the first and last of those transactions.

**Excluded from stats**:
A flag that keeps an extraordinary transaction (inheritance, internal movements tied to an investment) out of income, expense and savings-rate figures while still moving balances. A whole category can be left out the same way with `stats: false` in `categories.yaml` (e.g. investment purchases: buying an ETF is not spending).

**Source**:
How a transaction entered the ledger: manual, telegram, receipt, bank_xlsx, import, adjustment.

**Initial import** (_Importazione iniziale_):
The one-time seeding of an empty ledger from a file (the 7-sheet XLSX or a flat CSV), through one loader per format. Its rows get source `import`; afterwards the file is no longer needed.
_Avoid_: sync, re-import

**Cash net worth** (_Patrimonio liquido_):
The sum of all account balances on a date, from the ledger only: transfers leave it unchanged, excluded lines and adjustments move it. The cash part of net worth.
_Avoid_: wealth, assets

**Net worth** (_Patrimonio_):
Cash net worth plus the positions held on a date, each at its newest price on or before that date (bonds at nominal × price ÷ 100); a position with no price yet counts at its purchase price, and the chart says so. Shown at each month end on Panoramica as cash and investments stacked; P4's investments follow the P4 toggle. Buying a position moves money from cash to investments: only price changes move the total.
_Avoid_: wealth, assets, portfolio value (that is the positions alone)

**Balance check** (_Verifica saldo_):
The user's real balance of one account on one date, compared with the balance computed from the ledger.

**Adjustment** (_Rettifica_):
A transaction created on purpose to close the gap found by a balance check or a data migration.

## Input

**Inbound message**:
A raw Telegram update (text, photo, document or button press) as received by the local poller (v0.2) or the relay (later), before any interpretation. One that keeps failing to be read is **failed** after 3 tries: handled, so it never blocks the next ones, and listed in the Inbox ("Messaggi non letti") until the user retries or dismisses it (#252).

**Relay**:
The cloud queue that holds inbound messages until the user's PC collects them.

**Draft** (_Bozza_):
One or more proposed transactions produced from an inbound message, a bank import or a receipt, waiting for the user to approve, edit or reject. Only approval turns a draft into transactions.
_Avoid_: suggestion, pending transaction

**Correction** (_Correzione_):
A Telegram reply to a pending draft's message ("no, era contanti"). The parser reads it with the original message and the current lines, and the result becomes the draft's next version; earlier versions are kept.
_Avoid_: edit (that is the Inbox), retry

**Fallback subcategory**:
The subcategory “Altro”, used when no more specific subcategory fits and the category allows it (lists “Altro” or lists no subcategories); otherwise the subcategory stays empty.
_Avoid_: default, generic

**Date words** (_Parole della data_):
The words of a message that say when something happened ("ieri", "giovedì", "il 2 novembre"). The parser copies them verbatim; code turns them into a date relative to the message's send day.

**Example index**:
Embeddings of past transactions' notes, searched to give the parser the 5 most similar past transactions as few-shot examples. A rebuildable cache of the ledger: filled from existing transactions and kept in step with every approval and every later edit, so corrections become the parser's habits.
_Avoid_: memory, training data

**Bank import** (_Importazione estratto conto_):
An XLSX statement uploaded in the Inbox for one account: each movement not already recorded becomes a draft (source `bank_xlsx`) tied to the import, and a report says what was read and what was skipped and why (already in the ledger, already in the Inbox, not booked yet, already recorded as a trade), with the bank's final balance when it states one, offered as a balance check. Already recorded means: the same account, amount and direction within ±2 days, in the ledger, in a pending draft, or in an imported draft the user rejected. Uploading the same file twice adds nothing. The file itself is not kept.
_Avoid_: initial import (that is the one-time seeding from the Sheet), sync

**Bank format** (_Formato banca_):
How one bank lays out its export, written as a column map: the header that identifies it, the date column, the amount (one signed column, or money in and money out), the note and details, and the values that make a row one to skip, plus how dates and amounts written as text read. Built in (Intesa Sanpaolo, Fineco) or saved by the user once for another bank, in “Nuovo formato”, with the local LLM's guess at the columns (#144). Read by code; the LLM never reads amounts (ADR 0024).
_Avoid_: parser, template

**Category suggestion** (_Categoria suggerita_):
The category and subcategory the local LLM proposes for an imported bank line, from the bank's description, the bank's own category as a hint and the most similar past lines. Suggested in the background after the upload; until then the line is “in categorizzazione”. Validated in code and only ever a draft version: the user approves or changes it, and a user's edit made first wins (ADR 0025).
_Avoid_: auto-categorisation, rule

**Trade proposal** (_Operazione da registrare_):
A draft from a broker's export for a purchase, sale or redemption no recorded trade accounts for. It is never approved as a plain line: the user records it as a **Trade** with the trade form, prefilled from the proposal (side, instrument, quantity; a redemption sells at 100), and the draft is approved with it. Coupons, dividends and the securities account's stamp duty are not proposals: they are drafted as ordinary lines with their category (ADR 0026).

**Document reading** (_Lettura del documento_):
What a receipt, an invoice or a bill says, from a photo or a PDF (ADR 0029): the merchant (the issuer, never the customer), the date (a bill's due date when printed), the total (the amount to pay), when printed the payment (card or cash), and the purpose, a few words on what was bought or paid for (ADR 0028). An OCR model transcribes the photo and the parse model copies the fields; code checks that the total is one of the amounts printed and that the date is a past date (ADR 0027). Line items and VAT are not read as values. A reading becomes a draft, never a transaction directly. The text the OCR model read is kept with the photo.
_Avoid_: receipt reading (receipts are one kind of document)

**Receipt draft** (_Bozza da scontrino_):
A draft (source `receipt`) made from a receipt photo sent on Telegram or uploaded in the Inbox: the reading is written as the message the user would send, caption first, and parsed like one, so the caption can change the account or split the bill. Flagged for review when its lines don't add up to the receipt's total or day. A photo whose total can't be read gets a reply, never a draft.

**Possible duplicate** (_Possibile duplicato_):
A draft whose line resembles an existing transaction (same account and amount, close date) and needs an explicit decision.

## Plan

**Plan** (_Piano_):
The user's written financial plan, a markdown document the agent reads for context.

**Plan proposal** (_Proposta di piano_):
A draft of the whole plan as typed answers (profile, flows, emergency fund, house, long term, spending, planned expenses, disclaimer). Code builds `plan.md` and the plan's config files from it; Piano previews them as diffs and only "Applica" writes them (ADR 0032). One proposal is pending at a time.

**Plan interview** (_Costruisci il piano_):
The questions on Piano that fill a plan proposal, one at a time, each with a suggestion code computes and why. The model only reads the answers; code checks every value against the user's words (ADR 0033). It resumes where it was left, and a first start without `config/` opens it at once.

**Plan agent** (_Chiedi al piano_):
The agent on Piano that answers questions about the plan (“Cosa devo fare questo mese?”) from read-only tools. Every figure it writes must come from a tool result, it never comments on markets, and its answers end with the plan's disclaimer (`settings.yaml → plan_agent.disclaimer`).

**Chat agent** (_Chat_):
The agent on the Chat page that answers any question about the ledger, the plan, the portfolio and the knowledge base, with the plan agent's tools plus `search_knowledge` and the same checks. Its sources are cited: course passages as numbered references with file and pages, ledger rows by date, rules and plan sections. An answer that cites nothing is labelled **general knowledge** (_conoscenza generale_).
_Avoid_: assistant, bot (the bot is the Telegram side)

**Thread** (_Conversazione_):
One chat conversation: its questions and checked answers, kept between restarts. The chat agent sees its earlier turns, trimmed to fit the model's context; the Chat page shows them all. Titled by its first question until renamed.
_Avoid_: session, chat (the chat is the page)

**Monthly digest** (_Riepilogo mensile_):
The plan's five numbers, the rules not ok and what is due this month, computed in code and sent on Telegram once a month, on the 1st or the first start after it; the plan agent adds a short explanation when the model answers. The numbers that a month decides (contributions made, discretionary spending against the cap) are about the month just closed; the rest are as of the day it is built. The latest one is shown on Piano.
_Avoid_: report, newsletter

**Event alert** (_Avviso_):
A short Telegram message, written by code, when something in the plan needs action: one of eight kinds (safety valve, contributions, quarterly P3 order, coupon received, maturity, P4 review, planned expense, rule breach), each switchable in `settings.yaml → alerts`, each event sent once. Nothing else is pushed, and nothing reacts to prices.
_Avoid_: notification (for this one thing), push

**Bucket** (_Pilastro_):
A container of money with one purpose, horizon and risk level (e.g. liquidity, emergency fund, house, long term). Has a target amount and a monthly contribution.
_Avoid_: pillar (in code), pot, envelope

**Bucket value and status** (_Valore e stato del pilastro_):
A bucket is worth the cash of its accounts (accounts.yaml) plus the market value of the positions whose instrument is in it (at cost while unpriced). Its status against the target in buckets.yaml: a range gives below, ok or above (P1); months of spending is ok when the value covers that many months of average spending over the last 12 complete months (P2); an amount shows progress and takes its status from the trajectory (P3); no target, no status (P4).

**Trajectory** (_Traiettoria_):
A bucket's projected value at some dates, copied from the plan into the `trajectory` rule's `points`. Between two points the projection is a straight line; before the first or after the last there is none. Below the trajectory means more than `warning_below` under it.

**Rule** (_Regola_):
A measurable check derived from the plan or set by the user, with thresholds in config (e.g. discretionary spending ≤ €700/month).

**Rule status**:
The result of evaluating a rule now: ok, warning or breach, with the numbers behind it; `not_evaluated` with a reason when the data it needs is missing or the kind is not checked yet.

**Safety valve** (_Valvola_):
The rule that halves next month's contributions when the liquidity account falls below its threshold.

**Surplus** (_Eccedenza_):
At a quarter end, what the liquidity account holds above the amount to keep, when it is over the rule's threshold; it moves to the destination bucket valid on that date.

**P3 cash** (_Liquidità P3_):
The money on the broker waiting for the next P3 order: P3's share of the contributions, surpluses sent to P3, coupons, sales and redemptions, minus P3 orders, counted from a balance the user read (`cash_from`).

**Pick** (_Titolo da comprare_):
The bond the next P3 order buys, computed in code from the plan's alternation rule (ADR 0016): the country after the last order's, or the matured bond's to reinvest it; never from prices or yields.

**Contribution** (_Versamento_):
The planned monthly transfer from the liquidity account into a bucket.

**Planned expense** (_Spesa pianificata_):
A known future expense with an amount and an optional expected date (e.g. replacing the car). Planned, done or cancelled; "due soon" when still planned and dated within 60 days, or past its date.

**Digest** (_Riepilogo mensile_):
The monthly Telegram summary of rule status and the plan's key numbers.

**Alert** (_Avviso_):
A Telegram message sent when a specific rule changes status or something becomes due.

## Investments

**Instrument** (_Strumento_):
A security the user can hold: ETF, government bond, money-market ETF. Has an asset class, a tax rate and a price source.

**Price source** (_Fonte del prezzo_):
Where an instrument's price comes from: yfinance (with its Yahoo symbol, e.g. VWCE.DE), Borsa Italiana (by ISIN; Tradegate was dropped on 29/11/2026), or manual entry. Imported instruments start as manual.
_Avoid_: provider (in UI), feed

**Price** (_Prezzo_):
An instrument's closing price on a day: € per unit for ETFs, % of nominal for bonds. One per day; the user's own price for a day beats a fetched one. Older than a week, it is shown as not up to date.

**Trade** (_Operazione_):
A buy or sell of an instrument on a date, with quantity, price, accrued interest (bonds), fees and, on a sale, the taxes the broker withheld. Each trade has a matching cash line: value + accrued interest, out of the account for a buy, into it for a sale, excluded from stats. Fees and withheld taxes are separate expense lines that count as spending (categories from `settings.yaml → portfolio`). The trade owns these lines (ADR 0023): Movimenti shows them read-only, and editing or deleting the trade rewrites or deletes them.

**Position** (_Posizione_):
The quantity of an instrument currently held, derived from trades (accounts added together). Fully sold, it leaves Portafoglio's positions; its trades stay. Valued at its last price; with no price yet, at cost.

**Average cost** (_Prezzo medio di carico_):
A position's weighted average purchase price, fees and accrued interest excluded. A buy blends its price in; a sell lowers quantity and cost in proportion and leaves the average unchanged.

**Market value and P/L** (_Valore e P/L_):
Value is quantity × last price (bonds: nominal × price ÷ 100); P/L is value minus cost at average cost, in € and as a % of cost. Unrealized only: gains on past sells and taxes are not included. P4's value and P/L can be hidden in Portafoglio.

**Coupon** (_Cedola_):
Periodic interest paid by a bond, received net of tax as an income to the broker account, excluded from stats. Coupons in P3 are never spent; they go into the next quarterly order. Gross = nominal × the coupon's yearly rate ÷ payments per year; net = gross minus the instrument's tax (12.5% for government bonds).

**Bond calendar** (_Scadenze e cedole_):
Portafoglio's forecast for the bonds held: each one's maturity and the coupons due in the next 12 months, gross and net. Not a record: a coupon received is entered as a ledger line. A bond still held after its maturity is "matured" (_scaduto_) until its redemption, a sale at 100, is recorded.
_Avoid_: coupon schedule (that is the bond's coupon dates)

**Coupon kind** (_Tipo di cedola_):
How a bond pays its coupons: **fixed** (one yearly rate on set dates), **zero** (no coupons: BOT, CTZ, zero-coupon Bund; the return is the gap between price and 100) or **step-up** (rates rising from set dates). Not filled in yet, a bond is "to complete" (_da completare_); a zero-coupon bond never is. A step-up coupon pays the rate accrued over its period, so the coupon paid on a step's date still pays the previous rate.
_Avoid_: coupon type (in code), rate 0 for zero-coupon

**Accrued interest** (_Rateo_):
Interest built up since a bond's last coupon, paid to the seller on purchase and recovered with the next coupon. Stored on the trade.

**Quarterly order** (_Ordine trimestrale_):
The single P3 bond purchase placed at the end of January, April, July and October, alternating Italian and German bonds (ADR 0016).

**Expected house date**:
The date P3 must be fully liquid by; every P3 bond matures on or before it. Set in config, reviewed every January.

**Instrument policy** (_Policy strumenti_):
The user's written list of instruments and constraints allowed per bucket, plus a blacklist; the only universe the agent may suggest from.

## Knowledge

**Knowledge base**:
The user's own reference documents (e.g. course notes) indexed locally and cited in chat answers. The PDFs and Markdown notes in `knowledge/`, split into **chunks** (passages of about 500 tokens, with their section and pages) and embedded locally; never committed.
_Avoid_: corpus, documents DB

**Manual**:
Lodestar's own user manual (`docs/manual`), indexed next to the knowledge base but kept apart from it, so the chat can answer questions about the app and cite the page. In git, written by the project, never the user's.
_Avoid_: help docs, docs (alone)
