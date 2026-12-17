from trip_agent.models import PlanDraft, StatedBudget
from trip_agent.plan_builder import (
    NO_FLIGHTS_CAVEAT,
    build_trip_plan,
    correct_budget_sign,
    find_draft_problems,
)


def make_draft(**overrides) -> PlanDraft:
    """JFK to San Juan for two, 7 nights at Casa Sol: $1,935 in total."""
    fields = {
        "destination_id": "dest_san_juan",
        "origin_code": "JFK",
        "flight_id": "fl_jfk_sju",
        "accommodation_id": "acc_san_juan_casa_sol",
        "nights": 7,
        "travellers": 2,
        "stated_budget": None,
        "reasoning": "Relaxed beach city.",
        "caveats": [],
    }
    return PlanDraft(**{**fields, **overrides})


def test_a_consistent_draft_has_no_problems():
    assert find_draft_problems(make_draft()) == []


def test_an_unknown_id_is_a_problem():
    problems = find_draft_problems(make_draft(destination_id="dest_atlantis"))

    assert len(problems) == 1 and "dest_atlantis" in problems[0]


def test_a_stay_in_another_destination_is_a_problem():
    problems = find_draft_problems(
        make_draft(accommodation_id="acc_cancun_casa_centro")
    )

    assert len(problems) == 1 and "not in destination" in problems[0]


def test_a_flight_that_does_not_reach_the_destination_is_a_problem():
    problems = find_draft_problems(make_draft(flight_id="fl_jfk_cun"))

    assert len(problems) == 1 and "does not connect" in problems[0]


def test_an_origin_without_a_flight_is_a_problem():
    problems = find_draft_problems(make_draft(flight_id=None))

    assert len(problems) == 1 and "no_route" in problems[0]


def test_a_strict_budget_that_is_exceeded_is_a_problem():
    over = make_draft(stated_budget=StatedBudget(limit_usd=1900))
    within = make_draft(stated_budget=StatedBudget(limit_usd=2000))

    assert "over the strict budget" in find_draft_problems(over)[0]
    assert find_draft_problems(within) == []


def test_a_flexible_budget_that_is_exceeded_is_flagged_not_rejected():
    draft = make_draft(stated_budget=StatedBudget(limit_usd=1900, flexible=True))

    assert find_draft_problems(draft) == []
    assert "$35 over" in build_trip_plan(draft).caveats[-1]


def test_a_budget_that_excludes_flights_is_compared_to_accommodation_only():
    # Accommodation is $1,295; flights are $640.
    draft = make_draft(
        stated_budget=StatedBudget(limit_usd=1300, excludes_flights=True)
    )

    assert find_draft_problems(draft) == []


def test_the_plan_takes_prices_and_totals_from_the_data():
    plan = build_trip_plan(make_draft(caveats=["Assumed 7 nights."]))

    assert plan.destination.city == "San Juan"
    assert plan.origin.code == "JFK"
    assert plan.budget.flights_usd == 640
    assert plan.budget.accommodation_usd == 1295
    assert plan.budget.total_usd == 1935
    assert plan.caveats == ["Assumed 7 nights."]


def test_a_plan_without_an_origin_has_no_flight_and_says_so():
    plan = build_trip_plan(make_draft(origin_code=None, flight_id=None))

    assert plan.flight is None and plan.origin is None
    assert plan.budget.flights_usd == 0
    assert NO_FLIGHTS_CAVEAT in plan.caveats


def test_a_negative_stated_budget_is_read_as_a_sign_typo_with_a_caveat():
    corrected = correct_budget_sign(
        make_draft(stated_budget=StatedBudget(limit_usd=-2000))
    )

    assert corrected.stated_budget.limit_usd == 2000
    assert "read as a typo for $2,000" in corrected.caveats[-1]
    assert find_draft_problems(corrected) == []


def test_a_positive_or_missing_budget_is_left_alone():
    with_budget = make_draft(stated_budget=StatedBudget(limit_usd=2000))

    assert correct_budget_sign(with_budget) is with_budget
    assert correct_budget_sign(make_draft()).caveats == []
