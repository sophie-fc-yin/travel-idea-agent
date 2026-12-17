"""Runs the eval cases through the agent and writes the report.

    uv run python -m eval.run                # all cases, with the LLM judges
    uv run python -m eval.run --no-judge     # code checks only
    uv run python -m eval.run --case cheap   # one case (repeatable)
"""

import argparse
import os
import sys
from datetime import datetime
from pathlib import Path

from eval.cases import CASES, EvalCase
from eval.hallucination import claims_check, score_hallucination
from eval.judge import judge_cannot_plan_claims, judge_fit, judge_plan_claims
from eval.report import ScoredCase, render_report
from eval.scoring import Check, judge_checks, score_budget, score_follow_through
from pydantic_ai.models import Model

from trip_agent.config import ConfigurationError, load_settings
from trip_agent.models import AgentError, CannotPlan, TripPlan
from trip_agent.planner import plan_trip

DEFAULT_REPORT_PATH = Path(__file__).parent / "report.md"

# The judge uses the planner's model unless this is set.
JUDGE_MODEL_VARIABLE = "TRIP_AGENT_JUDGE_MODEL"


def run_case(
    case: EvalCase, *, model: Model | str, judge_model: Model | str | None
) -> ScoredCase:
    """Plan one case and score it. `judge_model=None` skips the judges."""
    result = plan_trip(case.request, model=model)
    follow_through = score_follow_through(case, result)
    hallucination = score_hallucination(case, result)

    if judge_model:
        if isinstance(result, TripPlan) and case.expected_outcome == "plan":
            follow_through += _judge_fit(case, result, judge_model)
        if not isinstance(result, AgentError):
            hallucination.append(_judge_claims(case, result, judge_model))

    return ScoredCase(
        case=case,
        result=result,
        follow_through=follow_through,
        budget=score_budget(case, result),
        hallucination=hallucination,
    )


# A judge failure is recorded as "not scored", never as a pass or a fail.


def _judge_fit(
    case: EvalCase, plan: TripPlan, judge_model: Model | str
) -> list[Check]:
    try:
        return judge_checks(judge_fit(case.request, plan, judge_model))
    except Exception as error:  # any judge failure is reported, not raised
        return judge_checks(None, error=f"{type(error).__name__}: {error}")


def _judge_claims(
    case: EvalCase, result: TripPlan | CannotPlan, judge_model: Model | str
) -> Check:
    judge = judge_plan_claims if isinstance(result, TripPlan) else judge_cannot_plan_claims
    try:
        return claims_check(result, judge(case.request, result, judge_model))
    except Exception as error:  # any judge failure is reported, not raised
        return claims_check(result, None, error=f"{type(error).__name__}: {error}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--no-judge", action="store_true", help="skip the LLM judges")
    parser.add_argument(
        "--case", action="append", help="run only this case id (repeatable)"
    )
    parser.add_argument("--output", type=Path, default=DEFAULT_REPORT_PATH)
    args = parser.parse_args()

    # A setup problem stops the run here, so it never shows up as failed cases.
    try:
        model = load_settings().model
    except ConfigurationError as error:
        sys.exit(f"Cannot run the eval: {error}")
    judge_model = (
        None if args.no_judge else os.environ.get(JUDGE_MODEL_VARIABLE) or model
    )
    cases = [case for case in CASES if not args.case or case.id in args.case]
    if not cases:
        parser.error(f"no case matches {args.case}; known: {[c.id for c in CASES]}")

    scored = []
    for case in cases:
        item = run_case(case, model=model, judge_model=judge_model)
        scored.append(item)
        status = "pass" if item.fully_passed else "FAIL"
        print(f"{status}  {case.id}  ({item.result.outcome})")

    report = render_report(
        scored,
        model=model,
        judge=judge_model or "off",
        run_at=datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %Z"),
    )
    args.output.write_text(report)
    print(f"\nReport written to {args.output}")


if __name__ == "__main__":
    main()
