"""Command-line wrapper around `plan_trip`: one request in, one JSON result out.

    uv run trip-agent "Long weekend in Europe, flying from SFO."
    echo "Cheap." | uv run trip-agent
    uv run python -m trip_agent "Cheap."

The result is printed to stdout as JSON, so it can be piped. Exit codes let a
script tell the outcomes apart without parsing it.
"""

import argparse
import sys
from collections.abc import Sequence

from trip_agent.config import ConfigurationError
from trip_agent.models import AgentError
from trip_agent.planner import plan_trip

EXIT_OK = 0  # a plan, or a cannot-plan result for the customer to act on
EXIT_AGENT_ERROR = 1  # the model call failed
EXIT_CONFIGURATION_ERROR = 2  # the model setting or API key is missing


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="trip-agent",
        description="Turn one travel request into a trip plan, printed as JSON.",
    )
    parser.add_argument(
        "request",
        nargs="*",
        help="The travel request. Read from stdin when omitted.",
    )
    args = parser.parse_args(argv)

    request = " ".join(args.request) if args.request else sys.stdin.read()

    try:
        result = plan_trip(request)
    except ConfigurationError as error:
        print(f"Configuration error: {error}", file=sys.stderr)
        return EXIT_CONFIGURATION_ERROR

    print(result.model_dump_json(indent=2))
    return EXIT_AGENT_ERROR if isinstance(result, AgentError) else EXIT_OK
