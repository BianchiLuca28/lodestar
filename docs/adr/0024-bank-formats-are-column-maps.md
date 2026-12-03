# Bank formats are column maps, read by code; the LLM never reads money

Refines ADR 0010 (bank statements are imported from XLSX with deterministic parsers).

**Context.** Every bank lays its export out differently: Intesa Sanpaolo puts one signed amount in "Importo" under 18 preamble rows; Fineco splits money into "Entrate" and "Uscite" under 12 (design §5 → Bank exports). Lodestar is open source, so other users bring other banks. Three ways were weighed (#133):

- **A parser per bank in code**: exact, but every bank is new Python.
- **The LLM reads each row**, given the column names: any layout, no code. But the model would produce the amount, its sign and the date, which breaks invariants 2 ("code computes") and 6 ("money is exact"). Small local models get exactly these wrong in plausible ways (in/out columns, 03/11 against 11/03, "1.472,73"), a wrong amount in a draft looks right, and one call per row is slow and not repeatable.
- **A column map per format**: a bank's layout as data, read by one deterministic reader.

**Decision.** A bank format is a column map (`domain/bank_formats.py`): the header that identifies it, which column is the date, the amount (one signed column, or money in and money out), the note and the details, and the values that make a row one to skip (Intesa's "Contabilizzazione: NO", a movement not booked yet). The format is recognised from the file's header, found below any preamble; the user only picks the account. Reading is plain code, exact to the cent; a row that can't be read is skipped with its reason in the import report, never guessed. Each movement becomes one draft (source `bank_xlsx`) tied to its import, with no category yet. Lodestar ships the maps it knows (Intesa now, Fineco with #138); a bank it doesn't know gets its map once, from the user, with the LLM pre-filling a guess from the header and a few rows (#144). The LLM's role in imports is the category (#137), where a mistake is cheap and reviewed anyway.

**Considered:** a parser per bank (more code per bank, no gain in exactness); the LLM per row (rejected above); OCR or PDF statements (ADR 0010: XLSX only).

**Consequences.** Adding a bank is writing a map, not Python, like the pluggable price providers. A changed export fails loudly ("formato non riconosciuto") instead of drafting wrong amounts. Not-yet-booked movements wait for the next export.
