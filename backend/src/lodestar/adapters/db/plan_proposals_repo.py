"""Plan proposals in SQLite (#195): at most one pending; applying or discarding decides it."""

import datetime as dt
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import Engine
from sqlmodel import Session, col, select

from lodestar.adapters.db.tables import PlanProposalRow
from lodestar.config.proposal import PlanProposal

Decision = Literal["applied", "discarded"]


@dataclass(frozen=True)
class StoredProposal:
    id: int
    proposal: PlanProposal
    created_at: dt.datetime  # UTC


def _utc(value: dt.datetime) -> dt.datetime:
    return value.replace(tzinfo=dt.UTC) if value.tzinfo is None else value.astimezone(dt.UTC)


class PlanProposalRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def pending(self) -> StoredProposal | None:
        with Session(self._engine) as session:
            row = session.exec(
                select(PlanProposalRow)
                .where(PlanProposalRow.status == "pending")
                .order_by(col(PlanProposalRow.id).desc())
            ).first()
            if row is None or row.id is None:
                return None
            return StoredProposal(
                row.id,
                PlanProposal.model_validate_json(row.proposal),
                _utc(row.created_at),
            )

    def submit(self, proposal: PlanProposal, now: dt.datetime) -> StoredProposal:
        """Store `proposal` as the pending one; an earlier pending proposal is discarded."""
        when = now.astimezone(dt.UTC)
        with Session(self._engine) as session:
            for old in session.exec(
                select(PlanProposalRow).where(PlanProposalRow.status == "pending")
            ):
                old.status, old.decided_at = "discarded", when
                session.add(old)
            row = PlanProposalRow(proposal=proposal.model_dump_json(), created_at=when)
            session.add(row)
            session.commit()
            session.refresh(row)
            assert row.id is not None
            return StoredProposal(row.id, proposal, when)

    def decide(self, proposal_id: int, decision: Decision, now: dt.datetime) -> None:
        with Session(self._engine) as session:
            row = session.get(PlanProposalRow, proposal_id)
            if row is not None and row.status == "pending":
                row.status = decision
                row.decided_at = now.astimezone(dt.UTC)
                session.add(row)
                session.commit()
