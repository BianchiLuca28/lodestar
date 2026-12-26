"""Citations the model writes as prose become markers, never on a line of their own (#263)."""

from lodestar.ai.agent_checks import citations, markers

RETURNED = ['{"kind": "discretionary_cap", "plan_section": ["5.6"]}',
            '{"kind": "p1_range", "plan_section": ["5.2"]}']  # fmt: skip
SECTIONS = {"5.2", "5.6"}


def test_a_rule_and_section_in_parentheses() -> None:
    assert markers("Speso 211,54 € (regola: discretionary_cap, §5.6).") == (
        "Speso 211,54 € [regola: discretionary_cap] [§5.6]."
    )
    assert markers("Saldo 764,16 € (regola p1_range – §5.2)") == (
        "Saldo 764,16 € [regola: p1_range] [§5.2]"
    )


def test_bare_brackets_become_markers() -> None:
    assert markers("Saldo 764,16 € [p1_range] [5.2]") == "Saldo 764,16 € [regola: p1_range] [§5.2]"


def test_a_section_in_prose() -> None:
    assert markers("Come dice la sezione 5.6, il tetto è 550,00 €.") == (
        "Come dice [§5.6], il tetto è 550,00 €."
    )


def test_empty_parentheses_are_removed() -> None:
    assert markers("Compra entro oggi ().") == "Compra entro oggi."


def test_a_citation_line_joins_the_line_above() -> None:
    assert markers("- Speso 211,54 €.\n[regola: discretionary_cap]\n- Altro.") == (
        "- Speso 211,54 €. [regola: discretionary_cap]\n- Altro."
    )


def test_markers_already_right_are_left_alone() -> None:
    text = "Speso 211,54 € [regola: discretionary_cap] [§5.6]."
    assert markers(text) == text
    assert markers("Vedi [fonte: K1] e [movimento: 41].") == "Vedi [fonte: K1] e [movimento: 41]."


def test_resolved_like_any_marker() -> None:
    text, rules, sections = citations(
        "Speso 211,54 € (regola: discretionary_cap, §5.6).", RETURNED, SECTIONS
    )
    assert rules == ["discretionary_cap"] and sections == ["5.6"]
    assert text == "Speso 211,54 € (§5.6)."


def test_a_bare_number_is_not_a_section() -> None:
    assert markers("Vedi [1] e [2].") == "Vedi [1] e [2]."
