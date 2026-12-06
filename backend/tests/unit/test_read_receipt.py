"""A receipt photo → its merchant, date, total and payment (issue #140): the OCR model reads the
text, the parse model copies the fields, code turns them into values. Scripted fake models."""

import json
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, BaseMessage

from lodestar.ai.graphs.read_receipt import ReceiptImage, read_receipt
from lodestar.domain.receipts import Document

TEXT = """MERCATO FRESCO SPA
Piazza Aldrovandi 3 - Bologna
DOCUMENTO COMMERCIALE
MOZZARELLA 1,99
PASSATA 1,15
TOTALE COMPLESSIVO 4,48
Pagamento elettronico 4,48
15/11/26 11:20
DOCUMENTO N. 2158"""
SENT = date(2026, 11, 16)
IMAGE = ReceiptImage(b"\xff\xd8fake-jpeg", "image/jpeg")
GOOD = {"merchant": "Mercato Fresco", "date_text": "15/11/26", "total": "4,48", "payment": "card"}


class Recording(GenericFakeChatModel):
    prompts: list[list[BaseMessage]] = []

    def invoke(self, input: Any, *args: Any, **kwargs: Any) -> Any:  # noqa: A002
        self.prompts.append(list(input))
        return super().invoke(input, *args, **kwargs)


def model(*answers: object) -> Recording:
    texts = [a if isinstance(a, str) else json.dumps(a) for a in answers]
    return Recording(messages=iter([AIMessage(content=t) for t in texts]), prompts=[])


def test_the_photo_goes_to_the_ocr_model_and_its_text_to_the_parse_model() -> None:
    vision, parse = model(TEXT), model(GOOD)
    result = read_receipt(vision, parse, IMAGE, SENT)
    [ocr] = vision.prompts
    blocks = ocr[0].content
    assert isinstance(blocks, list)
    image = next(b for b in blocks if isinstance(b, dict) and b["type"] == "image_url")
    assert image["image_url"]["url"].startswith("data:image/jpeg;base64,")
    [prompt] = parse.prompts
    assert "TOTALE COMPLESSIVO 4,48" in str(prompt[-1].content)
    assert result.text == TEXT
    assert (result.merchant, result.date, result.total, result.payment) == (
        "Mercato Fresco",
        date(2026, 11, 15),
        Decimal("4.48"),
        "card",
    )
    assert (result.review_note, result.attempts) == (None, 1)


def test_a_total_not_printed_on_the_receipt_is_retried_with_the_error() -> None:
    made_up = GOOD | {"total": "4,50"}
    parse = model(made_up, GOOD)
    result = read_receipt(model(TEXT), parse, IMAGE, SENT)
    assert (result.total, result.attempts) == (Decimal("4.48"), 2)
    assert "4,50" in str(parse.prompts[1][-1].content)  # the retry names the problem


@pytest.mark.parametrize(
    ("answer", "missing"),
    [
        (GOOD | {"total": None}, "total"),
        (GOOD | {"date_text": "21/11/2026"}, "date"),  # after the day it was sent
        ("not json at all", "JSON"),
    ],
)
def test_two_bad_answers_leave_the_field_empty_with_a_review_note(
    answer: object, missing: str
) -> None:
    result = read_receipt(model(TEXT), model(answer, answer), IMAGE, SENT)
    assert result.attempts == 2
    assert result.review_note is not None and missing in result.review_note
    if missing == "total":
        assert result.total is None and result.date == date(2026, 11, 15)  # the rest is kept
    if missing == "date":
        assert result.date is None and result.total == Decimal("4.48")


def test_no_payment_printed_is_no_payment_and_no_merchant_is_noted() -> None:
    result = read_receipt(
        model(TEXT), model(GOOD | {"payment": None, "merchant": None}), IMAGE, SENT
    )
    assert (result.payment, result.merchant, result.attempts) == (None, None, 1)
    assert result.review_note is not None and "merchant" in result.review_note


def test_a_photo_without_text_is_not_sent_to_the_parse_model() -> None:
    parse = model(GOOD)
    result = read_receipt(model("   "), parse, IMAGE, SENT)
    assert parse.prompts == []
    assert (result.total, result.attempts) == (None, 0)
    assert result.review_note is not None and "no text" in result.review_note


def test_what_the_document_is_for_is_copied_in_a_few_words() -> None:
    answer = GOOD | {"purpose": "  mozzarella, passata  "}
    result = read_receipt(model(TEXT), model(answer), IMAGE, SENT)
    assert result.purpose == "mozzarella, passata"
    assert read_receipt(model(TEXT), model(GOOD), IMAGE, SENT).purpose is None


# Invoices and bills (#157, ADR 0029)
BILL = """ENERGIA CHIARA S.p.A.
P.IVA 11223344556
Intestatario:
Giulia Verdi
Bolletta n. 2026/884512 del 10/11/2026
Totale imponibile 75,74
IVA 10% 7,57
TOTALE DA PAGARE 92,31
Scadenza: 28/11/2026"""
BILL_SENT = date(2026, 11, 12)
BILL_READ = {"merchant": "Energia Chiara", "date_text": "10/11/2026", "total": "92,31",
             "due_date_text": "28/11/2026", "payment": None}  # fmt: skip


def test_a_scanned_document_is_read_page_by_page_and_its_texts_joined() -> None:
    first, second = ReceiptImage(b"page-1", "image/jpeg"), ReceiptImage(b"page-2", "image/jpeg")
    vision, parse = (
        model("ENERGIA CHIARA S.p.A.\nTOTALE DA PAGARE 92,31", "Dettaglio consumi"),
        model(BILL_READ | {"date_text": None, "due_date_text": "28/11/2026"}),
    )
    result = read_receipt(vision, parse, Document((first, second)), BILL_SENT)
    assert len(vision.prompts) == 2
    assert result.text == "ENERGIA CHIARA S.p.A.\nTOTALE DA PAGARE 92,31\n\nDettaglio consumi"
    assert result.total == Decimal("92.31")


def test_a_pdf_s_own_text_is_read_without_the_ocr_model() -> None:
    vision, parse = model(), model(BILL_READ)
    result = read_receipt(vision, parse, Document((), BILL), BILL_SENT)
    assert vision.prompts == []
    assert "TOTALE DA PAGARE 92,31" in str(parse.prompts[0][-1].content)
    assert (result.text, result.merchant, result.total) == (
        BILL,
        "Energia Chiara",
        Decimal("92.31"),
    )


def test_a_bill_is_dated_on_its_due_date_still_ahead() -> None:
    result = read_receipt(model(), model(BILL_READ), Document((), BILL), BILL_SENT)
    assert (result.date, result.review_note) == (date(2026, 11, 28), None)


def test_the_customer_is_never_the_merchant_the_answer_is_retried() -> None:
    parse = model(BILL_READ | {"merchant": "Giulia Verdi"}, BILL_READ)
    result = read_receipt(model(), parse, Document((), BILL), BILL_SENT)
    assert (result.merchant, result.attempts) == ("Energia Chiara", 2)
    assert "customer" in str(parse.prompts[1][-1].content)


def test_a_customer_named_twice_leaves_the_merchant_empty_with_a_note() -> None:
    wrong = BILL_READ | {"merchant": "Giulia Verdi"}
    result = read_receipt(model(), model(wrong, wrong), Document((), BILL), BILL_SENT)
    assert result.merchant is None and result.total == Decimal("92.31")
    assert result.review_note is not None and "customer" in result.review_note
