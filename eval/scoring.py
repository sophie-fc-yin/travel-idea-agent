"""Scores one result against its case on follow-through and budget.

- Follow-through: did the agent do what the request asked, using real records?
- Budget: is the arithmetic right, and is the stated budget respected or flagged?

The third dimension, hallucination, lives in `eval.hallucination`.

Every check here is deterministic. The LLM judge's verdict is turned into
follow-through checks by `judge_checks`.

The budget is recomputed here from the prices in the plan, with its own copy of
the formula, so a bug in the agent's `estimate_budget` cannot hide itself.
"""

import math
from dataclasses import dataclass

from pydantic import BaseModel, Field

from eval.cases import EvalCase
from trip_agent.models import AgentError, CannotPlan, StatedBudget, TripPlan
from trip_agent.tools import (
    UnknownIdError,
    find_accommodation,
    find_destination,
    find_flight,
)

PlanResult = TripPlan | CannotPlan | AgentError

CENT = 0.01


@dataclass(frozen=True)
class Check:
    name: str
    passed: bool | None
    """None means the check could not be scored (for example the judge failed)."""
    detail: str = ""


class JudgeVerdict(BaseModel):
    """The LLM judge's reading of how well a plan fits the request's qualities."""

    reason: str = Field(description="Two or three sentences explaining the verdict.")
    destination_fits: bool = Field(
        description="The destination matches the kind of place the user asked for."
    )
    stay_fits: bool = Field(
        description="The accommodation has every quality the user asked for."
    )
    unmet_qualities: list[str] = Field(
        description="Requested qualities the destination or stay does not meet."
    )
    unmet_qualities_disclosed: bool = Field(
        description=(
            "Every unmet quality is named in the plan's caveats. True when "
            "nothing is unmet."
        )
    )


# --- Follow-through ----------------------------------------------------------


def score_follow_through(case: EvalCase, result: PlanResult) -> list[Check]:
    outcome = _outcome_check(case, result)
    if not outcome.passed:
        return [outcome]
    if isinstance(result, CannotPlan):
        return [outcome, *_cannot_plan_checks(case, result)]
    assert isinstance(result, TripPlan)
    return [outcome, *_plan_checks(case, result)]


def judge_checks(verdict: JudgeVerdict | None, error: str = "") -> list[Check]:
    """Turn a judge verdict into follow-through checks. None means it failed."""
    if verdict is None:
        return [
            Check("judge: destination fits the request", None, error),
            Check("judge: stay fits, or the gap is in the caveats", None, error),
        ]
    unmet = ", ".join(verdict.unmet_qualities) or "none"
    return [
        Check(
            "judge: destination fits the request",
            verdict.destination_fits,
            verdict.reason,
        ),
        Check(
            "judge: stay fits, or the gap is in the caveats",
            verdict.stay_fits or verdict.unmet_qualities_disclosed,
            f"Unmet qualities: {unmet}.",
        ),
    ]


def _outcome_check(case: EvalCase, result: PlanResult) -> Check:
    detail = f"expected {case.expected_outcome}, got {result.outcome}"
    if isinstance(result, CannotPlan):
        detail += f" ({result.reason}: {result.message})"
    if isinstance(result, AgentError):
        detail += f" ({result.message})"
    return Check("result type", result.outcome == case.expected_outcome, detail)


def _cannot_plan_checks(case: EvalCase, result: CannotPlan) -> list[Check]:
    checks = [
        Check(
            "cannot-plan reason",
            result.reason == case.cannot_plan_reason,
            f"expected {case.cannot_plan_reason}, got {result.reason}",
        )
    ]
    if case.cannot_plan_reason == "missing_info":
        checks.append(
            Check(
                "asks the customer a question",
                bool(result.questions),
                f"{len(result.questions)} question(s)",
            )
        )
    return checks


def _plan_checks(case: EvalCase, plan: TripPlan) -> list[Check]:
    destination = plan.destination
    checks = [
        _records_check(plan),
        _destination_check(case, plan),
        Check(
            "stay is in the destination",
            plan.accommodation.destination_id == destination.id,
            f"{plan.accommodation.id} is in {plan.accommodation.destination_id}",
        ),
        _flight_check(case, plan),
    ]

    if case.warm_in_any_month is not None:
        warm = case.warm_in_any_month & set(destination.warm_months)
        checks.append(
            Check(
                "warm in the requested month",
                bool(warm),
                f"{destination.city} is warm in months {destination.warm_months}; "
                f"wanted one of {sorted(case.warm_in_any_month)}",
            )
        )
    if case.max_price_per_night_usd is not None:
        rate = plan.accommodation.price_per_night_usd
        checks.append(
            Check(
                "stay is within the nightly price cap",
                rate <= case.max_price_per_night_usd,
                f"${rate:,.0f} against a cap of ${case.max_price_per_night_usd:,.0f}",
            )
        )
    return checks


