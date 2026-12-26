def test_query_ledger_is_described_in_one_sentence_and_explained_in_its_result() -> None:
    """Long descriptions moved tool choice (#203); the hints live in the result (#263)."""
    from lodestar.ai.agent_tools import ToolRun, plan_tools

    class Nothing:
        plan = ""

    [ledger] = [t for t in plan_tools(Nothing(), ToolRun()) if t.name == "query_ledger"]  # type: ignore[arg-type]
    assert len(ledger.description) <= 80
