# Piano

Your [plan](../../../CONTEXT.md#plan) at work: each rule from `rules.yaml` checked against the ledger, what's due, the next P3 order, and an agent you can ask about it. The plan itself is your `plan.md`; how to write the rules is in [rules](../configuration/rules.md).

Lodestar is passive by design: suggestions follow only the plan's calendar, thresholds and your instrument policy. Prices, trends and news never trigger anything.

The page has two levels:
- **Always in view:** the example-plan notice, the interview while it's open, the proposal while one is waiting, the rule cards and "Prossimo ordine P3". "Costruisci il piano" and "Modifica regole" sit top right.
- **Below, in tabs:** "Traiettoria", "Spese pianificate", "Ultimo riepilogo mensile", "Chiedi al piano" and "Politica degli strumenti". The chosen tab is kept in the address (`?sezione=spese`, `riepilogo`, `domande` or `strumenti`; "Traiettoria" is the default), so a reload or a shared link opens the same one.

## Rule cards ("Regole del piano")

One card per rule, with the numbers behind its status, "Verificate al …" and a link to its plan section ("Piano §5.2").

| Status | Badge | Meaning |
|---|---|---|
| `ok` | "In regola" (green) | the rule holds |
| `warning` | "Attenzione" (amber) | close to the limit, or something is due |
| `breach` | "Fuori regola" (red) | the rule is broken |
| `not_evaluated` | "Non verificata" (grey) | the data it needs is missing; the card says why |

Reasons for "Non verificata": "Nessuna entrata il mese scorso", "Serve almeno un mese completo di spese", "Nessun punto della traiettoria per oggi", "Il conto non ha ancora movimenti", "Manca la data prevista per la casa in buckets.yaml", "Verifica in arrivo".

How each rule decides, in short (details per kind in [rules](../configuration/rules.md)):
- "Tetto spese discrezionali": `ok` up to 90% of the cap, `warning` up to the cap, `breach` over it.
- "Liquidità su …": `breach` below the minimum, `warning` above the maximum.
- "Tasso di risparmio": `warning` below the target, never `breach`.
- "Fondo emergenza": `breach` when it covers too few months.
- "Mai toccare P2 e P4": `warning` on any money out of them this month.
- "Revisione P4": `warning` once the threshold is crossed; P4's value isn't shown.
- "Traiettoria …": `warning` when more than the margin under the trajectory.
- "Valvola di sicurezza", "Eccedenza di fine trimestre", "Versamenti del mese": what this month's transfers should be, and whether they happened.
- "Ordine trimestrale": `warning` while due, `breach` if the order month ended without an order.
- "Reinvestimento scadenze": `warning` within the window or if reinvested late, `breach` if not reinvested.
- "Orizzonte P3": `breach` if a bond matures after the house date.

The Chat page's rule citations open this page at the rule's card.

## "Modifica regole"

The form opens in a dialog. Edit the rules' values without touching YAML: thresholds, amounts, days, months, dates, the reduced contributions, trajectory points ("Aggiungi punto", "Rimuovi") and the savings-rate %.
- Accounts, buckets and instruments are shown but not editable here, and a rule's kind, order and plan section can't change. For those, edit `rules.yaml`.
- "Salva regole" checks the rules as at startup, keeps the old file in `config/.backups/`, and writes `rules.yaml` keeping your comments and layout. The new rules apply at once, without a restart.
- Errors: "Serve un numero intero.", "Ogni punto vuole una data e un importo.", "Valore non valido per questa regola.". "Le regole non corrispondono a rules.yaml: ricarica la pagina." means the page no longer matches the rules Lodestar has loaded (for example after a restart with a changed `rules.yaml`).

## "Costruisci il piano"

The plan interview builds your plan without editing any file. Press "Costruisci il piano" (top right) and "Inizia".

- **One question at a time**, about 25 in all, grouped as Profilo, Obiettivi, Flussi mensili, Fondo emergenza (P2), Casa (P3), Lungo termine (P4), Spese, Spese pianificate and Avvertenza. Questions that don't apply are not asked (the deposit account only if P2 holds one; the short bonds' countries only if P2 holds them).
- **Each question has a suggestion and why**, computed by code, never by a model: your average monthly income and spending from the ledger (last 12 complete months), P3's value and cash today, the monthly P3 contribution that reaches the target by the house date (rounded up to €10), what's left for P4 (rounded down to €50), the discretionary categories' average for the cap (rounded up to €50), the savings rate your contributions give (rounded down to 5%), bonds registered under Portafoglio that mature before the house, and the template's values (13 payments, 6 months, XEON, VWCE, €10,000 for the P4 review).
- **"Usa il suggerimento"** takes it as it is; **"Invia"** sends your own words ("1.800", "giugno 2031", "Banca Nuova, è un conto postale"). The local model (`models.chat`) only reads your answer: code turns your words into amounts, dates and rates, and refuses any value you didn't write. A partial change keeps the rest of the suggestion ("sì, ma il lotto minimo è 1.000"). You can answer in a full sentence: "Mi chiamo Giulia Prova" stores "Giulia Prova", "un'auto da 8.000 a marzo 2028" stores "auto", 8.000 € and "marzo 2028". Goals and notes are kept exactly as you wrote them.
- **If an answer can't be read**, the same question comes back with the reason, for example "Non riesco a leggere un importo in «tanti»", "Deve essere un numero tra 1 e 28", "Il titolo scade dopo la data della casa", "I due titoli devono essere di due paesi diversi". An answer that times the market ("compro quando la borsa scende", "dipende dal mercato") is refused, even with a number in it: "Il piano segue il calendario, non l'andamento dei mercati: riscrivi senza riferimenti ai prezzi".
- **Limits:** amounts are in euros; the house date can be a month and year ("giugno 2031" means 30/06/2031) and must be in the future; a bond's maturity needs the day; bonds must be Italian, German, French or Spanish government bonds (the country comes from the ISIN); the ETFs are VWCE or SWDA; categories must exist in `categories.yaml`.
- **New accounts:** name a bank, broker or deposit account that `accounts.yaml` doesn't have and the proposal adds it on "Applica" (the liquidity account as P1 and the default for messages, the broker as P3, the deposit account as P2).
- **"Salta"** leaves out an optional question (salary day, about you, goals, planned expenses); **"Indietro"** reopens the last answer; **"Ricomincia da capo"** deletes every answer, after you confirm in a dialog.
- **It resumes:** the answers are kept in `data/lodestar.db`; close Piano or restart the app and "Costruisci il piano" continues where you were.
- **One question at a time:** each answer names the question it answers. If another one is current by then (a slow answer, or Piano open in a second tab), it's not applied: "La domanda è cambiata: ecco quella attuale." and the current question appears.
- **It ends in the proposal** below ("Proposta di piano"): nothing is written until "Applica".
- If the model is off, "Invia" says "Il modello non risponde"; "Usa il suggerimento", "Salta" and "Indietro" still work.
- **Example plan:** on a first start without `config/`, Lodestar copies `config.example/` so it can start, says "Stai usando il piano di esempio" on Piano and opens the interview at once. Applying a proposal removes the notice. The example's other accounts and categories stay until you change them.

