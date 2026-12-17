"""Typed records for the mock travel data and the agent's output contract.

Two groups live here:

- Mock data records (`Destination`, `Airport`, `Flight`, `Accommodation`): the
  rows the tools read and return.
- Result types (`TripPlan`, `CannotPlan`, `AgentError`): what `plan_trip` returns.
  `PlanDraft` is the planner's intermediate output; code turns it into a `TripPlan`.

All prices are US dollars.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, Field

Continent = Literal[
    "Africa", "Asia", "Europe", "North America", "South America", "Oceania"
]


# --- Mock data records -------------------------------------------------------


class Destination(BaseModel):
    id: str
    city: str
    country: str
    continent: Continent
    region: str = Field(description="Sub-continental area, e.g. 'Southeast Asia'.")
    airport_code: str
    description: str = Field(description="What the place is like and who it suits.")
    warm_months: list[int] = Field(
        description="Months (1-12) with reliably warm weather."
    )


class Airport(BaseModel):
    """An airport a flight can start or end at, including origin-only ones."""

    code: str
    city: str


class Flight(BaseModel):
    """A direct route, bookable in either direction at the same price."""

    id: str
    origin_code: str
    destination_code: str
    price_per_person_usd: float = Field(description="One way, per person.")


class Accommodation(BaseModel):
    id: str
    destination_id: str
    name: str
    description: str = Field(description="Style, amenities and who it suits.")
    price_per_night_usd: float = Field(
        description="Per room per night. A room holds two people."
    )


# --- Budget ------------------------------------------------------------------


class BudgetBreakdown(BaseModel):
    """Computed by code from flight and accommodation IDs, never by the model."""

    flights_usd: float
    accommodation_usd: float
    total_usd: float


class StatedBudget(BaseModel):
    """The budget as the user stated it."""

    limit_usd: float
    flexible: bool = Field(
        default=False,
        description=(
            "True only if the user said the budget is flexible or asked to be "
            "flagged when it is exceeded. Otherwise the limit is strict."
        ),
    )
    excludes_flights: bool = Field(
        default=False,
        description="True if the user said the budget does not cover flights.",
    )


# --- Planner draft -----------------------------------------------------------


class PlanDraft(BaseModel):
    """The planner's choice, by ID. Code validates it and builds the `TripPlan`."""

    destination_id: str = Field(description="ID returned by list_destinations.")
    origin_code: str | None = Field(
        default=None,
        description="Airport code of the origin. Leave out if the user gave no origin.",
    )
    flight_id: str | None = Field(
        default=None,
        description="ID returned by search_flights. Leave out when there is no origin.",
    )
    accommodation_id: str = Field(description="ID returned by list_accommodations.")
    nights: int = Field(gt=0, description="Defaults to 5 when the user gave no length.")
    travellers: int = Field(
        gt=0,
        description=(
            "Worked out from the request: a stated number, 1 for 'I', 2 for a "
            "couple, 3 for an unnumbered family. 1 when nothing says."
        ),
    )
    stated_budget: StatedBudget | None = Field(
        default=None,
        description=(
            "Only a total amount the user gave for the trip. Leave out when they "
            "gave none. A per-night price cap is not a stated budget, and neither "
            "is the cost you computed."
        ),
    )
    reasoning: str = Field(
        description="Why this destination and stay fit the request."
    )
    caveats: list[str] = Field(
        description=(
            "One entry per assumption applied, requested quality that was "
            "dropped, and over-budget flag."
        )
    )


# --- Results -----------------------------------------------------------------


class TripPlan(BaseModel):
    outcome: Literal["plan"] = "plan"
    destination: Destination
    origin: Airport | None
    travellers: int
    nights: int
    flight: Flight | None
    accommodation: Accommodation
    budget: BudgetBreakdown
    stated_budget: StatedBudget | None
    reasoning: str
    caveats: list[str]


CannotPlanReason = Literal["missing_info", "no_route", "budget_infeasible"]


class CannotPlan(BaseModel):
    """No plan, because the customer has something to decide or supply."""

    outcome: Literal["cannot_plan"] = "cannot_plan"
    reason: CannotPlanReason = Field(
        description=(
            "missing_info: nothing to choose a destination by. "
            "no_route: the named destination is unknown or has no direct flight "
            "from the origin. "
            "budget_infeasible: a strict budget is below the cheapest option."
        )
    )
    message: str = Field(description="One sentence on what blocked the plan.")
    questions: list[str] = Field(
        default_factory=list,
        description="Questions for the customer. Filled for missing_info.",
    )


class AgentError(BaseModel):
    """No plan, because the system failed. Not something the customer can fix."""

    outcome: Literal["agent_error"] = "agent_error"
    message: str


PlanResult = Annotated[
    TripPlan | CannotPlan | AgentError, Field(discriminator="outcome")
]
