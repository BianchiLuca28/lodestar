"""The local model guesses an unknown bank export's columns, once per file (issue #144): a valid
guess pre-fills the user's form, an invalid one is retried once and then dropped."""

import json
from typing import Any

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from lodestar.adapters.bank_xlsx import Column, Table
from lodestar.ai.graphs.guess_columns import _request, guess_columns
from lodestar.domain.bank_formats import Columns

TABLE = Table(
    sheet="Statement",
    header_row=4,
    columns=[
        Column("Date", "testo"),
        Column("Description", "testo"),
        Column("Amount", "testo"),
        Column("Currency", "testo"),
        Column("State", "testo"),
    ],  # fmt: skip
    rows=[
        ["2026-11-18 14:02:11", "Coffee Lab", "-3.20", "EUR", "COMPLETED"],
        ["2026-11-16 09:00:00", "Bookshop", "-12.50", "EUR", "PENDING"],
    ],  # fmt: skip
    data_rows=2,
    values={"Currency": ["EUR"], "State": ["COMPLETED", "PENDING"]},
)
GOOD = {"date": "Date", "note": "Description", "amount": "Amount", "money_in": None,
        "money_out": None, "details": None, "hint": None, "status": "State",
        "skip": ["PENDING"], "date_format": "ymd", "decimal": "."}  # fmt: skip


def fake(*answers: Any) -> GenericFakeChatModel:
    texts = [a if isinstance(a, str) else json.dumps(a) for a in answers]
    return GenericFakeChatModel(messages=iter([AIMessage(content=t) for t in texts]))


def test_a_valid_guess_fills_the_form() -> None:
    guess = guess_columns(fake(GOOD), TABLE)
    assert guess.columns == Columns(date="Date", note="Description", amount="Amount",
                                    status="State", skip=("PENDING",), date_format="ymd",
                                    decimal=".")  # fmt: skip
    assert guess.attempts == 1


@pytest.mark.parametrize(
    "wrong",
    [
        GOOD | {"amount": "Importo"},  # not a column of the file
        GOOD | {"skip": ["FAILED"]},  # not a value of the status column
        GOOD | {"amount": None},  # no amount at all
        GOOD | {"date": None},
        "the date is in the first column",  # not JSON
    ],
)
def test_an_invalid_guess_is_retried_once_then_the_form_starts_empty(wrong: Any) -> None:
    assert guess_columns(fake(wrong, wrong), TABLE).columns is None
    retried = guess_columns(fake(wrong, GOOD), TABLE)
    assert retried.columns is not None and retried.attempts == 2


def test_the_model_sees_the_header_the_rows_and_the_few_values() -> None:
    request = _request(TABLE)
    assert "- Amount: testo" in request
    assert "2026-11-18 14:02:11 | Coffee Lab | -3.20 | EUR | COMPLETED" in request
    assert "- State: COMPLETED, PENDING" in request


def test_a_model_that_is_down_raises_to_the_caller() -> None:
    class Down(GenericFakeChatModel):
        def invoke(self, *args: Any, **kwargs: Any) -> Any:
            raise ConnectionError("ollama is off")

    with pytest.raises(ConnectionError):
        guess_columns(Down(messages=iter([])), TABLE)
