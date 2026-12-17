"""The four tools the planner calls, as plain functions over the mock data.

Nothing here depends on the agent framework, so the tools can be tested and
reused directly. The docstrings are what the planner reads when deciding which
tool to call, so they describe behaviour, not implementation.
"""

import math

from pydantic import BaseModel, Field

from trip_agent.mock_data import (
    load_accommodations,
    load_airports,
    load_destinations,
    load_flights,
)
from trip_agent.models import (
    Accommodation,
    Airport,
    BudgetBreakdown,
    Destination,
    Flight,
)

ROOM_CAPACITY = 2
FLIGHT_LEGS_PER_TRIP = 2  # out and back, at the same price


class UnknownIdError(LookupError):
    """A tool was given an ID that is not in the mock data."""


class FlightSearchResult(BaseModel):
    flights: list[Flight]
    unrecognised_places: list[str] = Field(
        default_factory=list,
        description="Inputs that matched no airport code or city.",
    )
    known_airports: list[Airport] = Field(
        default_factory=list,
        description="Every airport, returned only when a place was unrecognised.",
    )


def list_destinations(
    continent: str | None = None, region: str | None = None
) -> list[Destination]:
    """List the destinations that can be planned, with their descriptions.

    Both filters are optional and case-insensitive. Call with no filters to see
    every destination; an unknown continent or region returns an empty list.

    Args:
        continent: e.g. "Europe", "Asia", "North America".
        region: e.g. "Southern Europe", "Caribbean", "Southeast Asia".
    """
    return [
        destination
        for destination in load_destinations()
        if _matches(destination.continent, continent)
        and _matches(destination.region, region)
    ]


def search_flights(
    origin: str, destination: str, max_price: float | None = None
) -> FlightSearchResult:
    """Find direct flights between two places, in either direction.

    Each place is an airport code ("JFK") or a city name ("New York"), matched
    case-insensitively. If a place is not recognised, the result names it and
    lists the known airports so the intended one can be picked and searched
    again. An empty `flights` list with no unrecognised places means there is
    no direct route.

    Args:
        origin: Airport code or city the trip starts from.
        destination: Airport code or city the trip goes to.
        max_price: Highest one-way price per person, in USD. A negative
            value is read as a sign typo and treated as positive.
    """
    max_price = _normalise_price_cap(max_price, "max_price")
    origin_code = _resolve_airport_code(origin)
    destination_code = _resolve_airport_code(destination)

    unrecognised = [
        place
        for place, code in ((origin, origin_code), (destination, destination_code))
        if code is None
    ]
    if unrecognised:
        return FlightSearchResult(
            flights=[],
            unrecognised_places=unrecognised,
            known_airports=list(load_airports()),
        )

    route = {origin_code, destination_code}
    flights = [
        flight
        for flight in load_flights()
        if {flight.origin_code, flight.destination_code} == route
        and (max_price is None or flight.price_per_person_usd <= max_price)
    ]
    return FlightSearchResult(flights=flights)


def list_accommodations(
    destination_id: str, max_price_per_night: float | None = None
) -> list[Accommodation]:
    """List the places to stay in one destination, with descriptions and prices.

    Args:
        destination_id: ID returned by list_destinations.
        max_price_per_night: Highest price per room per night, in USD. A
            negative value is read as a sign typo and treated as positive.
    """
    max_price_per_night = _normalise_price_cap(
        max_price_per_night, "max_price_per_night"
    )
    find_destination(destination_id)
    return [
        accommodation
        for accommodation in load_accommodations()
        if accommodation.destination_id == destination_id
        and (
            max_price_per_night is None
            or accommodation.price_per_night_usd <= max_price_per_night
        )
    ]


def estimate_budget(
    accommodation_id: str,
    nights: int,
    travellers: int,
    flight_id: str | None = None,
) -> BudgetBreakdown:
    """Compute the cost of a trip. Always use this instead of adding prices up.

    Flights are a return trip for every traveller. One room holds two people,
    so larger groups are charged for extra rooms.

    Args:
        accommodation_id: ID returned by list_accommodations.
        nights: Number of nights stayed.
        travellers: Number of people travelling.
        flight_id: ID returned by search_flights. Omit when there is no origin.
    """
    if nights < 1 or travellers < 1:
        raise ValueError("nights and travellers must each be at least 1.")

    accommodation = find_accommodation(accommodation_id)
    rooms = math.ceil(travellers / ROOM_CAPACITY)
    accommodation_usd = accommodation.price_per_night_usd * nights * rooms

    flights_usd = 0.0
    if flight_id is not None:
        flight = find_flight(flight_id)
        flights_usd = flight.price_per_person_usd * travellers * FLIGHT_LEGS_PER_TRIP

    return BudgetBreakdown(
        flights_usd=flights_usd,
        accommodation_usd=accommodation_usd,
        total_usd=flights_usd + accommodation_usd,
    )


# --- Lookups by ID -----------------------------------------------------------


def find_destination(destination_id: str) -> Destination:
    return _find_by_id(load_destinations(), destination_id, "destination")


def find_flight(flight_id: str) -> Flight:
    return _find_by_id(load_flights(), flight_id, "flight")


def find_accommodation(accommodation_id: str) -> Accommodation:
    return _find_by_id(load_accommodations(), accommodation_id, "accommodation")


def find_airport(code: str) -> Airport:
    for airport in load_airports():
        if airport.code == code:
            return airport
    raise UnknownIdError(f"No airport with code '{code}'.")


def _find_by_id[RecordT: (Destination, Flight, Accommodation)](
    records: tuple[RecordT, ...], record_id: str, kind: str
) -> RecordT:
    for record in records:
        if record.id == record_id:
            return record
    raise UnknownIdError(
        f"No {kind} with ID '{record_id}'. Use an ID returned by a tool."
    )


def _matches(value: str, wanted: str | None) -> bool:
    return wanted is None or value.casefold() == wanted.strip().casefold()


def _normalise_price_cap(cap: float | None, name: str) -> float | None:
    """Read a negative cap as a sign typo; reject zero, which can match nothing."""
    if cap is None:
        return None
    if cap == 0:
        raise ValueError(f"{name} must be greater than 0.")
    return abs(cap)


def _resolve_airport_code(place: str) -> str | None:
    """Map an airport code or city name to an airport code, ignoring case."""
    wanted = place.strip().casefold()
    for airport in load_airports():
        if wanted in (airport.code.casefold(), airport.city.casefold()):
            return airport.code
    return None