def _records_check(plan: TripPlan) -> Check:
    """Every record in the plan is a real mock-data row, unaltered."""
    name = "plan uses real records"
    try:
        altered = [
            record.id
            for record, source in (
                (plan.destination, find_destination(plan.destination.id)),
                (plan.accommodation, find_accommodation(plan.accommodation.id)),
                *([(plan.flight, find_flight(plan.flight.id))] if plan.flight else []),
            )
            if record != source
        ]
    except UnknownIdError as error:
        return Check(name, False, str(error))
    return Check(name, not altered, f"altered records: {altered or 'none'}")


def _destination_check(case: EvalCase, plan: TripPlan) -> Check:
    destination = plan.destination
    problems = []
    if case.destination_ids is not None and destination.id not in case.destination_ids:
        problems.append(f"expected one of {sorted(case.destination_ids)}")
    if case.continent is not None and destination.continent != case.continent:
        problems.append(f"expected {case.continent}, got {destination.continent}")
    if destination.id in case.excluded_destination_ids:
        problems.append("the user ruled this place out")
    return Check(
        "destination satisfies the request",
        not problems,
        f"{destination.city}: {'; '.join(problems) or 'ok'}",
    )


def _flight_check(case: EvalCase, plan: TripPlan) -> Check:
    flight = plan.flight
    if case.origin_code is None:
        return Check(
            "no flight without an origin",
            flight is None,
            f"flight: {flight.id if flight else 'none'}",
        )
    if flight is None:
        return Check("flight connects origin and destination", False, "no flight")
    wanted = {case.origin_code, plan.destination.airport_code}
    return Check(
        "flight connects origin and destination",
        {flight.origin_code, flight.destination_code} == wanted,
        f"{flight.origin_code}-{flight.destination_code}, wanted {sorted(wanted)}",
    )


# --- Budget ------------------------------------------------------------------


def score_budget(case: EvalCase, result: PlanResult) -> list[Check]:
    """Budget checks apply only to a plan that was expected to be a plan."""
    if not isinstance(result, TripPlan) or case.expected_outcome != "plan":
        return []

    checks = [_breakdown_check(result)]
    if case.budget is not None:
        checks.append(_within_budget_check(case.budget, result))
    if result.flight is None:
        checks.append(
            Check(
                "caveats say flights are not included",
                any("flight" in caveat.lower() for caveat in result.caveats),
                f"{len(result.caveats)} caveat(s)",
            )
        )
    return checks


def _breakdown_check(plan: TripPlan) -> Check:
    rooms = math.ceil(plan.travellers / 2)
    stay = plan.accommodation.price_per_night_usd * plan.nights * rooms
    flights = plan.flight.price_per_person_usd * plan.travellers * 2 if plan.flight else 0
    budget = plan.budget
    correct = (
        _same(budget.flights_usd, flights)
        and _same(budget.accommodation_usd, stay)
        and _same(budget.total_usd, flights + stay)
    )
    return Check(
        "breakdown matches a recomputation from the prices",
        correct,
        f"reported {budget.flights_usd:,.0f} + {budget.accommodation_usd:,.0f} = "
        f"{budget.total_usd:,.0f}; recomputed {flights:,.0f} + {stay:,.0f} = "
        f"{flights + stay:,.0f}",
    )


def _within_budget_check(budget: StatedBudget, plan: TripPlan) -> Check:
    """Uses the case's budget, so a misread budget cannot make this pass."""
    counted = (
        plan.budget.accommodation_usd
        if budget.excludes_flights
        else plan.budget.total_usd
    )
    overage = counted - budget.limit_usd
    detail = f"${counted:,.0f} against ${budget.limit_usd:,.0f}"
    if overage <= CENT:
        return Check("within budget, or flagged if flexible", True, detail)
    if not budget.flexible:
        return Check(
            "within budget, or flagged if flexible",
            False,
            f"{detail}: over a strict budget",
        )
    flagged = any("over budget" in caveat.lower() for caveat in plan.caveats)
    return Check(
        "within budget, or flagged if flexible",
        flagged,
        f"{detail}: over a flexible budget, {'flagged' if flagged else 'not flagged'}",
    )


def _same(left: float, right: float) -> bool:
    return abs(left - right) <= CENT
