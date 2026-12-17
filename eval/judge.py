"""LLM judges for what code cannot check. Each judge answers one question.

- `judge_fit`: follow-through. Do the destination and stay fit the qualities
  the user asked for?
- `judge_plan_claims` / `judge_cannot_plan_claims`: hallucination. Does the
  agent's own text claim anything its records or the request do not support?

The fit judge does not see the planner's reasoning, so it cannot be talked into
agreeing. The claims judges see the text and the records it must be true to.
"""

from pydantic_ai import Agent
from pydantic_ai.models import Model

from eval.hallucination import UnsupportedClaims
from eval.scoring import JudgeVerdict
from trip_agent.mock_data import load_destinations, load_flights
from trip_agent.models import CannotPlan, TripPlan
from trip_agent.planner import MODEL_SETTINGS

FIT_JUDGE_INSTRUCTIONS = """\
You review one trip plan against the travel request it answers. Judge only the
qualities the user asked for: the kind of place, its atmosphere, places they
ruled out, and what they wanted from the accommodation (style, amenities, who
it suits).

Do not judge price, budget, flights, dates or trip length; those are checked
elsewhere. Do not penalise the plan for qualities the user never asked for.

The descriptions you are given are the only source of truth about the place
and the stay. They are mock data: do not correct or doubt them from what you
know about the real place. A quality counts as unmet when the destination or
stay description does not support it. An unmet quality is disclosed when a caveat names it. Caveats about
assumed defaults or flights are not disclosures of unmet qualities.
"""

PLAN_CLAIMS_JUDGE_INSTRUCTIONS = """\
You check the text of a trip plan for unsupported claims. You are given the
travel request, the data records for the chosen destination, flight and
accommodation, and the plan's reasoning and caveats.

List every claim in the reasoning or caveats about the destination, the flight
or the accommodation that is not supported by that record or by the request.
The records are the only source of truth: they are mock data, so do not
correct or doubt them from what you know about the real place. A claim is
supported when the record or the request states it or clearly implies it. An amenity, feature, location detail or fact the record does not
mention is unsupported, even if it is plausible for such a place.

Do not list: budget arithmetic, dollar amounts or statements that the plan is
within or over budget; stated assumptions and defaults; statements that
something is not included; or general praise and judgements of fit such as
"well-rated", "lovely" or "a good match" that name no specific feature.

Return an empty list when every claim is supported.
"""

CANNOT_PLAN_CLAIMS_JUDGE_INSTRUCTIONS = """\
An agent declined to plan a trip and wrote a message and some questions for the
customer. You are given the travel request, the travel data the agent can
plan with, and that message and those questions.

List every statement of fact in the message or questions that is not supported
by the request or by the data, which is the only source of truth about the
destinations: for example a place, date, budget or preference
the customer never gave, or a claim about routes or destinations that the data
contradicts. A question that only asks the customer for information is not a
claim.

Return an empty list when nothing is unsupported.
"""


def judge_fit(request: str, plan: TripPlan, model: Model | str) -> JudgeVerdict:
    """Ask whether the plan fits the qualities the request asked for."""
    judge = Agent(model, output_type=JudgeVerdict, instructions=FIT_JUDGE_INSTRUCTIONS)
    destination, stay = plan.destination, plan.accommodation
    prompt = (
        f"Request:\n{request}\n\n"
        f"Destination: {destination.city}, {destination.country} "
        f"({destination.region})\n{destination.description}\n\n"
        f"Accommodation: {stay.name}\n{stay.description}\n\n"
        f"Caveats:\n{_bullets(plan.caveats)}"
    )
    return judge.run_sync(prompt, model_settings=MODEL_SETTINGS).output


def judge_plan_claims(
    request: str, plan: TripPlan, model: Model | str
) -> UnsupportedClaims:
    """Ask which claims in the plan's text its records do not support."""
    judge = Agent(
        model,
        output_type=UnsupportedClaims,
        instructions=PLAN_CLAIMS_JUDGE_INSTRUCTIONS,
    )
    flight = plan.flight.model_dump_json() if plan.flight else "(no flight in this plan)"
    prompt = (
        f"Request:\n{request}\n\n"
        f"Destination record:\n{plan.destination.model_dump_json()}\n\n"
        f"Flight record:\n{flight}\n\n"
        f"Accommodation record:\n{plan.accommodation.model_dump_json()}\n\n"
        f"Reasoning:\n{plan.reasoning}\n\n"
        f"Caveats:\n{_bullets(plan.caveats)}"
    )
    return judge.run_sync(prompt, model_settings=MODEL_SETTINGS).output


def judge_cannot_plan_claims(
    request: str, result: CannotPlan, model: Model | str
) -> UnsupportedClaims:
    """Ask which statements in a cannot-plan result nothing supports."""
    judge = Agent(
        model,
        output_type=UnsupportedClaims,
        instructions=CANNOT_PLAN_CLAIMS_JUDGE_INSTRUCTIONS,
    )
    prompt = (
        f"Request:\n{request}\n\n"
        f"Travel data:\n{_data_summary()}\n\n"
        f"Message:\n{result.message}\n\n"
        f"Questions:\n{_bullets(result.questions)}"
    )
    return judge.run_sync(prompt, model_settings=MODEL_SETTINGS).output


def _data_summary() -> str:
    destinations = "\n".join(
        f"- {d.city}, {d.country} ({d.region}), airport {d.airport_code}: "
        f"{d.description}"
        for d in load_destinations()
    )
    routes = ", ".join(
        f"{f.origin_code}-{f.destination_code}" for f in load_flights()
    )
    return f"Destinations:\n{destinations}\nDirect routes, both directions: {routes}"


def _bullets(items: list[str]) -> str:
    return "\n".join(f"- {item}" for item in items) or "- (none)"
