"""Generate the synthetic bank exports in config.example/bank/ (issue #133): Intesa Sanpaolo,
Fineco, and a third bank Lodestar has no built-in map for (#144).

Fake movements of the fake persona (config.example) laid out exactly like a real bank export,
for the demo and the parser tests. Intesa Sanpaolo's "Lista operazioni" export: one sheet,
18 preamble rows (accounts, filters, period, how many movements), the header on row 19, one row
per movement newest first, amounts signed (negative = money out). A few October lines repeat
lines of config.example/ledger.csv, so de-duplication has something to find.

Deterministic: the same code always writes a byte-identical file.
Usage: uv run python scripts/gen_bank_samples.py
"""

import io
import re
import zipfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import openpyxl
from openpyxl.worksheet.worksheet import Worksheet

ROOT = Path(__file__).parents[2]
OUTPUT = ROOT / "config.example" / "bank"
FIXED = datetime(2026, 11, 20, 9, 0, 0)  # the export's own timestamp, for reproducible bytes

ACCOUNT = "Conto 1000/00001234"
CARD = "5167 Xxxx Xxxx Xx01"
HEADER = [
    "Data",
    "Operazione",
    "Dettagli",
    "Conto o carta",
    "Contabilizzazione",
    "Categoria ",
    "Valuta",
    "Importo",
]  # fmt: skip  ("Categoria " ends with a space, as Intesa writes it)


@dataclass(frozen=True)
class Movement:
    day: datetime
    operation: str
    details: str
    category: str  # the bank's own category
    amount: float  # negative: money out
    booked: bool = True


def card(day: datetime, time: str, merchant: str) -> str:
    return (
        f"Effettuato Il {day:%d/%m/%Y} Alle Ore {time} Mediante La Carta {CARD} Presso {merchant}"
    )


def d(month: int, day: int) -> datetime:
    return datetime(2026, month, day)


MOVEMENTS = [
    Movement(
        d(11, 20),
        "Coop Bologna Saragozza",
        card(d(11, 20), "1842", "Coop Bologna Saragozza"),
        "Generi alimentari e supermercato",
        -23.40,
        booked=False,
    ),
    Movement(
        d(11, 18),
        "Pagamento Effettuato Su Pos Estero",
        "Www.ludoteca-online.eu",
        "Altre uscite",
        -19.99,
    ),
    Movement(
        d(11, 16),
        "Trattoria Da Nello Bologna",
        card(d(11, 16), "2015", "Trattoria Da Nello Bologna"),
        "Ristoranti e bar",
        -38.50,
    ),
    Movement(
        d(11, 14),
        "Stazione Di Servizio Via Emilia",
        card(d(11, 14), "0812", "Stazione Di Servizio Via Emilia Bologna"),
        "Carburanti",
        -45.00,
    ),
    Movement(
        d(11, 12),
        "Coop Bologna Saragozza",
        card(d(11, 12), "1930", "Coop Bologna Saragozza"),
        "Generi alimentari e supermercato",
        -61.27,
    ),
    Movement(
        d(11, 10),
        "Ricarica Telefonica",
        "Ricarica telefonica numero 3XX XXX X001",
        "Telefonia",
        -9.99,
    ),
    Movement(
        d(11, 6),
        "Prelievo Bancomat",
        f"Prelievo Carta {CARD} Sportello Bologna Centro",
        "Prelievi",
        -100.00,
    ),
    Movement(
        d(11, 3),
        "Bonifico Istantaneo Da Voi Disposto",
        "Bonifico Istantaneo eseguito 0000000000000001 disposto a favore di MARIO ROSSI "
        "Versamento mensile Broker Orsa",
        "Bonifici in uscita",
        -650.00,
    ),
    Movement(
        d(11, 2),
        "Addebito Diretto Sdd",
        "Addebito SDD Luce e Gas Felsina Fattura 2026/0000123",
        "Utenze domestiche",
        -54.80,
    ),
    Movement(
        d(11, 1),
        "Bonifico Da Voi Disposto",
        "Bonifico disposto a favore di PROPRIETARIO FAKE Affitto novembre via Saragozza",
        "Affitto",
        -600.00,
    ),
    Movement(
        d(10, 30),
        "Bar Pasticceria Aurora",
        card(d(10, 30), "0745", "Bar Pasticceria Aurora Bologna"),
        "Ristoranti e bar",
        -3.20,
    ),
    # These three are already in config.example/ledger.csv: the import must not add them again.
    Movement(
        d(10, 27),
        "Stipendio O Pensione",
        "COD.DISP. 0000000000000002 Stipendi Ottobre 2026 Bonifico a Vostro favore disposto da "
        "MITT. NEBULA SRL BENEF. ROSSI MARIO",
        "Stipendi e pensioni",
        2150.00,
    ),
    Movement(
        d(10, 21),
        "Coop Bologna Saragozza",
        card(d(10, 21), "1911", "Coop Bologna Saragozza"),
        "Generi alimentari e supermercato",
        -48.14,
    ),
    Movement(
        d(10, 21),
        "Ludoteca Il Dado Bologna",
        card(d(10, 21), "1702", "Ludoteca Il Dado Bologna"),
        "Tempo libero",
        -34.00,
    ),
    Movement(
        d(10, 20),
        "Pagamento Effettuato Su Pos Estero",
        "Www.libreria-online.eu",
        "Altre uscite",
        -24.90,
    ),
]


