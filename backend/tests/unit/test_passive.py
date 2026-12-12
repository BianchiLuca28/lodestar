"""Market-timing language in the user's own words (#197): the plan follows its calendar."""

import pytest

from lodestar.domain.passive import timing_words


@pytest.mark.parametrize(
    "text",
    [
        "compro quando la borsa scende",
        "investo solo quando il mercato scende",
        "investo solo se il mercato è basso",
        "aspetto che i tassi salgano",
        "dipende dal mercato",
        "compro sui ribassi",
        "entro appena i prezzi calano",
        "300, ma di più se la borsa crolla",
    ],
)
def test_market_timing_in_an_answer_is_found(text: str) -> None:
    assert timing_words(text)


@pytest.mark.parametrize(
    "text",
    [
        "voglio comprare casa nel 2031",
        "compro casa quando avrò 22.000 €",
        "risparmiare per la casa e viaggiare",
        "il 27 di ogni mese",
        "Lavoro come impiegata a Bologna, affitto un bilocale",
        "350 al mese",
    ],
)
def test_ordinary_answers_are_not_market_timing(text: str) -> None:
    assert timing_words(text) == []
