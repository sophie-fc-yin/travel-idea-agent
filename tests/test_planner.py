"""Tests for `plan_trip` with a scripted model, so no API key or network is needed.

These cover the wiring around the model (tools, validation, retries, errors).
Whether a real model plans well is the eval's job, not these tests'.
"""

import asyncio

import pytest
from pydantic_ai.exceptions import ModelAuthenticationError, ModelRateLimitError
from pydantic_ai.messages import ModelMessage, ModelResponse, ToolCallPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from trip_agent import plan_trip, planner
from trip_agent.config import ConfigurationError, MissingCredentialsError
from trip_agent.models import AgentError, CannotPlan, TripPlan

SAN_JUAN_DRAFT = {
    "destination_id": "dest_san_juan",
    "origin_code": "JFK",
    "flight_id": "fl_jfk_sju",
    "accommodation_id": "acc_san_juan_casa_sol",
    "nights": 7,
    "travellers": 2,
    "stated_budget": {"limit_usd": 2000},
    "reasoning": "Relaxed beach city with a nice boutique hotel.",
    "caveats": [],
}


def scripted_model(*steps) -> FunctionModel:
    """A model that plays back one step per request.

    A step is `(tool_name, args)`, or an exception to raise. The names
    "PlanDraft" and "CannotPlan" stand for the matching output tool.
    """
    remaining = list(steps)

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        step = remaining.pop(0)
        if isinstance(step, Exception):
            raise step
        tool_name, args = step
        if tool_name in ("PlanDraft", "CannotPlan"):
            tool_name = f"final_result_{tool_name}"
        return ModelResponse(parts=[ToolCallPart(tool_name, args)])

    return FunctionModel(respond)


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr(planner.time, "sleep", lambda seconds: None)


def test_a_draft_becomes_a_plan_with_a_code_computed_budget():
    model = scripted_model(
        ("list_destinations", {"region": "Caribbean"}),
        ("search_flights", {"origin": "JFK", "destination": "San Juan"}),
        ("list_accommodations", {"destination_id": "dest_san_juan"}),
        ("PlanDraft", SAN_JUAN_DRAFT),
    )

    result = plan_trip("Beach week from JFK under $2000 for two.", model=model)

    assert isinstance(result, TripPlan)
    assert result.accommodation.name == "Casa Sol Boutique Hotel"
    assert result.budget.total_usd == 1935


def test_an_invalid_draft_is_sent_back_and_the_corrected_one_is_used():
    wrong_flight = {**SAN_JUAN_DRAFT, "flight_id": "fl_jfk_cun"}
    model = scripted_model(("PlanDraft", wrong_flight), ("PlanDraft", SAN_JUAN_DRAFT))

    result = plan_trip("Beach week from JFK.", model=model)

    assert isinstance(result, TripPlan)
    assert result.flight.id == "fl_jfk_sju"


def test_a_draft_that_never_validates_is_an_agent_error():
    wrong_flight = {**SAN_JUAN_DRAFT, "flight_id": "fl_jfk_cun"}
    model = scripted_model(*[("PlanDraft", wrong_flight)] * 5)

    result = plan_trip("Beach week from JFK.", model=model)

    assert isinstance(result, AgentError)


def test_a_tool_call_with_an_unknown_id_is_sent_back_to_the_model():
    model = scripted_model(
        ("list_accommodations", {"destination_id": "dest_atlantis"}),
        ("PlanDraft", SAN_JUAN_DRAFT),
    )

    assert isinstance(plan_trip("Beach week from JFK.", model=model), TripPlan)


def test_cannot_plan_is_returned_as_is():
    model = scripted_model(
        ("CannotPlan", {"reason": "no_route", "message": "No direct flight."})
    )

    result = plan_trip("JFK to Seville.", model=model)

    assert isinstance(result, CannotPlan)
    assert result.reason == "no_route"
    assert result.questions == []


def test_missing_info_always_carries_questions():
    model = scripted_model(
        ("CannotPlan", {"reason": "missing_info", "message": "Too little to go on."})
    )

    result = plan_trip("Cheap.", model=model)

    assert result.questions == planner.DEFAULT_QUESTIONS


def test_an_empty_request_asks_the_default_questions_without_calling_the_model():
    result = plan_trip("   ", model=scripted_model())

    assert isinstance(result, CannotPlan)
    assert result.questions == planner.DEFAULT_QUESTIONS


def test_a_rate_limit_is_retried():
    rate_limited = ModelRateLimitError("test-model", "Too many requests.")
    model = scripted_model(rate_limited, rate_limited, ("PlanDraft", SAN_JUAN_DRAFT))

    assert isinstance(plan_trip("Beach week from JFK.", model=model), TripPlan)


def test_a_rate_limit_that_persists_is_an_agent_error():
    rate_limited = ModelRateLimitError("test-model", "Too many requests.")
    model = scripted_model(*[rate_limited] * 3)

    result = plan_trip("Beach week from JFK.", model=model)

    assert isinstance(result, AgentError)
    assert "ModelRateLimitError" in result.message


def test_an_invalid_key_is_an_agent_error_and_is_not_retried():
    model = scripted_model(ModelAuthenticationError("test-model", "API key not valid."))

    result = plan_trip("Beach week from JFK.", model=model)

    assert isinstance(result, AgentError)
    assert "ModelAuthenticationError" in result.message


def test_a_missing_key_raises_before_any_model_call(monkeypatch):
    monkeypatch.setattr("trip_agent.config.load_dotenv", lambda: None)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("TRIP_AGENT_MODEL", "google:gemini-3.8-flash")

    with pytest.raises(MissingCredentialsError, match="GOOGLE_API_KEY"):
        plan_trip("Beach week from JFK.")


def test_a_missing_model_setting_raises_before_any_model_call(monkeypatch):
    monkeypatch.setattr("trip_agent.config.load_dotenv", lambda: None)
    monkeypatch.delenv("TRIP_AGENT_MODEL", raising=False)

    with pytest.raises(ConfigurationError, match="TRIP_AGENT_MODEL"):
        plan_trip("Beach week from JFK.")


def test_a_model_request_that_stalls_is_an_agent_error_and_is_not_retried(monkeypatch):
    monkeypatch.setattr(
        planner, "MODEL_SETTINGS", planner.ModelSettings(request_timeout=0.05)
    )
    requests_made = 0

    async def never_answers(messages: list[ModelMessage], info: AgentInfo):
        nonlocal requests_made
        requests_made += 1
        await asyncio.sleep(30)

    result = plan_trip("Beach week from JFK.", model=FunctionModel(never_answers))

    assert isinstance(result, AgentError)
    assert "ModelRequestTimeout" in result.message
    assert requests_made == 1
