# Invoices and bills are read from photos and PDFs, and dated on their due date

Builds on ADR 0027 (two steps: OCR model, then parse model; checks in code) and ADR 0028 (the purpose, the text kept). Both still hold.

**Context.** Invoices and bills (a mechanic's invoice, electricity, phone, insurance) arrive as paper or as PDFs, and differ from receipts in three ways (#157). They print several amounts: taxable amount, VAT, total, a previous balance, the amount to pay. They print several dates: issue date, billing period, due date. And they print the customer's name, which is the user's. A bill paid by direct debit also comes back through the bank import, which recognises a movement already recorded only within ±2 days (ADR 0010). The user's real invoices were not collected yet: the rules below were measured on synthetic documents only, and are checked again on the private set once it exists.

**Decision.**
- **PDFs.** A PDF is read like a photo, up to its first 3 pages (`adapters/documents.py`, `pypdfium2`). A digital PDF's own text is used as it is, without the OCR model. A scanned PDF has fewer than 40 letters of text, so each page is rendered at 1600 px and transcribed by the OCR model, and the texts are joined. The original PDF is kept in `data/receipts/` and in backups. The Inbox shows its first page. The Telegram bot takes PDFs, and "Carica scontrino o fattura" accepts them.
- **The total** is the amount to pay ("Totale da pagare", "Importo da pagare"), never the taxable amount, the VAT or a previous balance (prompt `read_receipt.md` v3). Code still requires it to be one of the printed amounts.
- **The date** (the user's decision, 06/12/2026). The model copies the issue date and, when printed, the due date. Code picks the due date when there is one, even if still ahead, up to 60 days after the day the document was sent, because that's when the money leaves the account and when the bank's debit falls. The parser then allows that future date for this draft. A due date further ahead, or one that can't be read, gives the issue date and a review note.
- **The issuer.** The merchant is who issued the document, never its customer. Code reads the name after "Intestatario", "Cliente", "Destinatario", "Contraente" or "Spett.le". A merchant that matches it is an error: retried once, then left empty with a review note.

**Considered:**
- **The issue date** for a bill. Simpler, but a direct debit falls weeks later, so a later bank import would draft the debit again.
- **No future dates.** The ledger never shows money that hasn't left yet, but it has the same mismatch with the bank import as the issue date.
- **Always OCR a PDF's rendered pages.** One path for every document, but slower, and it adds reading errors to text that is already exact.

**Consequences.** A bill can be approved before it is paid, dated on its due date. It lands in the ledger ahead of time, and the bank import then finds it already recorded. Line items and VAT are still not read as values.

Measured on the synthetic set (31 documents: 28 receipts plus 3 invoices and bills, 06/12/2026):

| Prompt | Set | total | date | merchant | payment | all fields | category | s/doc |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| v2 (`main`) | 28 receipts | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 0.964 | 11.4 |
| v3 | 31 documents | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 0.968 | 12.3 |
