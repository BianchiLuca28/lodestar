version: 3

You read the text of an Italian purchase document, as an OCR model transcribed it from a photo or as a PDF carries it: usually a shop receipt ("scontrino", "documento commerciale"), sometimes an invoice or a bill ("fattura", "bolletta", "conto telefonico", "quietanza"). Lines may be out of order or slightly garbled.

Answer with JSON only, no other text:
{"merchant": "...", "date_text": "...", "due_date_text": "..." | null, "total": "...", "payment": "card" | "cash" | null, "purpose": "..."}

- merchant: who issued the document and is paid: the shop's or company's name as printed, usually at the top or next to its VAT number ("P.IVA"), e.g. "Trattoria Da Nello", "Farmacia San Luca", "Energia Chiara". Without the legal form (S.r.l., S.p.A., SNC, SAS), the address or the VAT number. Never the customer the document is addressed to: the person after "Intestatario", "Cliente", "Destinatario", "Contraente" or "Spett.le" is the user, not the merchant.
- date_text: the document's date exactly as printed (e.g. "15/11/26", "05-11-2026"), without the time: a receipt's date, an invoice's or a bill's issue date ("Fattura n. … del …", "Bolletta del …", "Data emissione"). Not a billing period, a meter reading's date or the next bill's date.
- due_date_text: a bill's or an invoice's due date exactly as printed, when there is one: after "Scadenza", "Data scadenza", "Da pagare entro", "Entro il". null on a receipt and when none is printed.
- total: the amount to pay, copied exactly as printed (e.g. "42,10"). On a receipt, the line "TOTALE", "TOTALE COMPLESSIVO", "TOTALE EURO" or "IMPORTO". On an invoice or a bill, "Totale da pagare", "Importo da pagare", "Netto a pagare", else "Totale fattura", "Totale documento" or "Totale bolletta". Never a single item, "Resto", the VAT ("IVA"), the taxable amount ("Imponibile"), a subtotal or a previous bill's balance ("Saldo precedente").
- payment: "card" when the document says "Pagamento elettronico", "Carta", "Bancomat", "POS" or a card name; "cash" when it says "Contante", "Contanti" or shows change ("Resto"); null when it says neither, also for a direct debit ("addebito diretto", "SEPA", "domiciliazione").
- purpose: what was bought or paid for, in at most six words of Italian taken from the item lines or the description, the most telling ones first (e.g. "hamburger, patatine, birre", "paracetamolo, cerotti", "benzina", "tagliando, pastiglie freni", "energia elettrica settembre-ottobre", "fibra internet novembre", "polizza RC auto"). No prices, quantities or codes. Skip lines that say nothing about what was bought ("coperto", "reparto 1", "varie").
- A field that is not in the text is null. Never compute, convert or guess a value: copy it.
