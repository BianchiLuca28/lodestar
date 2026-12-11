"""Review notes in Italian for the bot (#209). The Inbox shows the same notes through i18n
(`inbox.review.<code>` in it.json); a test keeps the two in step."""

from datetime import date
from decimal import Decimal, InvalidOperation

from lodestar.domain.review_notes import ReviewNote

TEXTS = {
    "no_lines": "Il messaggio non ha prodotto nessuna riga.",
    "amount_not_written": "Riga {line}: l'importo {amount} non è scritto nel messaggio.",
    "future_date": "Riga {line}: la data {date} è nel futuro.",
    "invalid_line": "Riga {line}: {error}",
    "unreadable_date": "Riga {line}: non capisco la data «{words}», messa al {date}: controllala.",
    "model_answer": "La risposta del modello non si legge: completa la bozza a mano.",
    "receipt_total": "Il totale non è stato letto con certezza: controllalo sulla foto.",
    "receipt_date": "La data non è stata letta con certezza: controllala sulla foto.",
    "receipt_merchant": "Il negozio letto potrebbe essere il cliente: controlla chi ha emesso il"
    " documento.",
    "receipt_merchant_missing": "Negozio non trovato: scrivine il nome nella nota.",
    "receipt_due_date": "Scadenza «{words}» non usata: vale la data di emissione.",
    "receipt_lines_total": "Le righe sommano {drafted}, il documento dice {total}.",
    "receipt_lines_day": "Una riga non ha la data del documento ({date}).",
    "category_not_suggested": "Categoria non suggerita: sceglila tu.",
    "model_down": "Il modello non risponde: la categoria arriverà quando torna, o sceglila ora.",
    "coupon_not_in_calendar": "Cedola non prevista dal calendario: controlla il titolo e"
    " l'importo.",
    "text": "{text}",
}

# The ledger's checks a parsed line can fail (domain/ledger.py validate_line), as in it.json.
LINE_ERRORS = {
    "error.invalidAmount": "importo non valido.",
    "error.missingAccount": "manca il conto (da o verso).",
    "error.unknownAccount": "conto sconosciuto.",
    "error.sameAccount": "i due conti devono essere diversi.",
    "error.unknownCategory": "categoria sconosciuta.",
    "error.unknownSubcategory": "sottocategoria non valida per questa categoria.",
}
MONEY = ("amount", "drafted", "total")


def _value(name: str, value: str) -> str:
    try:
        if name in MONEY:
            return f"{Decimal(value):,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")
        if name == "date":
            return f"{date.fromisoformat(value):%d/%m/%Y}"
    except (InvalidOperation, ValueError):
        pass
    return value


def italian(note: ReviewNote) -> str:
    values = {k: _value(k, v) for k, v in note.params.items()}
    if note.code == "invalid_line":
        values["error"] = LINE_ERRORS.get(note.params.get("error", ""), "riga non valida.")
    return TEXTS.get(note.code, note.code).format_map(values)
