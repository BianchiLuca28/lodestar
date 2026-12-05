"""Bank formats as column maps, read into ledger lines by code (issue #134, ADR 0024)."""

import datetime as dt
from decimal import Decimal

import pytest

from lodestar.domain.bank_formats import (
    FINECO,
    FORMATS,
    INTESA,
    BankLine,
    ColumnMap,
    FinalBalance,
    SecurityMovement,
    Skipped,
    find_header,
    read_statement,
    recognise,
)

ACCOUNT = "Banca Aurora"
HEADER = ("Data", "Operazione", "Dettagli", "Conto o carta", "Contabilizzazione", "Categoria ",
          "Valuta", "Importo")  # fmt: skip


def intesa(*rows: tuple[object, ...]) -> list[tuple[object, ...]]:
    preamble: list[tuple[object, ...]] = [
        (None, "Conti e Carte:", "Conto 1000 / 00001234"),
        (None, "I movimenti selezionati sono:", 2.0, "Tipo operazione: "),
        (),
    ]
    return [*preamble, HEADER, *rows, (None,) * 8]


def row(day: object, operation: str, amount: object, booked: str = "SI") -> tuple[object, ...]:
    return (day, operation, f"Dettagli di {operation}", "Conto 1000/00001234", booked,
            "Altre uscite", "EUR", amount)  # fmt: skip


def test_the_header_is_found_below_the_preamble() -> None:
    assert find_header(intesa()) == 3


def test_a_format_is_recognised_by_its_header() -> None:
    assert recognise(intesa()) == INTESA
    assert recognise([("Data", "Descrizione", "Importo")]) is None
    assert INTESA in FORMATS


def test_money_out_is_an_expense_and_money_in_an_income() -> None:
    result = read_statement(
        intesa(
            row(dt.datetime(2026, 11, 12), "Coop Bologna", -61.27),
            row(dt.datetime(2026, 10, 27), "Stipendio O Pensione", 2150.0),
        ),
        INTESA,
        ACCOUNT,
    )
    assert result.lines == [
        BankLine(5, dt.date(2026, 11, 12), Decimal("61.27"), ACCOUNT, None, "Coop Bologna",
                 "Dettagli di Coop Bologna", "Altre uscite"),
        BankLine(6, dt.date(2026, 10, 27), Decimal("2150.00"), None, ACCOUNT,
                 "Stipendio O Pensione", "Dettagli di Stipendio O Pensione", "Altre uscite"),
    ]  # fmt: skip
    assert result.skipped == []


def test_amounts_are_exact_cents_from_numbers_and_italian_text() -> None:
    result = read_statement(
        intesa(
            row(dt.datetime(2026, 11, 1), "Float", -0.1 - 0.2),  # 0.30000000000000004
            row("03/11/2026", "Testo", "-1.234,56"),
        ),
        INTESA,
        ACCOUNT,
    )
    assert [(line.day, line.amount) for line in result.lines] == [
        (dt.date(2026, 11, 1), Decimal("0.30")),
        (dt.date(2026, 11, 3), Decimal("1234.56")),
    ]


def test_rows_that_cannot_be_read_are_skipped_with_their_reason() -> None:
    result = read_statement(
        intesa(
            row(dt.datetime(2026, 11, 20), "Non contabilizzato", -23.40, booked="NO"),
            row(dt.datetime(2026, 11, 19), "Zero", 0.0),
            row("ieri", "Data strana", -5.0),
            row(dt.datetime(2026, 11, 18), "Importo strano", "dieci euro"),
            row(dt.datetime(2026, 11, 17), "Troppi decimali", -1.005),
        ),
        INTESA,
        ACCOUNT,
    )
    assert result.lines == []
    assert result.skipped == [
        Skipped(5, "notBooked"),
        Skipped(6, "zeroAmount"),
        Skipped(7, "badDate"),
        Skipped(8, "badAmount"),
        Skipped(9, "badAmount"),
    ]


IN_OUT = ColumnMap(
    name="in_out",
    label="Banca di prova",
    header=("Data", "Entrate", "Uscite", "Descrizione"),
    date="Data",
    money_in="Entrate",
    money_out="Uscite",
    note="Descrizione",
)


def test_a_format_with_money_in_and_out_columns() -> None:
    rows = [
        ("Data", "Entrate", "Uscite", "Descrizione"),
        (dt.datetime(2026, 11, 3), 650, None, "Bonifico"),
        (dt.datetime(2026, 10, 7), None, -4, "Imposta bollo"),
        (dt.datetime(2026, 10, 6), 5, -4, "Entrambe"),
    ]
    result = read_statement(rows, IN_OUT, "Broker Orsa")
    assert [(r.amount, r.from_account, r.to_account) for r in result.lines] == [
        (Decimal("650.00"), None, "Broker Orsa"),
        (Decimal("4.00"), "Broker Orsa", None),
    ]
    assert result.skipped == [Skipped(4, "badAmount")]  # in and out on one row: unclear


