"""Invoices and bills (issue #157, ADR 0029): which date a document is recorded on, and who the
customer is, so the issuer is never taken for the user."""

from datetime import date

import pytest

from lodestar.domain.receipts import customer_names, document_day, receipt_date

SENT = date(2026, 12, 6)


def test_a_bill_is_recorded_on_its_due_date_even_when_still_ahead() -> None:
    # the money leaves on the due date: a later bank import then finds it already recorded
    assert document_day("10/11/2026", "28/12/2026", SENT) == (date(2026, 12, 28), None)
    assert document_day("10/11/2026", "30/11/2026", SENT) == (date(2026, 11, 30), None)


def test_without_a_due_date_the_issue_date_counts() -> None:
    assert document_day("05/12/2026", None, SENT) == (date(2026, 12, 5), None)
    assert document_day(None, None, SENT) == (None, None)


def test_a_due_date_too_far_ahead_or_unreadable_falls_back_to_the_issue_date_with_a_note() -> None:
    day, note = document_day("01/12/2026", "15/03/2027", SENT)
    assert day == date(2026, 12, 1)
    assert note == "due date '15/03/2027' more than 60 days ahead: the issue date is used"
    day, note = document_day("01/12/2026", "fine mese", SENT)
    assert day == date(2026, 12, 1)
    assert note == "due date 'fine mese' not readable: the issue date is used"


def test_a_document_date_may_lie_ahead_only_up_to_the_given_day() -> None:
    assert receipt_date("28/12/2026", SENT) is None
    assert receipt_date("28/12/2026", SENT, latest=date(2027, 1, 1)) == date(2026, 12, 28)


@pytest.mark.parametrize(
    ("text", "names"),
    [
        ("ENERGIA CHIARA SPA\nIntestatario: MARIO ROSSI\nVia Roma 1", ["MARIO ROSSI"]),
        ("Officina Bassi\nCliente\n\nGiulia Verdi\nVia Po 3", ["Giulia Verdi"]),
        ("Spett.le Mario Rossi", ["Mario Rossi"]),
        ("Contraente: Giulia Verdi", ["Giulia Verdi"]),
        ("DESTINATARIO: Rossi Mario - CF RSSMRA80A01H501U", ["Rossi Mario - CF RSSMRA80A01H501U"]),
        ("Codice cliente: 1234\nTOTALE 40,00", []),
        ("Cliente n. 88231", []),
    ],
)
def test_the_customer_is_the_name_after_its_label(text: str, names: list[str]) -> None:
    assert customer_names(text) == names
