"""Load planned expenses from a CSV into an empty table (issue #167).

Columns: name, amount (e.g. 1234.56), expected_date (YYYY-MM-DD or empty), status (planned,
done or cancelled; empty means planned), note. Used by `make demo` for the fake persona and by
`make import-planned` for the user's own list. Refuses to run twice, like the initial import.
"""

import argparse
import csv
import sys
from collections.abc import Sequence
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

from lodestar.adapters.db.engine import db_path, make_engine, migrate
from lodestar.adapters.db.planned_expenses_repo import PlannedExpenseRepository
from lodestar.domain.errors import FieldError
from lodestar.domain.planned import STATUSES, PlannedSpec, PlannedStatus, validate


class PlannedNotEmpty(Exception):
    pass


def _row(row: dict[str, str], number: int) -> tuple[PlannedSpec, PlannedStatus]:
    try:
        amount = Decimal(row["amount"].strip())
        day = row.get("expected_date", "").strip()
        expected = date.fromisoformat(day) if day else None
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"riga {number}: {exc}") from exc
    status = (row.get("status") or "planned").strip()
    if status not in STATUSES:
        raise ValueError(f"riga {number}: stato sconosciuto {status!r}")
    try:
        spec = validate(PlannedSpec(row["name"], amount, expected, row.get("note")))
    except FieldError as exc:
        raise ValueError(f"riga {number}: {exc}") from exc
    return spec, status


def run_import(path: Path, data_dir: Path) -> int:
    """Write every row of the CSV; returns how many. Nothing is written if a row is invalid."""
    with path.open(encoding="utf-8", newline="") as file:
        rows = [_row(r, n) for n, r in enumerate(csv.DictReader(file), start=2)]
    db = db_path(data_dir)
    migrate(db)
    repo = PlannedExpenseRepository(make_engine(db))
    if repo.count() > 0:
        raise PlannedNotEmpty("Le spese pianificate ci sono già: l'import si fa una volta sola.")
    for spec, status in rows:
        repo.add(spec, status)
    return len(rows)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--data", type=Path, default=Path("data"))
    args = parser.parse_args(argv)
    try:
        written = run_import(args.file, args.data)
    except (PlannedNotEmpty, ValueError, OSError) as exc:
        print(exc, file=sys.stderr)
        return 1
    print(f"Spese pianificate importate: {written}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
