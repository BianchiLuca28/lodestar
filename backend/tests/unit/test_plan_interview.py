"""The plan interview workflow (#196) with a fake chat model: question by question, an unclear
answer asked again, the suggestion accepted without the model, back, resume, and the end."""

import json
from pathlib import Path
from typing import Any

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from lodestar.ai.conversation import Conversations
from lodestar.ai.graphs.plan_interview import PlanInterview, Turn
from lodestar.config.proposal import PlanProposal
from plan_proposals import FIGURES


def reply(outcome: str, **slots: str) -> AIMessage:
    values = [{"slot": k, "text": v} for k, v in slots.items()]
    return AIMessage(json.dumps({"outcome": outcome, "values": values}))


def scripted(*messages: AIMessage) -> GenericFakeChatModel:
    return GenericFakeChatModel(messages=iter(messages))


class NoModel(GenericFakeChatModel):
    def invoke(self, *args: Any, **kwargs: Any) -> Any:
        raise AssertionError("the model was called")


@pytest.fixture
def db(tmp_path: Path) -> Path:
    return tmp_path / "lodestar.db"


@pytest.fixture
def interview(db: Path) -> PlanInterview:
    conversations = Conversations(db)
    return PlanInterview(conversations.checkpointer, conversations.lock)


submitted: list[PlanProposal] = []


def turn(model: GenericFakeChatModel | None = None) -> Turn:
    def submit(proposal: PlanProposal) -> int:
        submitted.append(proposal)
        return 7

    return Turn(FIGURES, submit, model)


def test_the_interview_starts_with_the_first_question(interview: PlanInterview) -> None:
    state = interview.reply("start", None, turn())
    assert state["status"] == "asking"
    assert state["current"] == {"id": "name", "suggestion": None, "retry": None}


def test_an_answer_is_read_from_the_users_words_and_the_next_question_follows(
    interview: PlanInterview,
) -> None:
    interview.reply("start", None, turn())
    state = interview.reply(
        "answer", "Mi chiamo Marta", turn(scripted(reply("answer", name="Marta")))
    )
    assert state["answers"]["name"] == {"name": "Marta"}
    current = state["current"]
    assert current is not None and current["id"] == "net_income"
    assert current["suggestion"]["values"] == {"amount": "2150.00"}  # the ledger's, rounded
    assert current["suggestion"]["why"] == "ledger"


def test_an_unclear_answer_asks_the_same_question_again(interview: PlanInterview) -> None:
    interview.reply("start", None, turn())
    state = interview.reply("answer", "boh", turn(scripted(reply("unclear"))))
    assert state["current"] == {"id": "name", "suggestion": None,
                                "retry": {"reason": "unclear", "params": {}}}  # fmt: skip
    assert state["transcript"][-1]["outcome"] == "retry"
    made_up = scripted(reply("answer", name="Giulia"))  # not what the user wrote
    state = interview.reply("answer", "Marta", turn(made_up))
    assert state["current"]["retry"]["reason"] == "not_written"  # type: ignore[index]


def test_a_reply_that_isnt_json_is_retried_once_then_asked_again(
    interview: PlanInterview,
) -> None:
    interview.reply("start", None, turn())
    fixed = scripted(AIMessage("Marta"), reply("answer", name="Marta"))
    assert interview.reply("answer", "Marta", turn(fixed))["answers"]["name"] == {"name": "Marta"}
    interview.reply("back", None, turn())
    broken = scripted(AIMessage("non so"), AIMessage("ancora no"))
    state = interview.reply("answer", "Marta", turn(broken))
    assert state["current"]["retry"]["reason"] == "model_unreadable"  # type: ignore[index]


def test_accepting_the_suggestion_needs_no_model(interview: PlanInterview) -> None:
    interview.reply("start", None, turn())
    interview.reply("answer", "Marta", turn(scripted(reply("answer", name="Marta"))))
    state = interview.reply("accept", None, turn(NoModel(messages=iter([]))))
    assert state["answers"]["net_income"] == {"amount": "2150.00"}


def test_back_reopens_the_last_answered_question(interview: PlanInterview) -> None:
    interview.reply("start", None, turn())
    interview.reply("answer", "Marta", turn(scripted(reply("answer", name="Marta"))))
    state = interview.reply("back", None, turn())
    assert "name" not in state["answers"] and state["current"]["id"] == "name"  # type: ignore[index]


def test_the_interview_resumes_after_a_restart(db: Path) -> None:
    first = Conversations(db)
    before = PlanInterview(first.checkpointer, first.lock)
    before.reply("start", None, turn())
    before.reply("answer", "Marta", turn(scripted(reply("answer", name="Marta"))))
    first.close()
    again = Conversations(db)
    state = PlanInterview(again.checkpointer, again.lock).state()
    assert state["answers"]["name"] == {"name": "Marta"}
    assert state["current"]["id"] == "net_income"  # type: ignore[index]


def test_restart_forgets_everything(interview: PlanInterview) -> None:
    interview.reply("start", None, turn())
    interview.reply("answer", "Marta", turn(scripted(reply("answer", name="Marta"))))
    interview.restart()
    assert interview.state() == {}


def test_the_last_answer_submits_the_plan_proposal(interview: PlanInterview) -> None:
    words = {"name": ("Mi chiamo Marta Esempio", reply("answer", name="Marta Esempio")),
             "house_date": ("A giugno 2031", reply("answer", date="giugno 2031")),
             "house_target": ("Servono 22.000 euro", reply("answer", amount="22.000"))}  # fmt: skip
    submitted.clear()
    state = interview.reply("start", None, turn())
    asked = []
    while state["status"] == "asking":
        current = state["current"]
        assert current is not None and current["retry"] is None, current
        asked.append(current["id"])
        if current["id"] in words:
            text, message = words[current["id"]]
            state = interview.reply("answer", text, turn(scripted(message)))
        elif current["suggestion"]:
            state = interview.reply("accept", None, turn())
        else:
            state = interview.reply("skip", None, turn())
    assert state["proposal_id"] == 7 and len(submitted) == 1
    p = submitted[0]
    assert p.profile.name == "Marta Esempio" and str(p.house.target) == "22000.00"
    assert p.house.monthly_contribution > 0 and [b.country for b in p.house.pair] == ["IT", "DE"]
    assert "deposit_account" not in asked  # only XEON was suggested and accepted
    assert asked.index("house_date") < asked.index("p3_contribution")
