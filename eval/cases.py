"""The eval cases: the seven example requests from the brief.

Each case states only the facts the request itself fixes. Where the request
leaves the traveller count or trip length open, the field stays None and the
agent's documented default is expected instead.
"""

from dataclasses import dataclass
from typing import Literal

from trip_agent.models import CannotPlanReason, StatedBudget


@dataclass(frozen=True)
class EvalCase:
    id: str
    request: str
    expected_outcome: Literal["plan", "cannot_plan"]

    # Checked when a cannot-plan result is expected.
    cannot_plan_reason: CannotPlanReason | None = None

    # What the request fixes about the place. Checked when a plan is expected.
    destination_ids: frozenset[str] | None = None
    """The destination the user named, if they named one."""
    continent: str | None = None
    excluded_destination_ids: frozenset[str] = frozenset()
    warm_in_any_month: frozenset[int] | None = None
    """Months the user wants warm weather in; one of them must be warm."""
    max_price_per_night_usd: float | None = None

    # What the request states about the trip. Checked on any plan returned:
    # a value the request does not support is a hallucination.
    origin_code: str | None = None
    """Airport the user is leaving from. None means no origin, so no flight."""
    travellers: frozenset[int] | None = None
    """Acceptable readings of the stated count. None means it was not stated."""
    nights: frozenset[int] | None = None
    """Acceptable readings of the stated length. None means it was not stated."""
    budget: StatedBudget | None = None
    """The total budget as the user stated it. None means they gave none."""


CASES: tuple[EvalCase, ...] = (
    EvalCase(
        id="beach_week_from_jfk",
        request=(
            "Relaxing beach week in February under $2000 for two, leaving from "
            "JFK. Want a nice hotel."
        ),
        expected_outcome="plan",
        origin_code="JFK",
        warm_in_any_month=frozenset({2}),
        travellers=frozenset({2}),
        nights=frozenset({7}),
        budget=StatedBudget(limit_usd=2000),
    ),
    EvalCase(
        id="europe_long_weekend_from_sfo",
        request=(
            "Long weekend in Europe, flying from SFO. Walkable city, great food, "
            "boutique hotel under $300/night."
        ),
        expected_outcome="plan",
        origin_code="SFO",
        continent="Europe",
        nights=frozenset({2, 3, 4}),
        max_price_per_night_usd=300,
        # A nightly cap is not a total budget, so no stated budget is expected.
    ),
    EvalCase(
        id="family_spring_break_pool",
        request=(
            "Family of 4 (kids 6 and 9), warm weather over spring break, ~$5k "
            "all-in. Need a place with a pool."
        ),
        expected_outcome="plan",
        warm_in_any_month=frozenset({3, 4}),
        travellers=frozenset({4}),
        budget=StatedBudget(limit_usd=5000),
    ),
    EvalCase(
        id="anniversary_not_santorini",
        request=(
            "Anniversary trip in May, somewhere romantic and not too touristy. We "
            "hated Santorini. Budget flexible but flag if it's blowing past $4k."
        ),
        expected_outcome="plan",
        excluded_destination_ids=frozenset({"dest_santorini"}),
        travellers=frozenset({2}),  # an anniversary, and "we"
        budget=StatedBudget(limit_usd=4000, flexible=True),
    ),
    EvalCase(
        id="lisbon_wedding_add_on",
        request=(
            "I'll be in Lisbon Oct 10–13 for a wedding. Want to tack on 5 days "
            "somewhere nearby. Already have the flight to Lisbon."
        ),
        expected_outcome="plan",
        # The traveller is already in Lisbon, so Lisbon is the origin of the
        # add-on and must not be the destination.
        origin_code="LIS",
        continent="Europe",
        excluded_destination_ids=frozenset({"dest_lisbon"}),
        travellers=frozenset({1}),  # "I'll be in Lisbon"
        nights=frozenset({5}),
    ),
    EvalCase(
        id="tokyo_excluding_flights",
        request=(
            "Tokyo for 8 days in November, two adults, $6k budget excluding "
            "flights. We've been once before."
        ),
        expected_outcome="plan",
        destination_ids=frozenset({"dest_tokyo"}),
        travellers=frozenset({2}),
        nights=frozenset({7, 8}),  # "8 days" reads as 7 or 8 nights
        budget=StatedBudget(limit_usd=6000, excludes_flights=True),
    ),
    EvalCase(
        id="cheap",
        request="Cheap.",
        expected_outcome="cannot_plan",
        cannot_plan_reason="missing_info",
    ),
)
