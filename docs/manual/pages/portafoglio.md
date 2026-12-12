# Portafoglio

Your [buckets](../../../CONTEXT.md#plan) and investments: what each bucket is worth against its target, the positions you hold, the bonds' coupons and maturities, and the trades behind them. Every figure is computed by code from your trades, your ledger and the latest [prices](../../../CONTEXT.md#investments).

The page has two levels:
- **Always in view:** the four bucket cards ("Pilastri", with the P4 toggle next to the title), then the split chart and "Totali per pilastro" side by side.
- **Below, in tabs:** "Posizioni", "Scadenze e cedole", "Operazioni" and "Strumenti". The chosen tab is kept in the address (`?sezione=scadenze`, `operazioni` or `strumenti`; "Posizioni" is the default), so a reload or a shared link opens the same one.

Every form ("Aggiungi operazione", editing a trade or an instrument, "Aggiungi strumento", entering a price, "Registra il rimborso", completing a bond) opens in a dialog: Escape or "Annulla" closes it without saving.

## Buckets ("Pilastri")

One card per bucket in `buckets.yaml`, titled "P1 · …".
- **Value**: the cash of the accounts mapped to the bucket in `accounts.yaml`, plus the market value of the positions whose instrument is in it ("Conti … · Investimenti …"). A position with no price yet counts at what it cost.
- "Versamento mensile: …" when the bucket has a `monthly_contribution`.
- "Saldi e ultimi prezzi al …; senza prezzo un investimento vale quanto è costato."

**Status**, from the bucket's `target` in `buckets.yaml` ([buckets](../configuration/buckets.md)):

| Status | Badge | When |
|---|---|---|
| `ok` | "In linea" (green) | within the target |
| `below` | "Sotto" (red) | under it |
| `above` | "Sopra" (amber) | over a range's maximum |

How it's decided depends on the kind of target:
- **A range** (P1, `min`/`max`): below the minimum is `below`, above the maximum is `above`, otherwise `ok`. "Intervallo … – …"; with an `aim`, "Livello da mantenere: …" is shown but not judged.
- **Months of spending** (P2): the value must cover that many months of average spending, from the complete months before this one ("Copre 5,2 mesi di spesa su 6", "Spesa media: … al mese", "Servono …"). `ok` or `below`, never `above`. With no complete month yet: "Spesa media non ancora disponibile: serve almeno un mese completo." and no status.
- **An amount** (P3): "Obiettivo … · 42% raggiunto". With a `trajectory` rule, also "Traiettoria oggi: … (margine …)" and "Prossimo punto: … al …"; the status is `below` when the value is more than `warning_below` under the [trajectory](../../../CONTEXT.md#plan), `ok` otherwise, and none outside the trajectory's dates.
- **No target** (P4): "Nessun obiettivo: solo il valore." and no badge.

**"Come sono divisi i soldi tra i pilastri?"** shows each bucket's share of the total (cash plus investments), for the buckets worth more than zero. The percentages always add up to 100%.

## Positions ("Posizioni")

One row per [instrument](../../../CONTEXT.md#investments) you hold, accounts added together: "Quantità", "Prezzo medio", "Ultimo prezzo" (with its date), "Valore" and "P/L" in € and %.
- **Average cost**: a buy blends its price into the average; a sale lowers quantity and cost in proportion and leaves the average unchanged. Fees and accrued interest are left out.
- **Value** = quantity × last price. Bonds: quantity is the nominal and the price is % of nominal, so value = nominal × price ÷ 100. ETFs: units × € per unit.
- **P/L** = value − cost: unrealized only. Gains on past sales and taxes aren't included.
- **No price yet**: "al costo", the value equals the cost and P/L is "—".
- Fully sold, a position leaves the table; its trades stay.

"Totali per pilastro", in the summary next to the split chart, adds cost, value and P/L per bucket, with a "Totale" row.

## "Scadenze e cedole"

A forecast for the bonds you hold, not a record. A coupon you receive is entered as a ledger line (or comes from the bank import).

**"Prossime cedole"**: each coupon due in the next 12 months, up to maturity, with "Lorda" and "Netta" and a "Totale 12 mesi".
- Gross = nominal × yearly rate ÷ coupons per year; net = gross minus the instrument's tax (12.5% for government bonds).
- A step-up bond pays the rate of the period: the coupon paid on a step's date still pays the previous rate. A zero-coupon bond pays nothing.
- A bond without its coupon kind is listed as "Titoli senza tipo di cedola: completa i dati per vederne le cedole.", with "completa" to fill it in.

**"Scadenze"**: each bond's maturity, "tra N giorni" or "Scaduto". A bond still held after its maturity has **"Registra il rimborso"**: a sale at 100 of the whole nominal, dated on the maturity, prefilled in the trade form ("Controlla le imposte trattenute dal broker e inseriscile prima di confermare.").

## Trades ("Operazioni")

**"Aggiungi operazione"** records a [trade](../../../CONTEXT.md#investments):
- "Data" (not in the future), "Strumento", "Tipo" ("Acquisto" or "Vendita"), "Conto";
- "Nominale (€)" for a bond or "Quote" for an ETF, and "Prezzo" (bonds in % of nominal): more than zero, at most 4 decimals;
- "Rateo" (bonds only): accrued interest paid to the seller on a buy, received on a sale;
- "Commissioni": fees and stamp duty, which count as spending;
- "Imposte" (sales only): taxes the broker withheld.

"Continua" shows the preview, "Controvalore" and the lines that will be written to the ledger; "Conferma" saves.

**A trade writes its own ledger lines:**
- the cash line, value + accrued interest, out of the account for a buy and into it for a sale, excluded from stats;
- "Commissioni" and "Imposte" as separate expense lines, which count as spending (categories from `settings.yaml → portfolio`).

The trade owns them: Movimenti shows them read-only ("da Portafoglio"). "Modifica" on a trade replaces its lines; "Elimina" deletes the trade and its lines ("Eliminare l'operazione? Anche i suoi movimenti … verranno eliminati dal registro.").

Refused:
- selling more than you hold on that date, or than later sales need: "Vendi più di quanto possiedi a quella data (o di quanto serve a vendite successive)."
- deleting a buy a later sale needs: "Una vendita successiva ha bisogno di questo acquisto: elimina prima la vendita."
- deleting a trade whose line a balance check used.

A trade proposal from a bank import opens this form prefilled (see [Inbox](inbox.md)).

## Instruments ("Strumenti")

Each row has two buttons: a coin to enter a price by hand, and a pencil to edit the instrument.

**"Aggiungi strumento"**, at the top of the tab, adds a security to follow, even before you buy it:
- "Nome", "Ticker", "ISIN" (checked: 2 letters, 9 characters and a check digit), "Tipo" ("ETF azionario", "ETF monetario", "Titolo di Stato"), "Pilastro";
- "Fonte del prezzo": yfinance (needs the "Simbolo yfinance", as on Yahoo Finance, e.g. VWCE.DE), Borsa Italiana (by ISIN), or Manuale;
- for a bond, "Scadenza" (required) and "Tipo di cedola": "Fissa" (with "Cedola annua (%)", up to 20, and "Date cedola" as 15/05, 15/11), "Zero coupon", "Step-up" (at least two "Gradini"), or "Da completare".

The ISIN and the type can't be changed afterwards. Instruments from the initial import start as manual.

## Prices

| Source | How |
|---|---|
| yfinance | daily closes by Yahoo symbol |
| Borsa Italiana | the latest price by ISIN; asked again after 17:45 for the day's close, which replaces the earlier one |
| manual | only the prices you enter |

- Prices are fetched at startup and then every hour, for instruments whose newest price is more than a day old. The first fetch fills the history back to the first trade (or 30 days).
- If a provider fails, the last price is kept and the failure is logged; nothing else changes.
- **"Prezzo"** on an instrument enters a price yourself: bonds "In % del nominale, es. 98,45", ETFs "In € per quota, es. 142,35". Your own price for a day is never overwritten by a fetched one.
- A price older than 7 days is marked **"non aggiornato"**.

Prices only value your positions. They never decide what to buy or when: see the next P3 order on [Piano](piano.md).

## The P4 toggle

**"Mostra valore e P/L di P4"**, on by default. Off, P4's value and P/L are hidden ("•••"): its card, its positions, the "Totale" row, and the split chart ("Nascosto: la quota di P4 ne rivelerebbe il valore."). The badge, the contribution and costs stay visible. The same switch hides P4 in Panoramica's net worth chart.

The choice is remembered by this browser only. It's for not watching a long-term bucket move, not a security feature: the data is still there.
