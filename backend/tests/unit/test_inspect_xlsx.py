"""The bank export inspector: structure only, never values (issue #133)."""

import datetime as dt
from pathlib import Path

import openpyxl
import pytest

from lodestar.jobs.inspect_xlsx import EXIT_INVALID, EXIT_OK, inspect, main, render

SECRET = "IT60X0542811101000000123456"


def workbook(path: Path, sheets: dict[str, list[list[object]]]) -> Path:
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for row in rows:
            ws.append(row)
    wb.save(path)
    return path


def statement(tmp_path: Path) -> Path:
    preamble: list[list[object]] = [
        [None, "Conti e Carte:", "Conto 1000 / 00001234"],
        [],
        [None, "I movimenti selezionati sono:", 2, "Tipo operazione: "],
        [None, "Data inizio periodo:", "01/11/2026", "", ""],
    ]
    header: list[object] = ["Data", "Operazione", "Dettagli", "Importo", None]
    rows: list[list[object]] = [
        [dt.datetime(2026, 11, 3), "Coop", f"Bonifico {SECRET}", -12.5],
        [dt.datetime(2026, 11, 2), "Stipendio", "Mensilità", 1800.0],
        [],
    ]
    return workbook(tmp_path / "statement.xlsx", {"Lista": preamble + [header] + rows})


def test_the_header_is_found_after_the_preamble(tmp_path: Path) -> None:
    [sheet] = inspect(statement(tmp_path))
    assert (sheet.name, sheet.header_row, sheet.data_rows) == ("Lista", 5, 2)


def test_each_column_has_its_name_and_type(tmp_path: Path) -> None:
    [sheet] = inspect(statement(tmp_path))
    assert [(c.letter, c.name, c.kind) for c in sheet.columns] == [
        ("A", "Data", "data"),
        ("B", "Operazione", "testo"),
        ("C", "Dettagli", "testo"),
        ("D", "Importo", "numero"),
    ]


def test_no_value_below_the_header_is_ever_printed(tmp_path: Path) -> None:
    text = render(inspect(statement(tmp_path)))
    assert SECRET not in text and "Coop" not in text and "1800" not in text
    assert "Conto 1000" not in text  # the preamble is counted, not shown
    assert "Importo" in text and "4 righe prima dell'intestazione (riga 5)" in text


def test_every_sheet_is_inspected_and_mixed_columns_say_so(tmp_path: Path) -> None:
    path = workbook(
        tmp_path / "two.xlsx",
        {
            "Uno": [
                ["Data", "Nota", "Vuota"],
                ["03/11/2026", "x", None],
                [dt.date(2026, 11, 4), "y"],
            ],
            "Due": [],
        },
    )
    first, second = inspect(path)
    assert [(c.name, c.kind) for c in first.columns] == [
        ("Data", "data, testo"),
        ("Nota", "testo"),
        ("Vuota", "vuota"),
    ]
    assert (second.name, second.header_row, second.data_rows) == ("Due", None, 0)
    assert "nessuna intestazione" in render([second])


def test_the_command_prints_the_structure(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main([str(statement(tmp_path))]) == EXIT_OK
    out = capsys.readouterr().out
    assert 'Foglio "Lista"' in out and SECRET not in out


@pytest.mark.parametrize("name", ["missing.xlsx", "not-a-workbook.xlsx"])
def test_an_unreadable_file_is_one_line_and_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    path = tmp_path / name
    if name.startswith("not"):
        path.write_text("Data;Importo\n03/11/2026;-12,50\n", encoding="utf-8")
    assert main([str(path)]) == EXIT_INVALID
    err = capsys.readouterr().err.strip()
    assert len(err.splitlines()) == 1 and name in err
