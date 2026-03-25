from sqlmodel import select

from pawforge_ai.domain import database, models
from pawforge_ai.services.agents import ApprovalGate


def test_approval_gate_transitions():
    gate = ApprovalGate()
    first = gate.approve(1)
    assert first.approved
    assert gate.state == "conditional"
    second = gate.reject(2)
    assert not second.approved
    assert gate.last_decision == second


def test_approval_request_tracks_context_and_reuse():
    gate = ApprovalGate()
    gate.approve(42, job_id=101, policy_id=7, context="initial", created_by="ops")
    with database.get_session() as session:
        request = session.exec(
            select(models.ApprovalRequest).where(models.ApprovalRequest.run_id == 42)
        ).first()
    assert request
    assert request.job_id == 101
    assert request.policy_id == 7
    assert request.decision_context == "initial"
    assert request.created_by == "ops"

    gate.reject(42, context="reviewed", created_by="ops2")
    with database.get_session() as session:
        updated = session.get(models.ApprovalRequest, request.id)
    assert updated
    assert updated.status == "rejected"
    assert updated.decision_context == "reviewed"
    assert updated.created_by == "ops2"
