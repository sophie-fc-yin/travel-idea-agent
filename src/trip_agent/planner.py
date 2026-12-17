"""The planner agent and `plan_trip`, the single entry point.

One agent holds the four tools and decides its own tool calls. It returns a
`PlanDraft` (IDs only) or a `CannotPlan`; `plan_builder` validates the draft
and builds the final `TripPlan`.
"""

import time
from collections.abc import Callable
from functools import wraps

from pydantic_ai import Agent, ModelRetry
from pydantic_ai.exceptions import (
    AgentRunError,
    ModelConnectionError,
    ModelHTTPError,
    ModelRateLimitError,
    ModelRequestTimeout,
    ModelServerError,
    ModelUnavailableError,
)
from pydantic_ai.models import Model
from pydantic_ai.settings import ModelSettings
from pydantic_ai.usage import UsageLimits

from trip_agent import tools
from trip_agent.config import load_settings
from trip_agent.models import AgentError, CannotPlan, PlanDraft, TripPlan
from trip_agent.plan_builder import (
    build_trip_plan,
    correct_budget_sign,
    find_draft_problems,
)

PLANNER_INSTRUCTIONS = """\
You plan one trip from one travel request. You can only use places, flights and
stays returned by your tools. All prices are US dollars.

How to work
1. Read what the user gave: origin, destination or region, month, trip length,
   number of travellers, budget, and the qualities they want.
2. Call list_destinations and choose one destination. If the user named a
   place, match it to a listed destination, allowing for typos and other
   spellings. Otherwise choose by region and description.
3. If the user gave an origin, call search_flights from it to the destination.
   If they gave none, skip flights and plan the stay only.
4. Call list_accommodations and choose the stay closest to what they asked for.
5. Call estimate_budget to cost the trip. Never add up prices yourself.
6. Return a PlanDraft, or a CannotPlan.

What must never bend
- Origin: use it only if the user gave one. Never assume an origin. If the user
  is already somewhere and wants to travel on from there, that place is the
  origin. A missing origin is never a reason to return CannotPlan or to ask a
  question: plan the destination and stay without flights, even when the budget
  is "all-in".
- Destination: if the user named a place, plan that place or return CannotPlan.
  Never offer a different place instead. Avoid any place the user ruled out.
- Budget: strict unless the user said it is flexible or asked to be flagged
  when it is exceeded. Fill stated_budget only with a total the user gave. A
  per-night cap ("under $300/night") is a filter for list_accommodations, not
  a stated budget, and the cost you computed is never one.

What can bend
- Qualities (hotel style, amenities, atmosphere). If a strict budget only
  allows a lesser option, choose it and add a caveat naming each quality that
  was dropped.
- Weather: when the user wants warmth or a beach in a given month, prefer
  destinations whose warm_months include it. Spring break is March or April.

How many travellers
Work the count out from how the user describes themselves:
- A number ("for two", "family of 4", "two adults"): use it.
- "I", "me", "my trip", or nothing that suggests company: 1.
- "we", "my husband and I", "my partner and I", a couple, an anniversary or a
  honeymoon: 2.
- "my family", "the kids" or a group, with no number: 3.
Add a caveat whenever the count is not a number the user gave, saying what
you assumed and from which words.

Defaults, each stated as a caveat when used
- 1 traveller when nothing in the request says who is travelling.
- 5 nights when no length is given.
Also add a caveat for any other assumption you make. Do not put totals or
over-budget amounts in caveats; those are added for you.

When to return CannotPlan
- missing_info: the request gives nothing to choose a destination by - no
  place, no region and no qualities. A budget word alone ("Cheap.") is not
  enough. Ask for what is missing in `questions`. Never use it only because
  the origin, dates, budget or traveller count is missing.
- no_route: the named destination is not in list_destinations, or the user
  gave an origin and search_flights finds no direct flight.
- budget_infeasible: the budget is strict and even the cheapest flight and
  stay exceed it.
"""

DEFAULT_QUESTIONS = [
    "Where would you like to go, or what kind of place are you looking for?",
    "Where will you be travelling from?",
    "What is your total budget in US dollars?",
]