def test_a_line_becomes_a_draft_line_to_categorise() -> None:
    line = BankLine(5, dt.date(2026, 11, 12), Decimal("61.27"), ACCOUNT, None, "Coop", "Carta")
    draft = line.to_line()
    assert (draft.date, draft.amount, draft.from_account, draft.to_account) == (
        dt.date(2026, 11, 12),
        Decimal("61.27"),
        ACCOUNT,
        None,
    )
    assert (draft.category, draft.subcategory, draft.note, draft.exclude_from_stats) == (
        "",
        None,
        "Coop",
        False,
    )


# De-duplication (issue #135)

from lodestar.domain.bank_formats import Known, reconcile  # noqa: E402

DAY = dt.date(2026, 11, 12)


def bank(amount: str, day: dt.date = DAY, out: bool = True, row: int = 20) -> BankLine:
    return BankLine(row, day, Decimal(amount), ACCOUNT if out else None,
                    None if out else ACCOUNT, "Coop", None)  # fmt: skip


def known(
    id_: int, amount: str, day: dt.date = DAY, out: bool = True, other: str | None = None
) -> Known:
    if out:
        return Known(id_, day, Decimal(amount), ACCOUNT, other)
    return Known(id_, day, Decimal(amount), other, ACCOUNT)


def test_one_clear_match_in_the_ledger_is_skipped() -> None:
    result = reconcile([bank("61.27")], ledger=[known(7, "61.27")], inbox=[], account=ACCOUNT)
    assert (result.new, result.skipped) == ([], [Skipped(20, "inLedger", 7)])


def test_the_match_is_within_two_days_either_way() -> None:
    near = [known(1, "61.27", DAY - dt.timedelta(days=2))]
    far = [known(1, "61.27", DAY + dt.timedelta(days=3))]
    assert reconcile([bank("61.27")], near, [], ACCOUNT).skipped == [Skipped(20, "inLedger", 1)]
    assert reconcile([bank("61.27")], far, [], ACCOUNT).new == [bank("61.27")]


def test_direction_matters_and_a_reverse_match_is_to_check() -> None:
    refund = [known(3, "61.27", out=False)]  # money in, same amount: not this expense
    result = reconcile([bank("61.27")], refund, [], ACCOUNT)
    assert result.new == [bank("61.27")] and result.to_check == 1


def test_a_ledger_line_absorbs_one_movement_only() -> None:
    twice = [bank("3.20", row=20), bank("3.20", row=21)]  # two coffees, one in the ledger
    result = reconcile(twice, [known(9, "3.20")], [], ACCOUNT)
    assert result.skipped == [Skipped(20, "inLedger", 9)]
    assert result.new == [bank("3.20", row=21)] and result.to_check == 1


def test_two_candidates_are_unclear_and_to_check() -> None:
    result = reconcile([bank("10.00")], [known(1, "10.00"), known(2, "10.00")], [], ACCOUNT)
    assert result.new == [bank("10.00")] and result.to_check == 1 and result.skipped == []


def test_a_transfer_in_the_ledger_matches_the_movement_out_of_its_source() -> None:
    transfer = [known(4, "650.00", other="Broker Orsa")]  # Banca Aurora → Broker Orsa
    result = reconcile([bank("650.00")], transfer, [], ACCOUNT)
    assert result.skipped == [Skipped(20, "inLedger", 4)]


def test_a_movement_already_in_the_inbox_is_skipped() -> None:
    pending = [known(31, "61.27"), known(32, "61.27", DAY + dt.timedelta(days=1))]
    result = reconcile([bank("61.27"), bank("61.27", row=21)], [], pending, ACCOUNT)
    assert result.new == []
    assert result.skipped == [Skipped(20, "inInbox", 31), Skipped(21, "inInbox", 32)]


def test_the_ledger_comes_before_the_inbox() -> None:
    result = reconcile([bank("61.27")], [known(7, "61.27")], [known(31, "61.27")], ACCOUNT)
    assert result.skipped == [Skipped(20, "inLedger", 7)]


def test_a_new_movement_is_drafted_and_not_to_check() -> None:
    result = reconcile([bank("61.27")], [known(1, "5.00")], [], ACCOUNT)
    assert (result.new, result.to_check, result.skipped) == ([bank("61.27")], 0, [])


def test_the_bank_s_own_category_is_kept_as_a_hint() -> None:
    """Intesa's "Categoria" helps the suggestion (#137); it is never the ledger category."""
    [line] = read_statement(
        intesa(row(dt.datetime(2026, 11, 12), "Coop Bologna", -61.27)), INTESA, ACCOUNT
    ).lines
    assert line.hint == "Altre uscite"
    assert line.to_line().category == ""


def test_a_format_without_a_hint_column_gives_none() -> None:
    plain = ColumnMap(name="plain", label="Plain", header=("Data", "Nota", "Importo"),
                      date="Data", note="Nota", amount="Importo")  # fmt: skip
    rows = [("Data", "Nota", "Importo"), (dt.datetime(2026, 11, 3), "Coop", -5.0)]
    [line] = read_statement(rows, plain, ACCOUNT).lines
    assert line.hint is None