## "Proposta di piano"

A plan proposal is a draft of your whole plan: your answers (income, spending, the house date and target, the two bond countries, the monthly contributions, the discretionary categories, the planned expenses). It shows at the top of Piano only while one is waiting. The plan interview ("Costruisci il piano", below) fills it for you; a script can also send one with `POST /api/plan/proposal`.

- **Nothing changes until you press "Applica".** The card lists the seven files the proposal would write (`plan.md`, `accounts.yaml`, `buckets.yaml`, `rules.yaml`, `instrument_policy.yaml`, `categories.yaml`, `settings.yaml`), each "cambia" or "invariato". Open a changed one to see its lines removed (red) and added (green).
- **Code computes every number**, never a model:
  - P1 range: the minimum is a month of spending, the maximum adds a month of net income, and the surplus rule keeps the midpoint (each rounded to €100);
  - safety valve: each monthly contribution halved;
  - P3 trajectory: today's value plus the monthly contribution, at each 31 December and at the house date; the warning is 6 months of P3 contributions;
  - emergency fund: months of spending × average spending; surplus goes to P3 until the last 31 December at least a year before the house date, then to P4.
- **Spending:** the numbers use your monthly average from the ledger (over the fund's averaging months). Until the ledger has a full month, they use the spending you estimated, and the card says so.
- **What P2 may hold:** the money-market ETF XEON, a deposit account you name ("conto deposito", from `accounts.yaml`), and government bonds maturing within 12 months.
- **Your files are merged, not replaced:** your comments and layout stay; `accounts.yaml` only gets the new accounts you named (a new liquidity account becomes the default for messages that name none); in `categories.yaml` only the `discretionary` flags change, in `settings.yaml` only `plan_agent.disclaimer`. `plan.md` is written from Lodestar's template, in English.
- **"Applica"** checks the new files exactly as at startup, keeps the previous ones in a dated folder under `config/.backups/` (the last 20 saves), writes the ones that change, all or none, and uses them at once, without a restart. If the app stops in the middle, the next start puts the previous files back and the proposal is still waiting: press "Applica" again. Planned expenses that "Spese pianificate" doesn't have yet (matched by name) are added; none is ever deleted.
- **"Non si può applicare"** lists what stops it, for example an account or category that isn't in your config; "Applica" stays off. "La proposta di piano non supera i controlli: correggi i problemi indicati e riprova." means the check failed when applying.
- **"Scarta"** drops the proposal; nothing is written. A new proposal replaces the one waiting.

## "Chiedi al piano"

The [plan agent](../../../CONTEXT.md#plan), in the same chatbot layout as the Chat page: ask a question about the plan ("Cosa devo fare questo mese?", prefilled in the message box), up to 500 characters, and send it with Enter or the arrow ("Chiedi"). Your question shows as a bubble, then the agent's steps and its answer next to the star.
- It reads your data with seven read-only tools (rules, next P3 order, ledger, portfolio, planned expenses, plan sections, instruments), and shows one line per tool while it works.
- The answer lists the rules and plan sections it used ("Regole: …", "Piano §…").
- Code checks it as on the Chat page: every figure must come from a tool, no market-timing language; one rewrite, then it's withheld. The same limits apply: `plan_agent.max_tool_calls` (8), `tool_timeout_s` (15 s), `answer_timeout_s` (180 s). It ends with `plan_agent.disclaimer`.
- While it works, the arrow becomes **"Interrompi"**: it stops the answer, on the server too, and says "Risposta interrotta". A dropped connection says "Connessione persa: riprova.".
- It doesn't keep a conversation or search the course material: for that, use [Chat](chat.md).

## The trajectory

**"… è in linea con la traiettoria del piano?"** (with the bucket's name) plots the bucket of the `trajectory` rule at each month end (today for this month), from your first month in the ledger, against "Traiettoria del piano": straight lines between the rule's points, dashed. The band "Margine prima dell'avviso (…)" shows how far below it can go before the warning.
- Values are computed as on Portafoglio. Positions without a price count at cost ("Alcune posizioni non avevano ancora un prezzo: valutate al costo d'acquisto.").
- Without the rule: "Nessuna regola di traiettoria in rules.yaml."

## "Spese pianificate"

[Planned expenses](../../../CONTEXT.md#plan): known future costs, such as a new car or a wedding. "Nuova spesa" and "Modifica" open the form in a dialog.
- "Nome", "Importo", "Data prevista" (empty: "da definire") and "Nota".
- Status "Pianificata", "Fatta" or "Annullata", with "Modifica", "Fatta", "Annulla" and "Ripianifica". They can't be deleted: cancelled ones stay as a record.
- **Due soon**: "entro 60 giorni" when planned and dated within 60 days, "in ritardo" when past the date.
- Sorted: planned by date, then undated, then done, then cancelled.

They appear in the digest's "Da fare" list and get an alert when due soon; the agents can read them. They don't change any rule status. Load many at once with `make import-planned` ([data files](../configuration/data-files.md)).

## "Prossimo ordine P3"

The next [quarterly order](../../../CONTEXT.md#investments): one bond bought at the end of January, April, July and October.
- **When**: "Entro il …", the end of the current or next order month, with its status.
- **Cash**: "Liquidità P3 sul broker: …" = P3's share of the contributions, plus surpluses sent to P3, coupons, sales and redemptions, minus P3 purchases, counted from the balance you read (`cash_from`).
- **Which bond** ([pick](../../../CONTEXT.md#plan)), from your instrument policy's pair of countries, only bonds maturing on or before the house date, the furthest maturity in the chosen country:
  - "Reinveste un titolo scaduto nello stesso paese: …" when a matured bond is waiting to be reinvested;
  - otherwise "Alterna con l'ultimo ordine: ora …", or "Primo ordine dell'alternanza: …";
  - within the last months before the house date: "Meno di un anno alla casa: tutto su …";
  - none fits: "Nessun titolo della coppia scade entro la data prevista per la casa".
- **How much**: "Da comprare: … nominali, circa …", in whole lots ("Solo lotti interi da … nominali"), estimated at the last price or at par if there's none. "Resta per il prossimo trimestre: …".
- "Ordine limite; cerca il titolo per ISIN."

Prices only estimate the cost: they never change which bond is picked or when.

## "Politica degli strumenti"

Your `instrument_policy.yaml`, read-only: what each bucket may buy ("Titoli di stato", "cedola fissa", "rimborso unico a scadenza", "prezzo sotto …", "scadenza entro la data prevista per la casa"), "In valutazione", "Sotto un anno alla casa" and "Mai comprare". It's the only universe the agents may suggest from. See [instrument policy](../configuration/instrument-policy.md).

## The monthly digest ("Ultimo riepilogo mensile")

The [monthly digest](../../../CONTEXT.md#plan), built by code once a month:
- **When**: on the 1st, or at the first start after it if the PC was off. The check runs 3 minutes after startup and then every hour.
- **What**:
  - "I cinque numeri": P1's liquidity, the contributions of the month just closed, net worth, P3 against its trajectory, discretionary spending of the month just closed;
  - "Regole da guardare": the rules not `ok`, or "Tutte le regole sono in regola ✅";
  - "Da fare a …": the P3 order, coupons, maturities, planned expenses, the contributions, and in January the house-date review;
  - a short explanation by the plan agent, left out if the model is down or the explanation fails the checks;
  - the disclaimer.
- **Sent once**: it's stored first and marked sent after Telegram accepts it; a failed send is retried every hour. With Telegram off, it's only stored.

The card shows the latest digest with "Inviato su Telegram il …" or "Non inviato su Telegram (preparato il …)". It is the same text as on Telegram, formatted for the page: the month as a heading, each section title in bold above its list, the five numbers as a numbered list. Before the first one: "Il primo riepilogo arriva il 1° del mese, su Telegram e qui."

## Alerts

[Alerts](../../../CONTEXT.md#plan) are short Telegram messages written by code (no model), starting with 🔔, when something needs you. They're checked at startup and then every hour, only with Telegram on. Each kind can be switched off in `settings.yaml → alerts`.

- Eight kinds: safety valve, missing contributions, quarterly P3 order due, coupon received, maturity within 30 days, P4 review, planned expense due, any other rule in breach. Texts and triggers are in [alerts](../reference/alerts.md).
- **Each event is sent once**: it's remembered after a successful send, and a failed send is retried the next hour. A rule still in breach alerts again once a month.
- Nothing reacts to prices.
- Alerts appear only on Telegram, not in the app: the rule cards on this page show the same states.
