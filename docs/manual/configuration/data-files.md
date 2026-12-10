# Data files: history, planned expenses, bank samples

Besides the YAML files and the plan, `config.example/` holds sample data for the fake persona. Your own history doesn't live in `config/`: you load it once into the database, then Lodestar keeps it there.

## `ledger.csv`: your history, imported once

A flat CSV of every past movement, one line per row, in this layout (it's also the layout of the "Esporta" download on Movimenti):

| Column | Required | Meaning |
| --- | --- | --- |
| `date` | yes | `YYYY-MM-DD`. |
| `amount` | yes | Positive, dot for decimals: `58.31`. |
| `from_account` | one of the two | The account money leaves. Empty for an income. |
| `to_account` | one of the two | The account money enters. Empty for an expense. Both filled: a transfer between your accounts. |
| `category` | for expenses and incomes | A name from `categories.yaml`. |
| `subcategory` | no | A subcategory of it. |
| `note` | no | Free text: "Conad", "Affitto via Saragozza". |
| `tag` | no | Groups lines across categories, such as a trip: `vacanza-lisbona-2026`. |
| `exclude_from_stats` | no | `true` keeps the line out of income, spending and the savings rate (it still moves balances). Default `false`. |

```csv
date,amount,from_account,to_account,category,subcategory,note,tag,exclude_from_stats
2026-01-01,600.00,Banca Aurora,,🏡 Affitto,Canone,Affitto via Saragozza,,false
2026-01-01,58.31,Banca Aurora,,🥦 Spesa,Supermercato,Conad,,false
```

Load it with `make import FILE=path.csv ARGS=--dry-run` first: nothing is written, and the report lists every row with a problem (an unknown account or category, a bad date or amount), with its row number. Fix the file, run it again, and import for real without `ARGS` once the report is clean.

- The import runs **once, into an empty ledger**: with transactions already there it stops with "Il registro non è vuoto: l'import iniziale si fa una volta sola".
- It also accepts the original Google Sheet export (`.xlsx`), mapped by `settings.yaml → initial_import`; the step-by-step cutover is in `docs/cutover.md`.
- After it, new movements arrive through Telegram, the Inbox, bank imports and Movimenti, never by re-importing.

The fake persona's `ledger.csv` (about 300 lines, January–October 2026) is what `make demo` loads.

## `planned_expenses.csv`: expenses you know are coming

| Column | Meaning |
| --- | --- |
| `name` | What it is: `Auto nuova`. |
| `amount` | Expected cost: `9500.00`. |
| `expected_date` | `YYYY-MM-DD`, or empty if you don't know yet. |
| `status` | `planned`, `done` or `cancelled`; empty means `planned`. |
| `note` | Free text. |

Load it once with `make import-planned FILE=path.csv`; it refuses to run if the list isn't empty. Afterwards you add and edit planned expenses on Piano ("Spese pianificate"). An expense with a date within 60 days triggers the `planned_expense` alert.

## `bank/`: sample bank exports

Synthetic statements in the formats the bank import understands, to try "Importa estratto conto" in the Inbox without your own files:

- `fineco_movimenti.xlsx`: a Fineco export, recognised by its header;
- `intesa_lista_operazioni.xlsx`: an Intesa Sanpaolo export, recognised by its header;
- `altra_banca_statement.xlsx`: an unknown bank. The app asks the local model to guess its columns, shows you the first movements as read, and lets you save the mapping under a name, so the next statement from that bank is recognised.

Each imported movement becomes a draft in the Inbox, with a suggested category; nothing is written to the ledger until you approve it. `make bank-samples` regenerates these files. To see the structure of your own bank's export without printing its values, use `make inspect-xlsx FILE=path.xlsx`.
