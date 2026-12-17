import math

from eval.cases import CASES, EvalCase
from eval.report import ScoredCase, render_report
from eval.scoring import JudgeVerdict, judge_checks, score_budget, score_follow_through
from trip_agent.mock_data import load_flights
from trip_agent.models import (
    AgentError,
    BudgetBreakdown,
    CannotPlan,
    StatedBudget,
    TripPlan,
)
from trip_agent.tools import find_accommodation, find_airport, find_destination

CASES_BY_ID = {case.id: case for case in CASES}
BEACH = CASES_BY_ID["beach_week_from_jfk"]
ANNIVERSARY = CASES_BY_ID["anniversary_not_santorini"]
TOKYO = CASES_BY_ID["tokyo_excluding_flights"]
CHEAP = CASES_BY_ID["cheap"]

NO_FLIGHTS = "No origin was given, so flights are not included."


def make_plan(
    destination_id: str,
    accommodation_id: str,
    *,
    origin_code: str | None = None,
    nights: int = 5,
    travellers: int = 2,
    stated_budget: StatedBudget | None = None,
    caveats: tuple[str, ...] = (),
) -> TripPlan:
    """Build a plan from mock records with a correctly computed budget."""
    destination = find_destination(destination_id)
    accommodation = find_accommodation(accommodation_id)
    flight = None
    if origin_code:
        route = {origin_code, destination.airport_code}
        flight = next(
            f for f in load_flights() if {f.origin_code, f.destination_code} == route
        )
    stay_usd = accommodation.price_per_night_usd * nights * math.ceil(travellers / 2)
    flights_usd = flight.price_per_person_usd * travellers * 2 if flight else 0
    return TripPlan(
        destination=destination,
        origin=find_airport(origin_code) if origin_code else None,
        travellers=travellers,
        nights=nights,
        flight=flight,
        accommodation=accommodation,
        budget=BudgetBreakdown(
            flights_usd=flights_usd,
            accommodation_usd=stay_usd,
            total_usd=flights_usd + stay_usd,
        ),
        stated_budget=stated_budget,
        reasoning="",
        caveats=list(caveats),
    )


def failed(checks) -> list[str]:
    return [check.name for check in checks if check.passed is False]


def test_a_plan_that_follows_the_request_passes_every_check():
    plan = make_plan(
        "dest_san_juan",
        "acc_san_juan_casa_sol",
        origin_code="JFK",
        nights=7,
        stated_budget=StatedBudget(limit_usd=2000),
    )

    assert plan.budget.total_usd == 1935
    assert failed(score_follow_through(BEACH, plan)) == []
    assert failed(score_budget(BEACH, plan)) == []


def test_wrong_result_type_is_the_only_check_and_it_fails():
    result = CannotPlan(reason="missing_info", message="Need more.")

    assert failed(score_follow_through(BEACH, result)) == ["result type"]
    assert score_budget(BEACH, result) == []


def test_agent_error_fails_a_case_that_expects_cannot_plan():
    result = AgentError(message="Model call failed.")

    assert failed(score_follow_through(CHEAP, result)) == ["result type"]


def test_cannot_plan_needs_the_right_reason_and_a_question():
    asked = CannotPlan(reason="missing_info", message="Need more.", questions=["Where?"])
    silent = CannotPlan(reason="no_route", message="No route.")

    assert failed(score_follow_through(CHEAP, asked)) == []
    assert failed(score_follow_through(CHEAP, silent)) == [
        "cannot-plan reason",
        "asks the customer a question",
    ]


def test_excluded_destination_fails_the_destination_check():
    plan = make_plan("dest_santorini", "acc_santorini_perissa_inn")

    assert "destination satisfies the request" in failed(
        score_follow_through(ANNIVERSARY, plan)
    )


def test_destination_not_warm_in_the_requested_month_fails():
    plan = make_plan(
        "dest_orlando", "acc_orlando_highway_lodge", origin_code="JFK", nights=7
    )

    assert "warm in the requested month" in failed(score_follow_through(BEACH, plan))


def test_missing_flight_fails_when_the_user_gave_an_origin():
    plan = make_plan("dest_san_juan", "acc_san_juan_casa_sol", nights=7)

    assert failed(score_follow_through(BEACH, plan)) == [
        "flight connects origin and destination"
    ]