# Fineco (#138): money in and out in two columns, investment movements set aside.

FINECO_HEADER = ("Data_Operazione", "Data_Valuta", "Entrate", "Uscite", "Descrizione",
                 "Descrizione_Completa", "Stato")  # fmt: skip
BROKER = "Broker Orsa"


def fineco(*rows: tuple[object, ...]) -> list[tuple[object, ...]]:
    preamble: list[tuple[object, ...]] = [
        ("Conto Corrente: 0000001",),
        ("Intestazione Conto Corrente: ROSSI MARIO",),
        ("Periodo Dal: 01/10/2026 Al: 20/11/2026",),
        (None,),
        ("Saldo Finale: 2.346,80",),
        ("Nota: Il saldo finale del periodo temporale selezionato considera solo i movimenti",),
        ("Risultati Ricerca",),
    ]
    return [*preamble, FINECO_HEADER, *rows]


def frow(
    day: int, amount: float, kind: str, full: str = "", state: str = "Contabilizzato"
) -> tuple[object, ...]:
    on = dt.datetime(2026, 11, day)
    money_in, money_out = (amount, None) if amount > 0 else (None, amount)
    return (on, on, money_in, money_out, kind, full or f"{kind} completa", state)


def test_a_fineco_export_is_recognised_and_read_from_two_money_columns() -> None:
    rows = fineco(
        frow(3, 650.0, "Bonifico Istantaneo", "Causale: Versamento mensile"),
        frow(5, -12.5, "Pagamento Visa Debit", "Pagamento Visa Debit Libreria Rossi"),
    )
    assert recognise(rows) == FINECO
    assert FINECO in FORMATS
    result = read_statement(rows, FINECO, BROKER)
    assert [
        (line.day.day, line.amount, line.from_account, line.to_account, line.note)
        for line in result.lines
    ] == [
        (3, Decimal("650.00"), None, BROKER, "Bonifico Istantaneo"),
        (5, Decimal("12.50"), BROKER, None, "Pagamento Visa Debit"),
    ]
    assert result.lines[0].details == "Causale: Versamento mensile"
    assert result.lines[0].hint is None  # Fineco has no category of its own


def test_a_fineco_row_not_yet_booked_is_skipped() -> None:
    rows = fineco(frow(5, -12.5, "Pagamento Visa Debit", state="Non Contabilizzato"))
    assert read_statement(rows, FINECO, BROKER).skipped == [Skipped(9, "notBooked")]


@pytest.mark.parametrize(
    ("amount", "description", "kind"),
    [
        (-362.4, "Compravendita Titoli", "trade"),  # a purchase
        (1010.0, "Compravendita Titoli", "trade"),  # a sale
        (31.25, "Stacco Cedole Italia", "coupon"),
        (12.0, "Stacco Cedole Estero", "coupon"),
        (-3.91, "Ritenuta su Cedole", "couponTax"),
        (-4.0, "Imposta bollo dossier titoli", "stampDuty"),
        (2500.0, "Rimborso Titoli", "redemption"),
        (8.4, "Dividendi", "dividend"),
        (-2.1, "Ritenuta su Dividendi", "dividendTax"),
    ],
)
def test_investment_movements_are_read_apart_with_their_kind(
    amount: float, description: str, kind: str
) -> None:
    """Never ordinary lines (ADR 0023): #139 matches them to trades or drafts them by kind."""
    result = read_statement(
        fineco(frow(9, amount, description, "Ced.su 2.500,000 BTP")), FINECO, BROKER
    )
    assert result.lines == [] and result.skipped == []
    assert result.securities == [
        SecurityMovement(9, dt.date(2026, 11, 9), Decimal(str(amount)).quantize(Decimal("0.01")),
                         kind, "Ced.su 2.500,000 BTP")
    ]  # fmt: skip


def test_the_current_account_s_stamp_duty_is_an_ordinary_line() -> None:
    """The user's decision (04/12/2026): a bank cost like any other fee, drafted."""
    result = read_statement(fineco(frow(1, -8.55, "Imposta bollo conto corrente")), FINECO, BROKER)
    assert [line.note for line in result.lines] == ["Imposta bollo conto corrente"]


def test_the_final_balance_is_read_from_the_preamble_with_the_period_s_end() -> None:
    result = read_statement(fineco(), FINECO, BROKER)
    assert result.final_balance == FinalBalance(dt.date(2026, 11, 20), Decimal("2346.80"))


def test_a_negative_final_balance_and_a_format_without_one() -> None:
    rows = fineco()
    rows[4] = ("Saldo Finale: -12,30",)
    assert read_statement(rows, FINECO, BROKER).final_balance == FinalBalance(
        dt.date(2026, 11, 20), Decimal("-12.30")
    )
    assert read_statement(intesa(), INTESA, ACCOUNT).final_balance is None
