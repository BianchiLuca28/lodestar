"""Category suggestions for imported bank lines (issue #137), with a scripted chat model."""

import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, BaseMessage

from lodestar.adapters.db.examples_index import Example
from lodestar.ai.graphs.parse_message import ParseContext
from lodestar.ai.graphs.suggest_category import BankMovement, suggest_category
from lodestar.config.loader import load_config
from lodestar.domain.ledger import LineInput
from lodestar.domain.review_notes import decode, note

EXAMPLE = Path(__file__).parents[3] / "config.example"


class Recording(GenericFakeChatModel):
    """A fake chat model that also keeps the prompts it was given."""

    prompts: list[list[BaseMessage]] = []

    def invoke(self, input: Any, *args: Any, **kwargs: Any) -> Any:  # noqa: A002
        self.prompts.append(list(input))
        return super().invoke(input, *args, **kwargs)


class Down(GenericFakeChatModel):
    """The model server is off."""

    def invoke(self, input: Any, *args: Any, **kwargs: Any) -> Any:  # noqa: A002
        raise ConnectionError("connection refused")


def model(*answers: object) -> Recording:
    texts = [a if isinstance(a, str) else json.dumps(a, ensure_ascii=False) for a in answers]
    return Recording(messages=iter([AIMessage(content=t) for t in texts]), prompts=[])


def context() -> ParseContext:
    return ParseContext.from_config(load_config(EXAMPLE))


def movement(out: bool = True, hint: str | None = "Ristoranti e bar") -> BankMovement:
    line = LineInput(
        date=date(2026, 11, 16),
        amount=Decimal("38.50"),
        from_account="Banca Aurora" if out else None,
        to_account=None if out else "Banca Aurora",
        category="",
        subcategory=None,
        note="Trattoria Da Nello Bologna",
        tag=None,
        exclude_from_stats=False,
    )
    details = "Effettuato Il 16/11/2026 Alle Ore 2015 Mediante La Carta 5167 Presso Da Nello"
    return BankMovement(line=line, details=details, hint=hint)


PAST = [Example("Da Nello", "🍝 Ristoranti", "Trattoria", "Banca Aurora", None)]


def test_a_valid_pick_is_the_suggestion() -> None:
    fake = model({"category": "🍝 Ristoranti", "subcategory": "Trattoria"})
    result = suggest_category(fake, context(), movement(), PAST)
    assert (result.category, result.subcategory, result.review_note) == (
        "🍝 Ristoranti",
        "Trattoria",
        None,
    )
    assert result.attempts == 1


def test_the_prompt_has_the_description_hint_amount_direction_and_examples() -> None:
    fake = model({"category": "🍝 Ristoranti", "subcategory": "Trattoria"})
    suggest_category(fake, context(), movement(), PAST)
    [prompt] = fake.prompts
    system, request = str(prompt[0].content), str(prompt[1].content)
    assert "🥦 Spesa: Supermercato, Mercato, Panificio" in system  # the configured list
    assert '"Da Nello" → category "🍝 Ristoranti", subcategory "Trattoria"' in system
    assert "Trattoria Da Nello Bologna" in request
    assert "Presso Da Nello" in request  # the details
    assert "Ristoranti e bar" in request  # the bank's category, as a hint
    assert "38.50" in request and "money out of Banca Aurora" in request


def test_money_in_says_so() -> None:
    fake = model({"category": "🍝 Ristoranti", "subcategory": "Trattoria"})
    suggest_category(fake, context(), movement(out=False, hint=None), [])
    request = str(fake.prompts[0][1].content)
    assert "money into Banca Aurora" in request
    assert "Bank's category: none" in request
    assert "No past examples" in str(fake.prompts[0][0].content)


def test_no_specific_subcategory_falls_back_to_altro_only_where_allowed() -> None:
    fake = model({"category": "❓ Varie", "subcategory": None})
    result = suggest_category(fake, context(), movement(), [])
    assert (result.category, result.subcategory) == ("❓ Varie", "Altro")  # any subcategory
    fake = model({"category": "🍝 Ristoranti", "subcategory": None})
    result = suggest_category(fake, context(), movement(), [])
    assert (result.category, result.subcategory) == ("🍝 Ristoranti", None)  # no "Altro" there


def test_an_invalid_pick_is_retried_with_the_errors() -> None:
    fake = model(
        {"category": "Ristorazione", "subcategory": None},
        {"category": "🍝 Ristoranti", "subcategory": "Trattoria"},
    )
    result = suggest_category(fake, context(), movement(), PAST)
    assert (result.category, result.review_note, result.attempts) == ("🍝 Ristoranti", None, 2)
    retry = str(fake.prompts[1][-1].content)
    assert "unknown category 'Ristorazione'" in retry


@pytest.mark.parametrize(
    "bad",
    [
        {"category": "🍝 Ristoranti", "subcategory": "Osteria"},  # not one of its subcategories
        "non so, forse ristorante",  # not JSON
    ],
)
def test_two_invalid_picks_leave_the_category_empty_with_a_note(bad: object) -> None:
    result = suggest_category(model(bad, bad), context(), movement(), PAST)
    assert (result.category, result.subcategory) == ("", None)  # never an invented category
    assert [n.code for n in decode(result.review_note)] == ["category_not_suggested"]
    assert result.attempts == 2


def test_no_fitting_category_leaves_it_empty_without_a_retry() -> None:
    fake = model({"category": None, "subcategory": None})
    result = suggest_category(fake, context(), movement(), PAST)
    assert (result.category, result.attempts) == ("", 1)
    assert decode(result.review_note) == [
        note("category_not_suggested", detail="no category fits this movement")
    ]


def test_an_unreachable_model_raises_for_the_caller_to_handle() -> None:
    with pytest.raises(ConnectionError):
        suggest_category(Down(messages=iter([])), context(), movement(), PAST)


def test_the_prompt_says_a_distributore_is_a_filling_station() -> None:
    """The user's rule (04/12/2026): "distributore" in a bank line is almost always fuel."""
    fake = model({"category": "🚲 Trasporti", "subcategory": "Carburante"})
    result = suggest_category(fake, context(), movement(), [])
    system = str(fake.prompts[0][0].content)
    assert "distributore" in system.lower() and "vending machine" in system
    assert (result.category, result.subcategory) == ("🚲 Trasporti", "Carburante")
