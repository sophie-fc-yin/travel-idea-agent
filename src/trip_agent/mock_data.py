"""Loads the mock travel data from the JSON files in `data/`.

Each loader validates its file against the record type in `models.py` and
caches the result, so the files are read once per process.
"""

import json
from functools import cache
from pathlib import Path

from pydantic import BaseModel

from trip_agent.models import Accommodation, Airport, Destination, Flight

_DATA_DIR = Path(__file__).parent / "data"


def _load_records[RecordT: BaseModel](
    filename: str, record_type: type[RecordT]
) -> tuple[RecordT, ...]:
    rows = json.loads((_DATA_DIR / filename).read_text())
    return tuple(record_type.model_validate(row) for row in rows)


@cache
def load_destinations() -> tuple[Destination, ...]:
    return _load_records("destinations.json", Destination)


@cache
def load_airports() -> tuple[Airport, ...]:
    return _load_records("airports.json", Airport)


@cache
def load_flights() -> tuple[Flight, ...]:
    return _load_records("flights.json", Flight)


@cache
def load_accommodations() -> tuple[Accommodation, ...]:
    return _load_records("accommodations.json", Accommodation)
