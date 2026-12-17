"""Turns the planner's `PlanDraft` into a `TripPlan`, in code.

The planner only chooses IDs. Everything checkable is checked here, and every
name, price and total in the final plan comes from the mock data, so the model
cannot misreport them.
"""

from trip_agent.models import BudgetBreakdown, PlanDraft, StatedBudget, TripPlan
from trip_agent.tools import (
    UnknownIdError,
    estimate_budget,
    find_accommodation,
    find_airport,
    find_destination,
    find_flight,
)

NO_FLIGHTS_CAVEAT = (
    "No origin was given, so flights are not included in this plan or its budget."
)


def correct_budget_sign(draft: PlanDraft) -> PlanDraft:
    """Read a negative stated budget as a sign typo, and say so in the caveats."""
    stated = draft.stated_budget
    if stated is None or stated.limit_usd >= 0:
        return draft

    limit_usd = abs(stated.limit_usd)
    return draft.model_copy(
        update={
            "stated_budget": stated.model_copy(update={"limit_usd": limit_usd}),
            "caveats": [
                *draft.caveats,
                f"The stated budget was negative, so it was read as a typo for "
                f"${limit_usd:,.0f}.",
            ],
        }
    )


def find_draft_problems(draft: PlanDraft) -> list[str]:
    """Return what is wrong with a draft, worded for the planner to act on.

    An empty list means the draft can be built into a plan.
    """
    try:
        destination = find_destination(draft.destination_id)
        accommodation = find_accommodation(draft.accommodation_id)
        flight = find_flight(draft.flight_id) if draft.flight_id else None
        if draft.origin_code:
            find_airport(draft.origin_code)
    except UnknownIdError as error:
        return [str(error)]

    problems = []

    if accommodation.destination_id != destination.id:
        problems.append(
            f"Accommodation '{accommodation.id}' is not in destination "
            f"'{destination.id}'. Pick one from list_accommodations for it."
        )

    if draft.origin_code and flight is None:
        problems.append(
            "An origin was given but no flight_id. Pick a flight from "
            "search_flights, or return CannotPlan with reason no_route if there "
            "is none."
        )
    if flight is not None and not draft.origin_code:
        problems.append("A flight_id was given without an origin_code.")
    if flight is not None and draft.origin_code:
        wanted_route = {draft.origin_code, destination.airport_code}
        if {flight.origin_code, flight.destination_code} != wanted_route:
            problems.append(
                f"Flight '{flight.id}' does not connect {draft.origin_code} and "
                f"{destination.airport_code}."
            )

    if problems:
        return problems

    budget = _estimate(draft)
    stated = draft.stated_budget
    if stated is not None and not stated.flexible:
        overage = _amount_over(budget, stated)
        if overage > 0:
            problems.append(
                f"The trip costs ${_counted_total(budget, stated):,.0f}, which is "
                f"${overage:,.0f} over the strict budget of "
                f"${stated.limit_usd:,.0f}. Choose cheaper options, or return "
                "CannotPlan with reason budget_infeasible if nothing fits."
            )
    return problems


def build_trip_plan(draft: PlanDraft) -> TripPlan:
    """Build the final plan from a draft that has no problems."""
    budget = _estimate(draft)
    caveats = list(draft.caveats)

    if draft.flight_id is None:
        caveats.append(NO_FLIGHTS_CAVEAT)

    stated = draft.stated_budget
    if stated is not None:
        overage = _amount_over(budget, stated)
        if overage > 0:
            caveats.append(
                f"Over budget: ${_counted_total(budget, stated):,.0f} against a "
                f"stated ${stated.limit_usd:,.0f}, which is ${overage:,.0f} over."
            )

    return TripPlan(
        destination=find_destination(draft.destination_id),
        origin=find_airport(draft.origin_code) if draft.origin_code else None,
        travellers=draft.travellers,
        nights=draft.nights,
        flight=find_flight(draft.flight_id) if draft.flight_id else None,
        accommodation=find_accommodation(draft.accommodation_id),
        budget=budget,
        stated_budget=stated,
        reasoning=draft.reasoning,
        caveats=caveats,
    )


def _estimate(draft: PlanDraft) -> BudgetBreakdown:
    return estimate_budget(
        draft.accommodation_id,
        nights=draft.nights,
        travellers=draft.travellers,
        flight_id=draft.flight_id,
    )


def _counted_total(budget: BudgetBreakdown, stated: StatedBudget) -> float:
    """The part of the cost the user's budget is meant to cover."""
    return budget.accommodation_usd if stated.excludes_flights else budget.total_usd


def _amount_over(budget: BudgetBreakdown, stated: StatedBudget) -> float:
    return max(0.0, _counted_total(budget, stated) - stated.limit_usd)
