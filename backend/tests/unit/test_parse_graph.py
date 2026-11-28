import json
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, BaseMessage

from lodestar.ai.graphs.parse_message import ParseContext, parse_message
from lodestar.config.loader import load_config

EXAMPLE = Path(__file__).parents[3] / "config.example"
SENT = datetime(2026, 3, 14, 19, 30, tzinfo=UTC)  # Saturday evening in Rome


class Recording(GenericFakeChatModel):
    """A fake chat model that also keeps the prompts it was given."""

    prompts: list[list[BaseMessage]] = []

    def invoke(self, input: Any, *args: Any, **kwargs: Any) -> Any:  # noqa: A002
        self.prompts.append(list(input))
        return super().invoke(input, *args, **kwargs)


def model(*answers: object) -> Recording:
    texts = [a if isinstance(a, str) else json.dumps(a) for a in answers]
    return Recording(messages=iter([AIMessage(content=t) for t in texts]), prompts=[])


def line(**kw: Any) -> dict[str, Any]:
    base = {
        "date_text": None,
        "amount": "50.00",
        "from_account": "Banca Aurora",
        "to_account": None,
        "category": "🍝 Ristoranti",
        "subcategory": "Pizzeria",
        "note": "Zi Nenè",
        "tag": None,
    }
    return base | kw


def context() -> ParseContext:
    return ParseContext.from_config(load_config(EXAMPLE))


def test_valid_answer_gives_the_lines() -> None:
    fake = model(
        {"lines": [line(), line(amount="25.00", from_account=None, to_account="Banca Aurora")]}
    )
    result = parse_message(fake, context(), "Zi Nenè 50€, Marco me ne ha ridati 25", SENT)
    assert result.review_note is None
    assert [r.amount for r in result.lines] == [Decimal("50.00"), Decimal("25.00")]
    assert result.lines[0].date == date(2026, 3, 14)
    assert len(fake.prompts) == 1


def test_invalid_category_is_retried_with_the_errors() -> None:
    fake = model({"lines": [line(category="Pizza")]}, {"lines": [line()]})
    result = parse_message(fake, context(), "pizza 50", SENT)
    assert result.review_note is None
    assert result.lines[0].category == "🍝 Ristoranti"
    retry_prompt = str(fake.prompts[1][-1].content)
    assert "unknown category 'Pizza'" in retry_prompt


def test_malformed_json_is_retried() -> None:
    fake = model("certo! ecco", {"lines": [line()]})
    assert parse_message(fake, context(), "pizza 50", SENT).review_note is None


def test_two_bad_answers_give_a_draft_flagged_for_review() -> None:
    fake = model({"lines": [line(category="Pizza")]}, {"lines": [line(category="Pizza")]})
    result = parse_message(fake, context(), "pizza 50", SENT)
    assert result.review_note is not None
    assert "Pizza" in result.review_note
    assert result.lines[0].category == "Pizza"  # kept, so the user can fix it in the Inbox
    assert len(fake.prompts) == 2


def test_a_future_date_is_rejected() -> None:
    fake = model({"lines": [line(date_text="20/03/2026")]}, {"lines": [line()]})
    result = parse_message(fake, context(), "pizza 50", SENT)
    assert "future" in str(fake.prompts[1][-1].content)
    assert result.lines[0].date == date(2026, 3, 14)


def test_the_date_words_are_resolved_in_code_from_the_send_day() -> None:
    # SENT is Saturday 14 March 2026 in Rome.
    fake = model(
        {
            "lines": [
                line(date_text="giovedì"),
                line(date_text="ieri"),
                line(date_text="il 2 marzo"),
                line(date_text=None),
            ]
        }
    )
    result = parse_message(fake, context(), "gelato giovedì 3, ... 50", SENT)
    assert [r.date for r in result.lines] == [
        date(2026, 3, 12),
        date(2026, 3, 13),
        date(2026, 3, 2),
        date(2026, 3, 14),
    ]
    assert result.review_note is None


def test_a_date_computed_by_the_model_is_ignored() -> None:
    fake = model({"lines": [line(date="2026-01-01", date_text="ieri")]})
    assert parse_message(fake, context(), "ieri pizza 50", SENT).lines[0].date == date(2026, 3, 13)


def test_unclear_date_words_flag_the_draft_without_guessing_or_retrying() -> None:
    fake = model({"lines": [line(date_text="la settimana scorsa")]})
    result = parse_message(fake, context(), "pizza la settimana scorsa 50", SENT)
    assert result.review_note is not None and "la settimana scorsa" in result.review_note
    assert result.lines[0].date == date(2026, 3, 14)  # placeholder the user must check
    assert len(fake.prompts) == 1


def test_no_lines_is_an_error() -> None:
    fake = model({"lines": []}, {"lines": []})
    assert parse_message(fake, context(), "ciao", SENT).review_note is not None


