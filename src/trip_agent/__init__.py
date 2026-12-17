"""Single-turn trip idea agent over mock travel data."""

import os

# Pydantic AI prints a startup banner to stdout on first use; keep output clean.
os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")

from trip_agent.planner import plan_trip  # noqa: E402

__all__ = ["plan_trip"]
