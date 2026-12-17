"""Runs eval cases end to end with scripted models, so no API key is needed."""

import sys

import pytest
from pydantic_ai.models.function import FunctionModel
from pydantic_ai.models.test import TestModel

from eval import run
from eval.cases import CASES
from eval.report import render_report
from tests.test_eval_scoring import failed
from tests.test_planner import SAN_JUAN_DRAFT, scripted_model

CASES_BY_ID = {case.id: case for case in CASES}

SAN_JUAN_STEPS = (
    ("list_destinations", {"region": "Caribbean"}),
    ("search_flights", {"origin": "JFK", "destination": "San Juan"}),
    ("list_accommodations", {"destination_id": "dest_san_juan"}),
    ("PlanDraft", SAN_JUAN_DRAFT),
)


def judge_answering(**fields) -> TestModel:
    """A judge model that returns the given verdict fields."""
    return TestModel(custom_output_args=fields)


def test_scripted_plan_is_scored_on_all_three_dimensions_without_a_judge():
    scored = run.run_case(
        CASES_BY_ID["beach_week_from_jfk"],
        model=scripted_model(*SAN_JUAN_STEPS),
        judge_model=None,
    )

    assert scored.result.outcome == "plan"
    assert scored.follow_through and scored.budget and scored.hallucination
    assert failed(scored.all_checks) == []
    assert not any("judge" in check.name for check in scored.all_checks)


def test_cannot_plan_case_gets_the_claims_judge_but_not_the_fit_judge():
    scored = run.run_case(
        CASES_BY_ID["cheap"],
        model=scripted_model(
            ("CannotPlan", {"reason": "missing_info", "message": "Need more."})
        ),
        judge_model=judge_answering(claims=[]),
    )

    judged = [check.name for check in scored.all_checks if "judge" in check.name]

    assert judged == ["judge: message and questions state nothing unsupported"]
    assert scored.budget == []
    assert scored.fully_passed


def test_unsupported_claim_from_the_judge_fails_the_hallucination_dimension():
    scored = run.run_case(
        CASES_BY_ID["beach_week_from_jfk"],
        model=scripted_model(*SAN_JUAN_STEPS),
        judge_model=judge_answering(
            claims=["Says the hotel has a spa; the record mentions none."],
            reason="Fits.",
            destination_fits=True,
            stay_fits=True,
            unmet_qualities=[],
            unmet_qualities_disclosed=True,
        ),
    )

    assert failed(scored.hallucination) == [
        "judge: no unsupported claims about destination, flight or stay"
    ]
    assert failed(scored.follow_through) == []


def test_judge_that_raises_is_reported_as_not_scored():
    def broken(messages, info):
        raise RuntimeError("judge is down")

    scored = run.run_case(
        CASES_BY_ID["beach_week_from_jfk"],
        model=scripted_model(*SAN_JUAN_STEPS),
        judge_model=FunctionModel(broken),
    )

    unscored = [check for check in scored.all_checks if check.passed is None]
    report = render_report([scored], model="m", judge="j", run_at="now")

    assert len(unscored) == 3
    assert scored.fully_passed
    assert "| Hallucination |" in report


def test_missing_model_setting_exits_with_a_message_before_any_case(
    monkeypatch, tmp_path
):
    monkeypatch.delenv("TRIP_AGENT_MODEL", raising=False)
    monkeypatch.setattr("trip_agent.config.load_dotenv", lambda: None)
    monkeypatch.setattr(sys, "argv", ["eval.run", "--output", str(tmp_path / "r.md")])

    with pytest.raises(SystemExit) as exit_info:
        run.main()

    assert "TRIP_AGENT_MODEL is not set" in str(exit_info.value)
    assert not (tmp_path / "r.md").exists()
