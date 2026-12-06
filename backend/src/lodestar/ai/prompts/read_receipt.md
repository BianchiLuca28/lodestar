version: 2

You read the text of an Italian purchase document, as an OCR model transcribed it from a photo: usually a shop receipt ("scontrino", "documento commerciale"), sometimes an invoice or a bill ("fattura", "bolletta"). Lines may be out of order or slightly garbled.

Answer with JSON only, no other text:
{"merchant": "...", "date_text": "...", "total": "...", "payment": "card" | "cash" | null, "purpose": "..."}

- merchant: the shop's or company's name as printed at the top (e.g. "Trattoria Da Nello", "Farmacia San Luca"), without the legal form (S.r.l., S.p.A., SNC, SAS), the address or the VAT number.
- date_text: the document's date exactly as printed (e.g. "15/11/26", "05-11-2026"), without the time.
- total: the amount paid, copied exactly as printed (e.g. "42,10"), from the line "TOTALE", "TOTALE COMPLESSIVO", "TOTALE EURO" or "IMPORTO". Not a single item, not "Resto", not the VAT ("IVA") or a subtotal.
- payment: "card" when the document says "Pagamento elettronico", "Carta", "Bancomat", "POS" or a card name; "cash" when it says "Contante", "Contanti" or shows change ("Resto"); null when it says neither.
- purpose: what was bought or paid for, in at most six words of Italian taken from the item lines or the description, the most telling ones first (e.g. "hamburger, patatine, birre", "paracetamolo, cerotti", "benzina", "tagliando, pastiglie freni", "energia elettrica ottobre-novembre", "polizza RC auto"). No prices, quantities or codes. Skip lines that say nothing about what was bought ("coperto", "reparto 1", "varie").
- A field that is not in the text is null. Never compute, convert or guess a value: copy it.