def test_prompt_gives_the_send_date_in_rome_with_its_weekday_and_the_catalog() -> None:
    late = datetime(2026, 3, 14, 23, 30, tzinfo=UTC)  # already Sunday 15 in Rome
    fake = model({"lines": [line()]})
    parse_message(fake, context(), "ieri pizza 50", late)
    system = str(fake.prompts[0][0].content)
    assert "2026-03-15 (Sunday)" in system
    assert "Banca Aurora" in system
    assert "🍝 Ristoranti" in system and "Pizzeria" in system


def test_retrieved_examples_are_in_the_prompt() -> None:
    from lodestar.adapters.db.examples_index import Example

    seen: list[str] = []

    def retriever(text: str) -> list[Example]:
        seen.append(text)
        return [Example("Zi Nenè", "🍝 Ristoranti", "Pizzeria", "Banca Aurora", None)] * 7

    fake = model({"lines": [line()]})
    parse_message(fake, context(), "zi nene 50", SENT, retriever)
    system = str(fake.prompts[0][0].content)
    assert seen == ["zi nene"]  # the amount is not part of the search
    assert '"Zi Nenè" → category "🍝 Ristoranti", subcategory "Pizzeria"' in system
    assert system.count('"Zi Nenè" →') == 5


def test_the_search_leaves_out_the_paying_account() -> None:
    seen: list[str] = []

    def retriever(text: str) -> list[Any]:
        seen.append(text)
        return []

    parse_message(model({"lines": [line()]}), context(), "colazione 50 contanti", SENT, retriever)
    assert seen == ["colazione"]


def test_a_failing_retriever_parses_without_examples() -> None:
    def broken(text: str) -> list[Any]:
        raise ConnectionError("embedder is off")

    fake = model({"lines": [line()]})
    result = parse_message(fake, context(), "pizza 50", SENT, broken)
    assert result.review_note is None
    assert "No past examples" in str(fake.prompts[0][0].content)


def with_altro() -> ParseContext:
    from dataclasses import replace

    from lodestar.domain.ledger import Catalog

    ctx = context()
    categories = dict(ctx.catalog.categories)
    categories["🍝 Ristoranti"] = categories["🍝 Ristoranti"] | {"Altro"}
    cats = [(n, [*s, "Altro"] if n == "🍝 Ristoranti" else s) for n, s in ctx.categories]
    return replace(ctx, catalog=Catalog(ctx.catalog.accounts, categories), categories=cats)


def test_no_subcategory_is_saved_as_altro_when_the_category_has_it() -> None:
    fake = model({"lines": [line(subcategory=None), line(category="❓ Varie", subcategory=None)]})
    result = parse_message(fake, with_altro(), "pizza 50, varie 3", SENT)
    assert [r.subcategory for r in result.lines] == ["Altro", "Altro"]  # Varie: free list
    assert result.review_note is None


def test_examples_without_a_subcategory_are_shown_with_altro() -> None:
    from lodestar.adapters.db.examples_index import Example

    def retriever(text: str) -> list[Example]:
        return [Example("Zi Nenè", "🍝 Ristoranti", None, "Banca Aurora", None)]

    fake = model({"lines": [line()]})
    parse_message(fake, with_altro(), "zi nene 50", SENT, retriever)
    assert '"Zi Nenè" → category "🍝 Ristoranti", subcategory "Altro"' in str(
        fake.prompts[0][0].content
    )


def test_the_prompt_teaches_the_words_for_money_coming_back() -> None:
    fake = model({"lines": [line()]})
    parse_message(fake, context(), "ritorno pub sofia 50", SENT)
    system = str(fake.prompts[0][0].content)
    for word in ('"ritorno', '"storno', '"rimborso', '"da <person>'):
        assert word in system


def test_subcategories_used_in_the_past_are_listed_most_used_first() -> None:
    ctx = context().with_subcategories(
        {"❓ Varie": ["Regalini", "Multe"], "🍝 Ristoranti": ["Sushi"]}
    )
    fake = model({"lines": [line()]})
    parse_message(fake, ctx, "pizza 50", SENT)
    system = str(fake.prompts[0][0].content)
    assert "- ❓ Varie: Regalini, Multe" in system
    assert "- 🍝 Ristoranti: Sushi, Trattoria, Pizzeria, Aperitivo, Caffè" in system


def with_amazon() -> ParseContext:
    from dataclasses import replace

    from lodestar.domain.ledger import Catalog

    ctx = context()
    categories = {**ctx.catalog.categories, "📦 Amazon": frozenset({"Altro"})}
    return replace(
        ctx,
        catalog=Catalog(ctx.catalog.accounts, categories),
        categories=[*ctx.categories, ("📦 Amazon", ["Altro"])],
    )


def test_purchases_on_amazon_go_under_the_amazon_category() -> None:
    fake = model({"lines": [line()]})
    parse_message(fake, with_amazon(), "amazon cavo ethernet 50", SENT)
    system = str(fake.prompts[0][0].content)
    assert 'bought on Amazon goes under "📦 Amazon"' in system