def _preamble(sheet: Worksheet, count: int, start: str, end: str) -> None:
    put = sheet.cell
    put(1, 9, "PF")
    put(7, 2, "Conti e Carte:"), put(7, 3, "Conto 1000 / 00001234")
    put(8, 2, ""), put(8, 3, "Carta 5167 / 00000001")
    put(10, 2, "Finanziamento:"), put(10, 3, "-")
    put(12, 2, "Investimenti e previdenza:"), put(12, 3, "-")
    put(14, 2, "I movimenti selezionati sono:"), put(14, 3, float(count))
    put(14, 4, "Tipo operazione: ")
    put(15, 4, "Entrate/Uscite:"), put(15, 5, "-")
    put(16, 2, "Data inizio periodo:"), put(16, 3, start), put(16, 4, ""), put(16, 5, "")
    put(17, 2, "Data fine periodo:"), put(17, 3, end), put(17, 4, ""), put(17, 5, "")


def _reproducible(raw: bytes) -> bytes:
    """The same workbook as bytes that never change, on any OS: fixed zip times, document dates
    and "made by" field, and entries stored uncompressed (zlib builds compress differently)."""
    stamp = FIXED.strftime("%Y-%m-%dT%H:%M:%SZ")
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw)) as source, zipfile.ZipFile(out, "w") as target:
        for item in source.infolist():
            data = source.read(item.filename)
            if item.filename == "docProps/core.xml":
                data = re.sub(
                    rb"(<dcterms:(?:created|modified)[^>]*>)[^<]*", rb"\g<1>" + stamp.encode(), data
                )
            info = zipfile.ZipInfo(item.filename, date_time=FIXED.timetuple()[:6])
            info.compress_type = zipfile.ZIP_STORED  # no zlib: its output varies by build
            info.create_system = 3  # "made by Unix", whatever OS runs this: same bytes everywhere
            info.external_attr = 0o644 << 16
            target.writestr(info, data)
    return out.getvalue()


def intesa() -> bytes:
    workbook = openpyxl.Workbook()
    sheet = workbook.create_sheet("Lista Operazione")
    workbook.remove(workbook.worksheets[0])  # the default, empty sheet
    workbook.properties.creator = "Lodestar sample"
    workbook.properties.created = workbook.properties.modified = FIXED
    _preamble(sheet, len(MOVEMENTS), "20/10/2026", "20/11/2026")
    for column, title in enumerate(HEADER, start=1):
        sheet.cell(19, column, title)
    for row, m in enumerate(MOVEMENTS, start=20):
        values: list[datetime | str | float] = [
            m.day, m.operation, m.details, ACCOUNT, "SI" if m.booked else "NO", m.category,
            "EUR", m.amount,
        ]  # fmt: skip
        for column, value in enumerate(values, start=1):
            sheet.cell(row, column, value)
        sheet.cell(row, 1).number_format = "DD/MM/YYYY"
        sheet.cell(row, 8).number_format = "#,##0.00"
    raw = io.BytesIO()
    workbook.save(raw)
    return _reproducible(raw.getvalue())


