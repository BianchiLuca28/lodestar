"""The synthetic bank exports in config.example/bank/ (issue #133)."""

import csv
import importlib.util
import io
from decimal import Decimal
from pathlib import Path
from types import ModuleType

import openpyxl

from lodestar.jobs.inspect_xlsx import inspect

ROOT = Path(__file__).parents[3]
SCRIPT = ROOT / "backend" / "scripts" / "gen_bank_samples.py"
INTESA = ROOT / "config.example" / "bank" / "intesa_lista_operazioni.xlsx"
FINECO = ROOT / "config.example" / "bank" / "fineco_movimenti.xlsx"

# The structure of a real Intesa "Lista operazioni" export, as `make inspect-xlsx` prints it.
INTESA_COLUMNS = [
    ("A", "Data", "data"),
    ("B", "Operazione", "testo"),
    ("C", "Dettagli", "testo"),
    ("D", "Conto o carta", "testo"),
    ("E", "Contabilizzazione", "testo"),
    ("F", "Categoria", "testo"),
    ("G", "Valuta", "testo"),
    ("H", "Importo", "numero"),
]


def script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("gen_bank_samples", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_intesa_sample_is_generated_byte_for_byte_the_same() -> None:
    first, second = script().intesa(), script().intesa()
    assert first == second
    assert INTESA.read_bytes() == first, "run `make bank-samples` and commit the result"


def test_the_intesa_sample_has_the_real_exports_structure() -> None:
    [sheet] = inspect(INTESA)
    assert (sheet.name, sheet.header_row) == ("Lista Operazione", 19)
    assert [(c.letter, c.name, c.kind) for c in sheet.columns] == INTESA_COLUMNS
    preamble_count = openpyxl.load_workbook(INTESA, read_only=True).active["C14"].value
    assert sheet.data_rows == preamble_count  # "I movimenti selezionati sono: N"


def rows() -> list[tuple[object, ...]]:
    sheet = openpyxl.load_workbook(INTESA, read_only=True).active
    return [r for r in sheet.iter_rows(min_row=20, values_only=True) if r[0] is not None]


def test_the_sample_overlaps_the_fake_ledger_for_de_duplication() -> None:
    ledger = list(
        csv.DictReader(io.StringIO((ROOT / "config.example" / "ledger.csv").read_text("utf-8")))
    )
    in_ledger = {
        (line["date"], Decimal(line["amount"]))
        for line in ledger
        if "Banca Aurora" in (line["from_account"], line["to_account"])
    }
    keys = [(r[0].date().isoformat(), abs(Decimal(str(r[7])))) for r in rows()]  # type: ignore[union-attr]
    assert sum(key in in_ledger for key in keys) >= 3  # already there: the import skips them
    assert any(day.startswith("2026-11") for day, _ in keys)  # and new ones


def test_the_sample_has_each_kind_of_movement() -> None:
    sample = rows()
    assert any(float(r[7]) > 0 for r in sample)  # type: ignore[arg-type]  # money in
    assert any(r[4] == "NO" for r in sample)  # not booked yet
    assert any(str(r[1]).startswith("Bonifico") for r in sample)  # a transfer
    assert all(r[6] == "EUR" for r in sample)


# The structure of a real Fineco "Movimenti" export, as `make inspect-xlsx` prints it.
FINECO_COLUMNS = [
    ("A", "Data_Operazione", "data"),
    ("B", "Data_Valuta", "data"),
    ("C", "Entrate", "numero"),
    ("D", "Uscite", "numero"),
    ("E", "Descrizione", "testo"),
    ("F", "Descrizione_Completa", "testo"),
    ("G", "Stato", "testo"),
]


def fineco_rows() -> list[tuple[object, ...]]:
    sheet = openpyxl.load_workbook(FINECO, read_only=True).active
    return [r for r in sheet.iter_rows(min_row=14, values_only=True) if r[0] is not None]


def test_the_fineco_sample_is_generated_byte_for_byte_the_same() -> None:
    first, second = script().fineco(), script().fineco()
    assert first == second
    assert FINECO.read_bytes() == first, "run `make bank-samples` and commit the result"


def test_the_fineco_sample_has_the_real_exports_structure() -> None:
    [sheet] = inspect(FINECO)
    assert (sheet.name, sheet.header_row) == ("Movimenti", 13)
    assert [(c.letter, c.name, c.kind) for c in sheet.columns] == FINECO_COLUMNS
    preamble = openpyxl.load_workbook(FINECO, read_only=True).active
    assert str(preamble["A5"].value).startswith("Saldo Finale: ")


def test_fineco_money_is_in_one_column_each_way_and_signed() -> None:
    for row in fineco_rows():
        money_in, money_out = row[2], row[3]
        assert (money_in is None) != (money_out is None)
        assert money_in is None or float(money_in) > 0  # type: ignore[arg-type]
        assert money_out is None or float(money_out) < 0  # type: ignore[arg-type]


def test_the_fineco_sample_has_ordinary_and_investment_movements() -> None:
    kinds = {r[4] for r in fineco_rows()}
    assert {"Bonifico Istantaneo", "Compravendita Titoli", "Stacco Cedole Italia",
            "Ritenuta su Cedole", "Imposta bollo dossier titoli"} <= kinds  # fmt: skip
    days = {(r[0].date().isoformat(), r[2]) for r in fineco_rows()}  # type: ignore[union-attr]
    assert ("2026-10-02", 650) in days  # the October transfer is already in the fake ledger
    assert ("2026-11-03", 650) in days  # November's is the Intesa sample's outgoing transfer


OTHER = ROOT / "config.example" / "bank" / "altra_banca_statement.xlsx"


def test_the_third_bank_sample_is_generated_byte_for_byte_the_same() -> None:
    first, second = script().other_bank(), script().other_bank()
    assert first == second
    assert OTHER.read_bytes() == first, "run `make bank-samples` and commit the result"


def test_the_third_bank_is_one_lodestar_has_no_map_for() -> None:
    from lodestar.domain.bank_formats import recognise

    [sheet] = inspect(OTHER)
    assert (sheet.name, sheet.header_row, sheet.data_rows) == ("Statement", 4, 6)
    rows = list(openpyxl.load_workbook(OTHER, read_only=True).active.iter_rows(values_only=True))
    assert recognise(rows) is None