def test_no_amazon_rule_without_an_amazon_category() -> None:
    fake = model({"lines": [line()]})
    parse_message(fake, context(), "pizza 50", SENT)
    assert "bought on Amazon" not in str(fake.prompts[0][0].content)


def test_an_amount_not_in_the_message_is_retried_then_flagged() -> None:
    invented = {"lines": [line(amount="44.00"), line(amount="0.01")]}
    fake = model(invented, invented)
    result = parse_message(fake, context(), "reso a sofia ferragosto + regalo 44,00", SENT)
    assert "amount 0.01 is not written in the message" in str(fake.prompts[1][-1].content)
    assert result.review_note is not None and "0.01" in result.review_note
    assert [r.amount for r in result.lines] == [Decimal("44.00"), Decimal("0.01")]  # kept


def test_lines_with_amounts_from_the_message_pass() -> None:
    three = {"lines": [line(amount="12"), line(amount="1.20"), line(amount="2.50")]}
    fake = model(three)
    result = parse_message(fake, context(), "mercato 12, caffè 1,20 e pane 2,50", SENT)
    assert result.review_note is None
    assert len(fake.prompts) == 1


def test_thousands_in_the_message_match_the_amount() -> None:
    fake = model({"lines": [line(amount="1234.50")]})
    assert parse_message(fake, context(), "affitto 1.234,50", SENT).review_note is None


def previous_draft() -> list[Any]:
    from lodestar.domain.ledger import LineInput

    return [
        LineInput(
            date=date(2026, 3, 13),
            amount=Decimal("50.00"),
            from_account="Banca Aurora",
            to_account=None,
            category="🍝 Ristoranti",
            subcategory="Pizzeria",
            note="Zi Nenè",
            tag=None,
            exclude_from_stats=False,
        )
    ]


def test_a_correction_shows_the_model_the_message_the_draft_and_the_correction() -> None:
    from lodestar.ai.graphs.parse_message import correct_draft

    fake = model({"lines": [line(date_text="13/03/2026", from_account="Contanti")]})
    result = correct_draft(
        fake, context(), "ieri zi nenè 50", previous_draft(), "no, era contanti", SENT
    )
    request = str(fake.prompts[0][-1].content)
    assert "ieri zi nenè 50" in request and "no, era contanti" in request
    assert '"date_text": "13/03/2026"' in request and '"amount": "50.00"' in request
    assert result.review_note is None
    assert result.lines[0].from_account == "Contanti"
    assert result.lines[0].date == date(2026, 3, 13)


def test_dates_in_a_correction_count_from_the_original_message() -> None:
    from lodestar.ai.graphs.parse_message import correct_draft

    fake = model({"lines": [line(date_text="l'altro ieri")]})
    # SENT is the original message's send time, whenever the reply arrives.
    result = correct_draft(fake, context(), "pizza 50", previous_draft(), "era l'altro ieri", SENT)
    assert result.lines[0].date == date(2026, 3, 12)


def test_a_correction_may_bring_a_new_amount_but_not_an_invented_one() -> None:
    from lodestar.ai.graphs.parse_message import correct_draft

    fake = model({"lines": [line(amount="12.00")]})
    ok = correct_draft(fake, context(), "zi nenè 50", previous_draft(), "era 12", SENT)
    assert ok.review_note is None

    invented = {"lines": [line(amount="7.00")]}
    bad = correct_draft(
        model(invented, invented), context(), "zi nenè 50", previous_draft(), "era meno", SENT
    )
    assert bad.review_note is not None and "7.00" in bad.review_note


def test_a_correction_searches_examples_with_the_message_and_the_correction() -> None:
    from lodestar.ai.graphs.parse_message import correct_draft

    seen: list[str] = []

    def retriever(text: str) -> list[Any]:
        seen.append(text)
        return []

    fake = model({"lines": [line()]})
    correct_draft(fake, context(), "cena 50", previous_draft(), "era una pizzeria", SENT, retriever)
    assert seen == ["cena era una pizzeria"]


def in_trip() -> ParseContext:
    from dataclasses import replace

    return replace(context(), trip_tag="Vacanza Zante - 2026")


def test_an_active_trip_tags_the_lines_the_model_left_untagged() -> None:
    fake = model({"lines": [line(tag=None), line(amount="3", tag="Lavoro")]})
    result = parse_message(fake, in_trip(), "pizza 50, caffè 3 lavoro", SENT)
    assert [r.tag for r in result.lines] == ["Vacanza Zante - 2026", "Lavoro"]


def test_without_a_trip_lines_stay_untagged() -> None:
    result = parse_message(model({"lines": [line(tag=None)]}), context(), "pizza 50", SENT)
    assert result.lines[0].tag is None


def test_a_correction_may_remove_the_trip_tag() -> None:
    from lodestar.ai.graphs.parse_message import correct_draft

    fake = model({"lines": [line(tag=None)]})
    result = correct_draft(fake, in_trip(), "pizza 50", previous_draft(), "senza tag", SENT)
    assert result.lines[0].tag is None
