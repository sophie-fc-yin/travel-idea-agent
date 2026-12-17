# Trip Idea Agent

A single-turn agent that turns one natural-language travel request into a typed trip
suggestion. One function, `plan_trip(request)`, returns a plan, a "cannot plan" result
that asks the customer for something, or an error.

Built with [Pydantic AI](https://ai.pydantic.dev/) on Gemini Flash, over mock travel data.

- The brief: [`docs/ASSIGNMENT.md`](docs/ASSIGNMENT.md)
- Process notes and transcripts: `PROCESS.md` (added separately)

> **Status.** The unit tests pass against a scripted stand-in model. A full run against
> Gemini has not completed yet: one real call returned a 503 "high demand" from
> `gemini-3.8-flash`, and two longer runs stalled. See [Known gaps](#known-gaps).

## Setup

Needs [uv](https://docs.astral.sh/uv/) (`brew install uv`). uv installs Python 3.12 itself.

```bash
git clone https://github.com/sophie-fc-yin/travel-idea-agent.git
cd travel-idea-agent
uv sync
cp .env.example .env
```

Then put a Google AI Studio key in `.env` (free tier: <https://aistudio.google.com/apikey>):

```
GOOGLE_API_KEY=<your key>
TRIP_AGENT_MODEL=google:gemini-3.1-flash-lite
```

Check the install. This needs no key:

```bash
uv run pytest
```

## Using the agent

The agent is one Python function, `plan_trip`, with a thin CLI wrapper around it.

From the shell:

```bash
uv run trip-agent "Relaxing beach week in February under \$2000 for two, leaving from JFK. Want a nice hotel."
echo "Cheap." | uv run trip-agent          # the request can also come from stdin
uv run python -m trip_agent "Cheap."       # same thing, without the console script
```

The CLI prints the result as JSON on stdout and has no flags; the model comes from
`TRIP_AGENT_MODEL`.

| Outcome | stdout | Exit code |
| --- | --- | --- |
| `TripPlan` or `CannotPlan` | JSON result | 0 |
| `AgentError` | JSON result | 1 |
| Missing model setting or API key | Nothing; the message goes to stderr | 2 |

From Python:

```python
from trip_agent import plan_trip
from trip_agent.models import AgentError, CannotPlan, TripPlan

result = plan_trip("Long weekend in Europe, flying from SFO. Boutique hotel under $300/night.")

match result:
    case TripPlan():
        print(result.destination.city, result.accommodation.name)
        print(f"Total: ${result.budget.total_usd:,.0f}")
        for caveat in result.caveats:
            print("-", caveat)
    case CannotPlan():
        print(result.reason, result.message)
        for question in result.questions:
            print("?", question)
    case AgentError():
        print("System failure:", result.message)
```

Each call is independent: one request in, one result out, nothing remembered.

## What comes back

Every result is a Pydantic model with an `outcome` field (`plan`, `cannot_plan` or
`agent_error`). The types are in [`src/trip_agent/models.py`](src/trip_agent/models.py).

**`TripPlan`** — a plan was made.

| Field | Meaning |
| --- | --- |
| `destination` | The chosen destination record (city, country, region, description) |
| `origin` | The origin airport, or `null` if the request gave none |
| `travellers`, `nights` | As stated, or the defaults (2 travellers, 5 nights) |
| `flight` | The direct flight used, or `null` when there is no origin |
| `accommodation` | The chosen stay, with its price per room per night |
| `budget` | `flights_usd`, `accommodation_usd`, `total_usd`, computed in code |
| `stated_budget` | The user's budget: `limit_usd`, `flexible`, `excludes_flights`; `null` if none |
| `reasoning` | Why this destination and stay fit the request |
| `caveats` | A list of strings: every assumption, dropped quality and over-budget flag |

**`CannotPlan`** — the customer has something to decide or supply.

| `reason` | When |
| --- | --- |
| `missing_info` | Nothing to choose a destination by, e.g. `"Cheap."`. `questions` lists what to ask |
| `no_route` | The named destination is not in the data, or there is no direct flight from the origin. No substitute is offered |
| `budget_infeasible` | The budget is strict and even the cheapest option exceeds it |

**`AgentError`** — the system failed (model outage, rate limit, invalid key, or the
planner never produced a valid plan). It is a separate type so a system failure is never
mistaken for a question to the customer.

## Configuration and failure behaviour

Settings come from the environment, or from `.env` in the working directory.

| Variable | Purpose |
| --- | --- |
| `GOOGLE_API_KEY` | Google AI Studio key. `GEMINI_API_KEY` is also accepted |
| `TRIP_AGENT_MODEL` | Pydantic AI model id. Required; there is no default in code |

Provider and model: Gemini Flash through the Google API, chosen for its free tier and
tool calling. Any Pydantic AI model id that supports tool calling can be set instead.

| Situation | What happens |
| --- | --- |
| `TRIP_AGENT_MODEL` is not set | `ConfigurationError` naming the variable, before any model call |
| A Google model is set and no key is present | `MissingCredentialsError` (a `ConfigurationError`), before any model call |
| The key is invalid | `AgentError`. Not retried |
| Rate limit, timeout or server error | Retried up to 2 times with a short wait, then `AgentError` |
| The planner's draft fails validation | Sent back to the planner up to 2 times, then `AgentError` |
| The request is empty | `CannotPlan` with `missing_info`, without calling the model |

`.env` is git-ignored; only `.env.example` is committed.

## How it works

One planner agent holds four tools and decides its own tool calls in a loop, capped at
15 model requests. It returns a draft of IDs only; code checks the draft and builds the
final plan, so names, prices and totals always come from the data.

| Tool | Does |
| --- | --- |
| `list_destinations(continent?, region?)` | Lists destinations with descriptions and warm months. The planner picks by description, which also covers typos |
| `search_flights(origin, destination, max_price?)` | Direct flights between two airport codes or city names, in either direction, ignoring case |
| `list_accommodations(destination_id, max_price_per_night?)` | Stays in one destination with descriptions and prices |
| `estimate_budget(accommodation_id, nights, travellers, flight_id?)` | The only place sums are computed |

Draft checks done in code (`plan_builder.py`): every ID exists, the stay is in the
destination, the flight connects origin and destination, and a strict budget is not
exceeded.

Rules the agent follows:

- **Never bent:** origin, destination and budget. An origin is never assumed.
- **Can bend:** qualities such as hotel style. If a strict budget only allows a lesser
  option, it is chosen and each dropped quality becomes a caveat.
- **Budget** is strict unless the user says it is flexible or asks to be flagged. A
  flexible budget that is exceeded gets a caveat with the exact overage.
- **No origin:** the plan has no flights and the budget covers accommodation only.

Assumptions, each stated as a caveat when it applies:

- Prices are US dollars and do not vary by date.
- 2 travellers and 5 nights when not stated.
- One room holds two people; larger groups pay for extra rooms.
- Flights are direct only, and the return costs the same as the outbound.
- A negative money amount is read as a sign typo and treated as positive.

## Eval

> No report is committed yet because no full run against Gemini has completed.

```bash
uv run python -m eval.run                 # all seven cases, writes eval/report.md
uv run python -m eval.run --no-judge      # code checks only, no LLM judge calls
uv run python -m eval.run --case cheap    # one case
```

The seven cases are the example requests from the brief. Each is scored on three
dimensions:

| Dimension | Asks | How |
| --- | --- | --- |
| Follow-through | Did it do what was asked: right result type, region, exclusions, route, fitting stay | Code checks, plus an LLM judge for qualitative fit |
| Budget | Are the numbers right: totals recomputed from IDs, within a strict budget or flagged | Code |
| Hallucination | Is what it says true to the request and the data: no invented origin or budget, no dollar amount or claim the records don't support | Code checks, plus an LLM judge that lists unsupported claims |

The judge model is `TRIP_AGENT_JUDGE_MODEL`, falling back to `TRIP_AGENT_MODEL`.

## Decisions

| Decision | Why |
| --- | --- |
| Python and Pydantic AI, not Next.js + TypeScript | The output is a typed union, which Pydantic AI validates directly; it was the faster stack for the time budget |
| One tool per concern, selected by ID | Clean boundaries, and an ID cannot be confused or invented the way a place name can |
| One planner agent in a tool loop | The request decides which tools are needed (no origin means no flight search); a fixed pipeline would need that branching written by hand |
| Code builds the final plan from IDs | The model never writes a name, price or total, so it cannot misreport them |
| `CannotPlan` and `AgentError` are separate types | One asks the customer for a decision; the other is a system failure |
| Ask only when there is nothing to plan from | A region or a few qualities are enough to pick a destination; defaults are stated as caveats instead of asked |
| A named destination is planned or refused | Offering a different place would ignore the one hard thing the user said |
| LLM judge in the eval only | Hard facts are checked in code; the judge covers only what code cannot, qualitative fit and unsupported claims |

## Known gaps

- **No completed run against Gemini.** One real call ended in `AgentError` after a 503
  from the model; two longer runs produced no output and were stopped. There is no eval
  report yet.
- **No request timeout.** The planner's model call sets no timeout, so a stalled request
  can make `plan_trip` wait indefinitely. This is the likely cause of the stalled runs,
  but it is unconfirmed. Fix: a per-request timeout and an overall time limit.
- **The default model is `gemini-3.1-flash-lite`, chosen after `gemini-3.8-flash` and
  `gemini-3.5-flash` stalled.** It is a smaller model, so tool calling may be less
  reliable. If it is rejected or overloaded, set `TRIP_AGENT_MODEL` to another Flash
  model.
- **A strict budget that never validates ends in `AgentError`,** not
  `budget_infeasible`, when the planner keeps returning over-budget drafts.
- **The missing-key check covers Google models only.** Another provider's missing key
  surfaces as `AgentError` at call time.
- **The eval covers the brief's seven cases only.** `no_route` and `budget_infeasible`
  are exercised by unit tests on the tools and plan builder, not by an eval case.
- **Three eval checks match keywords in the caveats,** so rewording a caveat can fail
  them.

Cut on purpose: multi-destination trips, connecting flights, date-specific prices,
similarity search for place names, a UI, CLI flags, multi-turn conversation, persistence.

## Layout

```
src/trip_agent/
  __init__.py       exports plan_trip
  cli.py            the trip-agent command (also python -m trip_agent)
  planner.py        the agent, its prompt, plan_trip, retries
  plan_builder.py   validates a draft and builds the TripPlan in code
  tools.py          the four tools as plain functions
  models.py         data records and result types
  mock_data.py      loads and validates the JSON
  config.py         model and key settings
  data/             destinations, airports, flights, accommodations (JSON)
eval/               the eval harness: cases, scoring, judges, report
tests/              unit tests, no network or key needed
docs/ASSIGNMENT.md  the brief
```
