# Movimenti

The ledger: every approved [transaction](../../../CONTEXT.md#ledger), the account balances, and the checks against your bank's real balances. Lines get here by approving drafts in the [Inbox](inbox.md), by adding them by hand, from trades on [Portafoglio](portafoglio.md), or from the initial import.

## The table

Columns: "Data", "Importo", "Conti", "Categoria" (with the subcategory under it), "Nota", "Tag".
- **Direction** comes from the accounts and is never stored: only a source account is an expense (amount in red), only a destination is an income (green), both are a transfer (grey, shown as "A → B").
- A line **excluded from stats** has the badge "escluso" ("Escluso dalle statistiche").
- Each row has "Modifica" and "Elimina" (a pencil and a bin; hover shows their names). Lines that belong to a **trade** show "da Portafoglio" instead ("Generato da un'operazione: si modifica da Portafoglio"): change or delete the trade on Portafoglio, and its lines follow.
- 50 lines per page, with "Precedente" and "Successivo" and "1–50 di 1.234" at the bottom.

**Sorting.** Click a column title ("Ordina per …") to sort by Data, Importo, Conti, Categoria, Nota or Tag. Click it again to reverse. The default is date, newest first.
- Text sorts ignore a leading emoji, upper/lower case and accents; empty values always go last.
- "Conti" sorts by the source account, or the destination when there's no source. "Categoria" sorts by category, then subcategory.

## Filters

| Filter | What it matches |
|---|---|
| "Dal" / "Al" | dates from / to, both included, written as gg/mm/aaaa |
| "Conto" | lines where the account is the source or the destination |
| "Categoria" | that category exactly |
| "Tag" | that tag exactly (e.g. "Vacanza Zante - 2026") |
| "Cerca" | any part of the note or the subcategory, upper/lower case ignored |

- With no dates, the whole ledger is shown.
- "Azzera filtri" clears them all.
- Filters, sorting and the page are kept in the address (`?date_from=…&category=…&sort=…`), so you can bookmark a view. Citations on the Chat page open Movimenti this way.

## Adding or changing a line

"Aggiungi movimento" opens the form in a dialog; "Modifica" (the pencil on each row) opens the same form for that line. Escape or "Annulla" closes it without saving.

- **"Tipo"**: "Uscita" (default), "Entrata" or "Trasferimento". It only decides which of "Da" and "Verso" you fill in.
- **"Data"**: today by default.
- **"Importo"**: positive, at most 2 decimals, written "1.234,56" or "12.5". There's no minus sign: the direction comes from the accounts.
- **"Da"** / **"Verso"**: the default account (`is_default` in `accounts.yaml`, or the first one) is preselected.
- **"Categoria"** (required) and **"Sottocategoria"**: a list when the category has subcategories, free text otherwise.
- **"Nota"**, **"Tag"**, and **"Escludi dalle statistiche"** for an extraordinary line that shouldn't count as income or spending (an inheritance, a movement tied to an investment). It still moves the balances.

A line has one category: to split a bill, add two lines.

If you pick the trade category, a note says: "Un acquisto o una vendita di titoli si registra da Portafoglio → Aggiungi operazione: così la posizione e i movimenti restano allineati."

**Errors** (the first one found is shown):
- "Importo non valido: deve essere maggiore di zero, con al massimo due decimali."
- "Indica almeno un conto (da o verso)."
- "Conto sconosciuto." — the account isn't in `accounts.yaml`.
- "I due conti devono essere diversi."
- "Categoria sconosciuta." / "Sottocategoria non valida per questa categoria."
- "Questo movimento appartiene a un'operazione: modificala o eliminala da Portafoglio."

Lines you add here get source `manual`. Editing a line also teaches the message parser: its example index is updated, so next time a similar Telegram message gets the corrected category.

## Deleting

"Elimina" asks "Eliminare questo movimento?". Two kinds of line can't be deleted here:
- a trade's lines (delete the trade on Portafoglio);
- the adjustment of a balance check: "Questo movimento è la rettifica di una verifica saldo e non può essere eliminato." It can still be edited.

## Export

"Esporta" offers "CSV" and "Excel". It exports **every line matching the current filters**, not just the page you see, in the order you sorted (oldest first if you didn't).
- File: `lodestar-movimenti-YYYY-MM-DD.csv` or `.xlsx`.
- Columns: date, amount, from_account, to_account, category, subcategory, note, tag, exclude_from_stats.
- The CSV uses ISO dates, a dot for decimals and `true`/`false`, in UTF-8: it's the [initial import](../configuration/data-files.md) format, so it can be imported again as is.
- The Excel file has one sheet, "Movimenti", with dates as dd/mm/yyyy and amounts in €.

## Balances ("Saldi")

One card per account in `accounts.yaml`, with its balance today: what came in minus what went out, for every line up to today. Every line counts here, including lines excluded from stats and adjustments; a negative balance is in red.

The cards follow the ledger: adding, editing or deleting a line updates them at once.

## Balance check ("Verifica saldo")

Compare an account with your bank's real balance and fix the gap.

1. Click "Verifica saldo" on the account's card.
2. Enter the "Data" and the "Saldo reale" (it can be negative, for an overdraft).
3. "Calcola differenza" shows the "Saldo calcolato" for that day (lines up to and including it) and the "Differenza" (real − calculated).
   - No gap: "Saldo corretto: nessuna rettifica necessaria."
   - A gap: "Confermando, viene creata una rettifica esclusa dalle statistiche."
4. "Conferma" saves the check and, if there's a gap, the **adjustment** at once, with no draft:
   - same date, amount = the gap, into the account if the real balance is higher, out of it if lower;
   - category `ledger.adjustment_category` from `settings.yaml`, note "Riallineamento saldo", excluded from stats, source `adjustment`.

The card then shows "Ultima verifica: … · differenza …". After a bank import that states the final balance, the report offers the check already filled in.

Use the check after an import or when something looks off, not as a substitute for recording lines: an adjustment fixes the balance but tells you nothing about what the money was for.