MAX_MODEL_REQUESTS = 15
MAX_TRANSIENT_RETRIES = 2
RETRY_WAIT_SECONDS = 2.0

# One model request may take this long before it is cancelled. Without it, a
# request the provider accepts but never answers blocks `plan_trip` forever.
MODEL_REQUEST_TIMEOUT_SECONDS = 60.0
# Temperature is left at the provider default: Google advises against lowering
# it on Gemini 3 models, where it can cause looping and weaker reasoning.
# Thinking is set explicitly because Flash-Lite defaults to minimal, which is
# little room for a prompt with this many rules.
THINKING_EFFORT = "low"
MODEL_SETTINGS = ModelSettings(
    request_timeout=MODEL_REQUEST_TIMEOUT_SECONDS, thinking=THINKING_EFFORT
)

# Failures that are quick to hit again, so retrying is cheap. A timed-out
# request is left out: each retry could cost another full timeout.
_TRANSIENT_ERRORS = (
    ModelRateLimitError,
    ModelServerError,
    ModelUnavailableError,
    ModelConnectionError,
)


def _as_planner_tool[**P, R](tool: Callable[P, R]) -> Callable[P, R]:
    """Send a tool's bad-input errors back to the planner as a retry message."""

    @wraps(tool)
    def planner_tool(*args: P.args, **kwargs: P.kwargs) -> R:
        try:
            return tool(*args, **kwargs)
        except (tools.UnknownIdError, ValueError) as error:
            raise ModelRetry(str(error)) from error

    return planner_tool


planner = Agent(
    output_type=[PlanDraft, CannotPlan],
    instructions=PLANNER_INSTRUCTIONS,
    tools=[
        _as_planner_tool(tools.list_destinations),
        _as_planner_tool(tools.search_flights),
        _as_planner_tool(tools.list_accommodations),
        _as_planner_tool(tools.estimate_budget),
    ],
    retries=2,
)


@planner.output_validator
def _reject_invalid_draft(output: PlanDraft | CannotPlan) -> PlanDraft | CannotPlan:
    if isinstance(output, PlanDraft):
        output = correct_budget_sign(output)
        problems = find_draft_problems(output)
        if problems:
            raise ModelRetry(" ".join(problems))
    return output


def plan_trip(
    request: str, *, model: Model | str | None = None
) -> TripPlan | CannotPlan | AgentError:
    """Turn one travel request into a plan, a cannot-plan result, or an error.

    Args:
        request: The user's request in natural language.
        model: Overrides the configured model. Used by tests and the eval.

    Raises:
        ConfigurationError: no model was passed and `TRIP_AGENT_MODEL` is not
            set, or (as `MissingCredentialsError`) its API key is missing.
    """
    if not request.strip():
        return CannotPlan(
            reason="missing_info",
            message="The request is empty.",
            questions=DEFAULT_QUESTIONS,
        )

    model = model or load_settings().model

    for attempt in range(MAX_TRANSIENT_RETRIES + 1):
        try:
            run = planner.run_sync(
                request,
                model=model,
                model_settings=MODEL_SETTINGS,
                usage_limits=UsageLimits(request_limit=MAX_MODEL_REQUESTS),
            )
            break
        except AgentRunError as error:
            out_of_retries = attempt == MAX_TRANSIENT_RETRIES
            if not _is_transient(error) or out_of_retries:
                return AgentError(message=f"{type(error).__name__}: {error}")
            time.sleep(RETRY_WAIT_SECONDS * (attempt + 1))

    output = run.output
    if isinstance(output, CannotPlan):
        return _with_default_questions(output)
    return build_trip_plan(output)


def _is_transient(error: AgentRunError) -> bool:
    """True for failures worth retrying: rate limits and server errors."""
    if isinstance(error, ModelRequestTimeout):
        return False
    if isinstance(error, _TRANSIENT_ERRORS):
        return True
    if isinstance(error, ModelHTTPError):
        return error.status_code == 429 or error.status_code >= 500
    return False


def _with_default_questions(result: CannotPlan) -> CannotPlan:
    """Guarantee a missing_info result always asks the customer something."""
    if result.reason == "missing_info" and not result.questions:
        return result.model_copy(update={"questions": DEFAULT_QUESTIONS})
    return result
