# Panoramica

The home page: one month at a glance, and how your money has moved over time. Every figure is computed by code from the [ledger](../../../CONTEXT.md#ledger); nothing here comes from a model.

## What counts in the figures

Income and spending figures leave out three kinds of line:
- **transfers**, because they only move money between your own accounts;
- lines marked **"Escludi dalle statistiche"**, including balance adjustments;
- categories with `stats: false` in `categories.yaml` (in the example, "📊 Investimenti": buying a bond or an ETF isn't spending). So trade lines and coupons don't count; trade fees and withheld taxes are separate lines in their own categories, and do.

Balances and the cash part of net worth count every line, these included.

A **refund** is an income in the same category as the expense it pays back (a friend's share of a dinner). It isn't linked to the expense.

## Choosing the month

"Mese" at the top: the arrows ("Mese precedente", "Mese successivo") or the month and "Anno" lists, from 2015 to next year. It starts on the current month and is kept in the address (`?month=2026-10`).

## "Spese discrezionali"

Spending in the categories marked `discretionary: true`, minus the refunds in those categories, never below zero. It's compared with the cap: the `limit` of the first `discretionary_cap` rule in `rules.yaml`.
- A bar shows "di 550 €" and "Restano … questo mese", or in red "… oltre il limite".
- Without a `discretionary_cap` rule, there's no bar.
- Refunds are always subtracted: the rule's `period` and `net_of_refunds` fields aren't read yet.

This is the only figure on the page where refunds are netted.

## "Entrate", "Uscite", "Risparmiato", "Tasso di risparmio"

For the chosen month:
- **"Entrate"**: income lines that count, refunds included;
- **"Uscite"**: expense lines that count, not netted;
- **"Risparmiato"**: Entrate − Uscite, which can be negative;
- **"Tasso di risparmio"**: (Entrate − Uscite) ÷ Entrate. With no income there's no rate ("—").

"Ultimi 12 mesi" applies the same formula to the chosen month and the 11 before it.

## The charts

"Grafico" switches between "Patrimonio" (the default) and "Risparmio".

**"Come è cambiato il patrimonio?"** shows net worth at each month end, from your first month in the ledger to the chosen one, as two stacked areas:
- **"Liquidità"**: the sum of all account balances;
- **"Investimenti"**: the positions held at that date, each at its newest price on or before it (bonds at nominal × price ÷ 100). A position with no price yet counts at its purchase price, and the chart lists those months: "Alcuni investimenti non avevano ancora un prezzo e sono valutati al prezzo di acquisto: …".

Buying a position moves money from Liquidità to Investimenti, so the total doesn't change: only price changes, income and spending move it. "Mostra il valore di P4" hides the P4 bucket's investments. The choice is remembered by the browser and shared with Portafoglio.

**"Quanto ho risparmiato ogni mese?"** shows each month's savings rate.
- The plan's target is the `min` of the `savings_rate` rule, drawn as a dashed line; months below it are in red ("Obiettivo: 30% (linea tratteggiata); i mesi sotto sono in rosso.").
- Without that rule: "Nessun obiettivo: aggiungi la regola savings_rate in rules.yaml per vedere la linea."
- A month with no income has no point.

## "Saldi al …"

Each account's balance on the chosen month's last day, plus "Totale". Cash only: positions are on Portafoglio. Computed as on Movimenti.

## "Dove sono finiti i soldi?"

Spending per category for the month, or for its whole calendar year with "Periodo" → "Anno". Each category shows its counted expenses minus its refunds; only categories with something left appear, largest first.

## "Quanto è costato ogni viaggio?"

Every [trip](../../../CONTEXT.md#ledger): the lines whose tag starts with "Vacanza" (any case), across all time.
- "Speso" is the counted spending with that tag minus its refunds, never below zero.
- "Dal" and "Al" are the dates of the trip's first and last line. Newest trip first.
- The year list ("Tutti gli anni" or one year) filters by the first day, and doesn't follow the month picker.

Trips get their tag from `/viaggio` on Telegram (see [Inbox](inbox.md)), or from the tag you type.

## Empty pages

With no transactions yet, the charts say "Ancora nessun movimento da mostrare." and the categories "Nessuna spesa in questo periodo.". Load your history with the initial import ([data files](../configuration/data-files.md)) or start sending expenses.
