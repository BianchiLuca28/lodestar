# Document reading copies what the document was for, and keeps the OCR text

Amends ADR 0027: the two steps and the checks in code stay as they are.

**Context.** A receipt draft (#141) is parsed from a message built out of merchant, date, total and payment only, so the parser picks the category from the shop's name. A name like "Space-Smash" says nothing, and a pub receipt came out as "Casa / Altro", although its items (hamburger, beer) made the category obvious (the user, 06/12/2026). The user also wants the same reader to work later for invoices and bills (insurance, mechanic, electricity: #157), and to see what GLM-OCR read.

**Decision.**
- The parse model also copies **`purpose`** into `ReceiptReading`: what was bought or paid for, in at most six Italian words from the item lines or the description ("hamburger, patatine, birre", "tagliando, pastiglie freni", "energia elettrica ottobre-novembre"). The prompt `read_receipt.md` (v2) describes a receipt, invoice or bill. The message for the parser carries it after the merchant: "Scontrino Space-Smash (hamburger, birre): 46,30 del 05/12/2026, pagato con carta". Code only trims it to 80 characters; no money or date comes from it.
- The **OCR text is kept** in `inbound_messages.ocr_text` and shown in the Inbox under the photo.
- The receipt eval also scores the **category** of the draft the parser makes from the reading, with four receipts whose shop name hides what they sell.

**Considered:**
- **The whole OCR text to the parser.** Closest to the user typing the receipt, but the parser is built and measured on short messages: a long supermarket receipt invites one line per item or an item's price as the amount.
- **One step, OCR text straight to draft lines.** Drops the code checks on the total and date from ADR 0027.
- **Item lists only.** Fits receipts, not invoices or bills, which have a description instead of items.

**Consequences.** The concept is named *Document reading* in the glossary. The code still says `receipt`, since receipts are the only documents read so far. Invoices and bills need more than `purpose` (PDFs, which total and which date, the issuer): #157.

Measured on the synthetic set (28 receipts, 06/12/2026):

| Prompt | category | all fields | s/receipt |
| --- | --- | --- | --- |
| v1 (no purpose) | 0.929 | 1.000 | 7.0 |
| v2 (purpose) | 0.964 | 1.000 | 8.6 |
