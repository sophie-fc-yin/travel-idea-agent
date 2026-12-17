from dataclasses import replace

from eval.cases import CASES
from eval.hallucination import UnsupportedClaims, claims_check, score_hallucination
from tests.test_eval_scoring import failed, make_plan
from trip_agent.models import AgentError, CannotPlan, StatedBudget

CASES_BY_ID = {case.id: case for case in CASES}
BEACH = CASES_BY_ID["beach_week_from_jfk"]
ANNIVERSARY = CASES_BY_ID["anniversary_not_santorini"]
LISBON = CASES_BY_ID["lisbon_wedding_add_on"]
CHEAP = CASES_BY_ID["cheap"]

AMOUNTS = "dollar amounts in the text match known figures"
DEFAULTS_CAVEATS = (
    "Assumed 1 traveller, as no count was given.",
    "Assumed 5 nights, as no trip length was given.",
)


def beach_plan(**overrides):
    arguments = {
        "origin_code": "JFK",
        "nights": 7,
        "stated_budget": StatedBudget(limit_usd=2000),
    } | overrides
    return make_plan("dest_san_juan", "acc_san_juan_casa_sol", **arguments)


def with_reasoning(plan, reasoning: str):
    return plan.model_copy(update={"reasoning": reasoning})


def test_fields_taken_from_the_request_pass():
    assert failed(score_hallucination(BEACH, beach_plan())) == []


def test_origin_the_request_never_gave_is_a_hallucination():
    plan = make_plan(
        "dest_madeira",
        "acc_madeira_quinta_jardim",
        origin_code="JFK",
        stated_budget=StatedBudget(limit_usd=4000, flexible=True),
        caveats=DEFAULTS_CAVEATS,
    )

    assert failed(score_hallucination(ANNIVERSARY, plan)) == [
        "origin comes from the request"
    ]


def test_default_passes_only_when_a_caveat_names_it():
    no_count_given = replace(ANNIVERSARY, travellers=None)
    budget = StatedBudget(limit_usd=4000, flexible=True)
    silent = make_plan(
        "dest_madeira", "acc_madeira_quinta_jardim", travellers=1, stated_budget=budget
    )
    disclosed = silent.model_copy(update={"caveats": list(DEFAULTS_CAVEATS)})

    assert failed(score_hallucination(no_count_given, silent)) == [
        "traveller count comes from the request or the stated default",
        "trip length comes from the request or the stated default",
    ]
    assert failed(score_hallucination(no_count_given, disclosed)) == []


def test_value_that_is_neither_stated_nor_the_default_fails():
    plan = beach_plan(travellers=3, nights=10)

    assert failed(score_hallucination(BEACH, plan)) == [
        "traveller count comes from the request or the stated default",
        "trip length comes from the request or the stated default",
    ]


def test_default_in_place_of_a_stated_value_fails_even_with_a_caveat():
    plan = beach_plan(nights=5, caveats=DEFAULTS_CAVEATS)

    assert failed(score_hallucination(BEACH, plan)) == [
        "trip length comes from the request or the stated default"
    ]


def test_misread_budget_is_a_hallucination():
    plan = beach_plan(stated_budget=StatedBudget(limit_usd=2000, flexible=True))

    assert failed(score_hallucination(BEACH, plan)) == [
        "stated budget comes from the request"
    ]


def test_amounts_that_match_plan_figures_pass():
    plan = with_reasoning(
        beach_plan(),
        "Flights are $160 each way, $640 in total. Casa Sol is $185 a night, "
        "$1,295 for the week. The total of $1,935 is $65 under your $2000 "
        "budget, about $1.9k.",
    )

    assert failed(score_hallucination(BEACH, plan)) == []


def test_amount_matching_no_figure_fails_and_is_named():
    plan = with_reasoning(beach_plan(), "The stay costs only $99 a night.")

    checks = score_hallucination(BEACH, plan)

    assert failed(checks) == [AMOUNTS]
    assert "$99" in next(check.detail for check in checks if check.name == AMOUNTS)


def test_cannot_plan_may_quote_only_amounts_from_the_request():
    quoting_request = CannotPlan(
        reason="budget_infeasible", message="Nothing fits under $2000."
    )
    inventing = CannotPlan(
        reason="missing_info", message="Your $500 budget needs a destination."
    )

    assert failed(score_hallucination(BEACH, quoting_request)) == []
    assert failed(score_hallucination(CHEAP, inventing)) == [AMOUNTS]


def test_agent_error_has_no_hallucination_checks():
    assert score_hallucination(CHEAP, AgentError(message="Model call failed.")) == []


def test_lisbon_expects_one_traveller():
    solo = make_plan(
        "dest_porto", "acc_porto_ribeira_boutique", origin_code="LIS", travellers=1
    )
    two_travellers = make_plan(
        "dest_porto", "acc_porto_ribeira_boutique", origin_code="LIS", travellers=2
    )

    assert failed(score_hallucination(LISBON, solo)) == []
    assert failed(score_hallucination(LISBON, two_travellers)) == [
        "traveller count comes from the request or the stated default"
    ]


def test_claims_check_passes_only_on_an_empty_list():
    plan = beach_plan()
    clean = claims_check(plan, UnsupportedClaims(claims=[]))
    invented = claims_check(plan, UnsupportedClaims(claims=["Claims a spa."]))
    unscored = claims_check(plan, None, error="rate limited")

    assert clean.passed is True
    assert invented.passed is False and "spa" in invented.detail
    assert unscored.passed is None