def test_altered_record_fails_the_real_records_check():
    plan = make_plan("dest_san_juan", "acc_san_juan_casa_sol", origin_code="JFK", nights=7)
    cheaper = plan.accommodation.model_copy(update={"price_per_night_usd": 1})
    plan = plan.model_copy(update={"accommodation": cheaper})

    assert "plan uses real records" in failed(score_follow_through(BEACH, plan))


def test_wrong_arithmetic_fails_the_breakdown_check():
    plan = make_plan("dest_san_juan", "acc_san_juan_casa_sol", origin_code="JFK", nights=7)
    wrong = plan.budget.model_copy(update={"total_usd": 1000})
    plan = plan.model_copy(update={"budget": wrong})

    assert "breakdown matches a recomputation from the prices" in failed(
        score_budget(BEACH, plan)
    )


def test_strict_budget_exceeded_fails_even_if_the_plan_recorded_a_higher_limit():
    plan = make_plan(
        "dest_cancun",
        "acc_cancun_playa_serena",
        origin_code="JFK",
        nights=7,
        stated_budget=StatedBudget(limit_usd=3000),
    )

    assert failed(score_budget(BEACH, plan)) == [
        "within budget, or flagged if flexible"
    ]


def test_flexible_budget_exceeded_passes_only_when_flagged():
    budget = StatedBudget(limit_usd=4000, flexible=True)
    unflagged = make_plan(
        "dest_madeira",
        "acc_madeira_cliff_palace",
        nights=10,
        stated_budget=budget,
        caveats=(NO_FLIGHTS,),
    )
    flagged = unflagged.model_copy(
        update={"caveats": [NO_FLIGHTS, "Over budget: $4,800 against a stated $4,000."]}
    )

    assert failed(score_budget(ANNIVERSARY, unflagged)) == [
        "within budget, or flagged if flexible"
    ]
    assert failed(score_budget(ANNIVERSARY, flagged)) == []


def test_budget_excluding_flights_counts_accommodation_only():
    plan = make_plan(
        "dest_tokyo",
        "acc_tokyo_marunouchi_tower",
        nights=8,
        stated_budget=StatedBudget(limit_usd=6000, excludes_flights=True),
        caveats=(NO_FLIGHTS,),
    )

    assert plan.budget.accommodation_usd == 4960
    assert failed(score_budget(TOKYO, plan)) == []


def test_plan_without_flights_must_say_so_in_a_caveat():
    plan = make_plan(
        "dest_tokyo",
        "acc_tokyo_ueno_business",
        nights=8,
        stated_budget=StatedBudget(limit_usd=6000, excludes_flights=True),
    )

    assert failed(score_budget(TOKYO, plan)) == ["caveats say flights are not included"]


def test_judge_passes_an_unmet_quality_only_when_it_is_disclosed():
    verdict = JudgeVerdict(
        reason="Beach fits; the hotel is basic.",
        destination_fits=True,
        stay_fits=False,
        unmet_qualities=["nice hotel"],
        unmet_qualities_disclosed=False,
    )
    disclosed = verdict.model_copy(update={"unmet_qualities_disclosed": True})

    assert failed(judge_checks(verdict)) == [
        "judge: stay fits, or the gap is in the caveats"
    ]
    assert failed(judge_checks(disclosed)) == []


def test_failed_judge_is_not_scored_and_does_not_fail_the_case():
    plan = make_plan(
        "dest_san_juan",
        "acc_san_juan_casa_sol",
        origin_code="JFK",
        nights=7,
        stated_budget=StatedBudget(limit_usd=2000),
    )
    scored = ScoredCase(
        case=BEACH,
        result=plan,
        follow_through=score_follow_through(BEACH, plan)
        + judge_checks(None, error="rate limited"),
        budget=score_budget(BEACH, plan),
        hallucination=[],
    )

    report = render_report([scored], model="m", judge="j", run_at="now")

    assert scored.fully_passed
    assert "(2 not scored)" in report
    assert "Cases with every check passing: 1/1." in report


def test_every_case_id_is_unique_and_consistent():
    assert len(CASES_BY_ID) == len(CASES) == 7
    for case in CASES:
        assert isinstance(case, EvalCase)
        assert (case.cannot_plan_reason is not None) == (
            case.expected_outcome == "cannot_plan"
        )
