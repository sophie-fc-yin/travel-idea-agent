import pytest
from pydantic import TypeAdapter, ValidationError

from trip_agent.models import AgentError, CannotPlan, PlanDraft, PlanResult

plan_result = TypeAdapter(PlanResult)


def test_outcome_field_selects_the_result_type():
    cannot_plan = plan_result.validate_python(
        {"outcome": "cannot_plan", "reason": "missing_info", "message": "No destination."}
    )
    agent_error = plan_result.validate_python(
        {"outcome": "agent_error", "message": "Model call failed."}
    )

    assert isinstance(cannot_plan, CannotPlan)
    assert cannot_plan.questions == []
    assert isinstance(agent_error, AgentError)


def test_cannot_plan_rejects_a_system_failure_reason():
    with pytest.raises(ValidationError):
        CannotPlan(reason="agent_error", message="Model call failed.")


def test_plan_draft_requires_positive_nights_and_travellers():
    with pytest.raises(ValidationError):
        PlanDraft(
            destination_id="dest_lisbon",
            origin_code=None,
            flight_id=None,
            accommodation_id="acc_1",
            nights=0,
            travellers=2,
            stated_budget=None,
            reasoning="",
            caveats=[],
        )