# Fineco's "Movimenti" export: one sheet, 12 preamble rows (account, holder, period, the final
# balance and notes), the header on row 13, money in and out in separate columns (Uscite negative),
# newest first. Investment movements sit in the same list as transfers.
FINECO_HEADER = ["Data_Operazione", "Data_Valuta", "Entrate", "Uscite", "Descrizione",
                 "Descrizione_Completa", "Stato"]  # fmt: skip


@dataclass(frozen=True)
class FinecoMovement:
    day: datetime
    value_day: datetime
    amount: float  # negative: money out
    description: str
    full: str


def _transfer(day: datetime, purpose: str) -> str:
    return (
        "Ordinante: ROSSI MARIO Beneficiario: ROSSI MARIO Banca Ordinante: BANCA AURORA SPA "
        f"Data accredito: {day:%d/%m/%Y} Causale: {purpose}"
    )


FINECO_MOVEMENTS = [
    FinecoMovement(d(11, 16), d(11, 15), -3.91, "Ritenuta su Cedole",
                   "Rit.ced.su 2.500,000 BTP-15NV32 2,5%"),
    FinecoMovement(d(11, 16), d(11, 15), 31.25, "Stacco Cedole Italia",
                   "Ced.su 2.500,000 BTP-15NV32 2,5%"),
    FinecoMovement(d(11, 12), d(11, 11), -12.50, "Pagamento Visa Debit",
                   "Pagamento Visa Debit Libreria Rossi Bologna Carta 4532 **** 0001"),
    FinecoMovement(d(11, 5), d(11, 5), -35.00, "Addebito SDD",
                   "Addebito SDD Palestra Fit Point Quota Novembre"),
    FinecoMovement(d(11, 4), d(11, 1), 2000.00, "Rimborso Titoli",
                   "Rimborso titoli BTP-01NV26 Val.nom. 2.000,000"),
    FinecoMovement(d(11, 3), d(11, 3), 650.00, "Bonifico Istantaneo",
                   _transfer(d(11, 3), "Versamento mensile Broker Orsa")),
    FinecoMovement(d(10, 20), d(10, 20), 1010.00, "Compravendita Titoli",
                   "Compravendita Titoli BTP-15NV32 2,5% Qta/Val.nom. 1.000,000"),
    FinecoMovement(d(10, 15), d(10, 15), -200.00, "Bonifico SEPA Italia",
                   "Beneficiario: ROSSI MARIO Banca Beneficiaria: BANCA AURORA SPA "
                   "Causale: Giroconto"),
    FinecoMovement(d(10, 9), d(10, 9), -362.40, "Compravendita Titoli",
                   "Compravendita Titoli VANGUARD FTSE ALL-WORLD UCITS ETF Qta/Val.nom. 3,000000"),
    FinecoMovement(d(10, 7), d(10, 7), -4.00, "Imposta bollo dossier titoli",
                   "Addebito imposta di bollo Dossier: 0000001"),
    FinecoMovement(d(10, 2), d(10, 2), 650.00, "Bonifico Istantaneo",
                   _transfer(d(10, 2), "Bonifico mensile al broker")),
    FinecoMovement(d(10, 1), d(9, 30), -8.55, "Imposta bollo conto corrente",
                   "Imposta di bollo di conto corrente del 30.09.2026"),
]  # fmt: skip

FINECO_PREAMBLE = [
    "Conto Corrente: 0000001",
    "Intestazione Conto Corrente: ROSSI MARIO",
    "Periodo Dal: 01/10/2026 Al: 20/11/2026",
    None,
    "Saldo Finale: 4.346,80",
    "Nota: Il saldo finale del periodo temporale selezionato considera solo i movimenti "
    "contabilizzati sul conto corrente. Non vengono considerati eventuali movimenti generati "
    "dalle carte di credito e ricaricabili e i movimenti non contabilizzati della carta di debito.",
    None,
    "Nota: Per le carte di credito la data valuta è quella di registrazione contabile "
    "dell'operazione e non quella di addebito sul conto corrente.",
    "Nota: Per le carte di debito la data operazione non è quella in cui il pagamento è stato "
    "effettuato ed autorizzato (pari alla data valuta) ma il giorno in cui il movimento è stato "
    "contabilizzato.",
    None,
    "Risultati Ricerca",
    None,
]


