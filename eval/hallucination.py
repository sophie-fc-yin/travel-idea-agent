"""Hallucination checks: is what the agent wrote true to the request and the data?

Follow-through asks "did it do what was asked". This dimension asks "is what it
says supported". Names, prices and totals are filled in by code from IDs, so
they cannot be invented; these checks target what the model writes itself:

- the request fields it interpreted (origin, travellers, nights, stated budget)
- dollar amounts quoted in its reasoning, caveats, message and questions
- claims about the chosen records, read by an LLM judge (`claims_check`)

They run on whatever the agent returned, whether or not that was the expected
result type. An `AgentError` has no model-written text, so it has no checks.
"""

import re

from pydantic import BaseModel, Field

from eval.cases import EvalCase
from eval.scoring import Check, PlanResult
from trip_agent.models import AgentError, CannotPlan, StatedBudget, TripPlan

# The agent's documented defaults, which must be named in a caveat when used.
DEFAULT_TRAVELLERS = 1
DEFAULT_NIGHTS = 5
TRAVELLER_WORDS = ("traveller", "traveler", "people", "adult", "guest", "person")
TRIP_LENGTH_WORDS = ("night", "day", "length", "duration")

# "$2,000", "$185", "$1.9k", "$5k"
DOLLAR_AMOUNT = re.compile(r"\$\s?(\d[\d,]*(?:\.\d+)?)([kK]\b)?")
ROUNDING_TOLERANCE_USD = 1.0
ROUNDING_TOLERANCE_K_USD = 50.0  # "$1.9k" for $1,935

PLAN_CLAIMS_CHECK = "judge: no unsupported claims about destination, flight or stay"
CANNOT_PLAN_CLAIMS_CHECK = "judge: message and questions state nothing unsupported"


class UnsupportedClaims(BaseModel):
    """The hallucination judge's verdict: every claim it could not support."""

    claims: list[str] = Field(
        description=(
            "Each unsupported claim, quoted or closely paraphrased, with what is "
            "missing. Empty when every claim is supported."
        )
    )


def score_hallucination(case: EvalCase, result: PlanResult) -> list[Check]:
    """The code checks. Judge checks are added by `claims_check`."""
    if isinstance(result, AgentError):
        return []
    if isinstance(result, CannotPlan):
        texts = [result.message, *result.questions]
        return [_amounts_check(texts, _amounts_in(case.request))]
    return [
        _origin_check(case, result),
        _stated_or_default_check(
            "traveller count comes from the request or the stated default",
            got=result.travellers,
            stated=case.travellers,
            default=DEFAULT_TRAVELLERS,
            caveats=result.caveats,
            caveat_words=TRAVELLER_WORDS,
        ),
        _stated_or_default_check(
            "trip length comes from the request or the stated default",
            got=result.nights,
            stated=case.nights,
            default=DEFAULT_NIGHTS,
            caveats=result.caveats,
            caveat_words=TRIP_LENGTH_WORDS,
        ),
        _stated_budget_check(case, result),
        _amounts_check(
            [result.reasoning, *result.caveats],
            _plan_figures(result) + _amounts_in(case.request),
        ),
    ]


def claims_check(
    result: TripPlan | CannotPlan, verdict: UnsupportedClaims | None, error: str = ""
) -> Check:
    """Turn the judge's verdict into a check. None means the judge failed."""
    name = PLAN_CLAIMS_CHECK if isinstance(result, TripPlan) else CANNOT_PLAN_CLAIMS_CHECK
    if verdict is None:
        return Check(name, None, error)
    return Check(name, not verdict.claims, " / ".join(verdict.claims) or "none found")


# --- Interpreted request fields ----------------------------------------------


def _origin_check(case: EvalCase, plan: TripPlan) -> Check:
    got = plan.origin.code if plan.origin else None
    return Check(
        "origin comes from the request",
        got == case.origin_code,
        f"request gives {case.origin_code}, plan has {got}",
    )


def _stated_or_default_check(
    name: str,
    *,
    got: int,
    stated: frozenset[int] | None,
    default: int,
    caveats: list[str],
    caveat_words: tuple[str, ...],
) -> Check:
    """Pass on a stated value, or on the default when a caveat names it."""
    if stated is not None and got in stated:
        return Check(name, True, f"{got}, as the request states")

    wanted = f"request states {sorted(stated)}" if stated else "request states none"
    if got != default:
        return Check(name, False, f"{wanted}; plan has {got}, which is not the default")

    disclosed = any(
        word in caveat.lower() for caveat in caveats for word in caveat_words
    )
    return Check(
        name,
        disclosed and stated is None,
        f"{wanted}; plan uses the default {default}, "
        f"{'named' if disclosed else 'not named'} in the caveats",
    )


def _stated_budget_check(case: EvalCase, plan: TripPlan) -> Check:
    return Check(
        "stated budget comes from the request",
        plan.stated_budget == case.budget,
        f"request gives {_describe(case.budget)}, plan has "
        f"{_describe(plan.stated_budget)}",
    )


def _describe(budget: StatedBudget | None) -> str:
    if budget is None:
        return "no budget"
    kind = "flexible" if budget.flexible else "strict"
    scope = "excluding flights" if budget.excludes_flights else "all-in"
    return f"${budget.limit_usd:,.0f} {kind}, {scope}"


# --- Dollar amounts ----------------------------------------------------------


def _amounts_check(texts: list[str], supported_figures: list[float]) -> Check:
    """Every dollar amount in the model's text equals a figure it could cite."""
    unsupported = [
        raw
        for text in texts
        for raw, amount, tolerance in _find_amounts(text)
        if not any(abs(amount - figure) <= tolerance for figure in supported_figures)
    ]
    return Check(
        "dollar amounts in the text match known figures",
        not unsupported,
        f"unsupported: {', '.join(unsupported) or 'none'}",
    )


def _plan_figures(plan: TripPlan) -> list[float]:
    """Figures a plan's text may quote: prices, budget lines, limit, difference."""
    budget = plan.budget
    figures = [
        plan.accommodation.price_per_night_usd,
        budget.flights_usd,
        budget.accommodation_usd,
        budget.total_usd,
    ]
    if plan.flight:
        figures.append(plan.flight.price_per_person_usd)
    stated = plan.stated_budget
    if stated:
        counted = budget.accommodation_usd if stated.excludes_flights else budget.total_usd
        # The gap to the limit covers both "$65 under budget" and an overage.
        figures += [stated.limit_usd, abs(stated.limit_usd - counted)]
    return figures


def _amounts_in(text: str) -> list[float]:
    return [amount for _, amount, _ in _find_amounts(text)]


def _find_amounts(text: str) -> list[tuple[str, float, float]]:
    """Return (text as written, value in USD, rounding tolerance) per amount."""
    amounts = []
    for match in DOLLAR_AMOUNT.finditer(text):
        value = float(match.group(1).replace(",", ""))
        if match.group(2):
            amounts.append((match.group(0), value * 1000, ROUNDING_TOLERANCE_K_USD))
        else:
            amounts.append((match.group(0), value, ROUNDING_TOLERANCE_USD))
    return amounts