def fineco() -> bytes:
    workbook = openpyxl.Workbook()
    sheet = workbook.create_sheet("Movimenti")
    workbook.remove(workbook.worksheets[0])  # the default, empty sheet
    workbook.properties.creator = "Lodestar sample"
    workbook.properties.created = workbook.properties.modified = FIXED
    for row, text in enumerate(FINECO_PREAMBLE, start=1):
        if text is not None:
            sheet.cell(row, 1, text)
    for column, title in enumerate(FINECO_HEADER, start=1):
        sheet.cell(13, column, title)
    for row, m in enumerate(FINECO_MOVEMENTS, start=14):
        sheet.cell(row, 1, m.day).number_format = "DD/MM/YYYY"
        sheet.cell(row, 2, m.value_day).number_format = "DD/MM/YYYY"
        sheet.cell(row, 3 if m.amount > 0 else 4, m.amount)
        sheet.cell(row, 5, m.description)
        sheet.cell(row, 6, m.full)
        sheet.cell(row, 7, "Contabilizzato")
    raw = io.BytesIO()
    workbook.save(raw)
    return _reproducible(raw.getvalue())


# A third layout, of a bank with no built-in map (#144), for mapping a new format: an English
# app-bank export, 2 preamble rows, the header on row 4, dates and signed amounts written as text
# ("2026-11-18 14:02:11", "-3.20", "1,250.00"), a State column (PENDING: not booked yet) and a
# running balance that is not the amount.
OTHER_HEADER = ["Type", "Started Date", "Description", "Amount", "Fee", "Currency", "State",
                "Balance"]  # fmt: skip
OTHER_PREAMBLE = ["Account statement", "Generated on 2026-11-20"]
OTHER_MOVEMENTS = [
    ("CARD_PAYMENT", "2026-11-19 08:12:40", "Coffee Lab", "-3.20", "PENDING"),
    ("CARD_PAYMENT", "2026-11-18 14:02:11", "Libreria Rossi", "-12.50", "COMPLETED"),
    ("TOPUP", "2026-11-17 09:30:00", "Top-up by *0001", "1,250.00", "COMPLETED"),
    ("CARD_PAYMENT", "2026-11-12 20:45:03", "Trattoria Da Nello", "-38.00", "COMPLETED"),
    ("TRANSFER", "2026-11-05 10:00:00", "To Mario Rossi", "-200.00", "COMPLETED"),
    ("CARD_PAYMENT", "2026-11-03 18:22:51", "Coop Bologna Saragozza", "-41.75", "REVERTED"),
]


def other_bank() -> bytes:
    workbook = openpyxl.Workbook()
    sheet = workbook.create_sheet("Statement")
    workbook.remove(workbook.worksheets[0])  # the default, empty sheet
    workbook.properties.creator = "Lodestar sample"
    workbook.properties.created = workbook.properties.modified = FIXED
    for row, text in enumerate(OTHER_PREAMBLE, start=1):
        sheet.cell(row, 1, text)
    for column, title in enumerate(OTHER_HEADER, start=1):
        sheet.cell(4, column, title)
    balance = 1530.0
    for row, (kind, started, description, amount, state) in enumerate(OTHER_MOVEMENTS, start=5):
        values = [kind, started, description, amount, "0.00", "EUR", state, f"{balance:,.2f}"]
        for column, value in enumerate(values, start=1):
            sheet.cell(row, column, value)
        if state == "COMPLETED":
            balance -= float(amount.replace(",", ""))
    raw = io.BytesIO()
    workbook.save(raw)
    return _reproducible(raw.getvalue())


def main() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    (OUTPUT / "intesa_lista_operazioni.xlsx").write_bytes(intesa())
    (OUTPUT / "fineco_movimenti.xlsx").write_bytes(fineco())
    (OUTPUT / "altra_banca_statement.xlsx").write_bytes(other_bank())


if __name__ == "__main__":
    main()
