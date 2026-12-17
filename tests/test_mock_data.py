from collections import Counter

from trip_agent.mock_data import (
    load_accommodations,
    load_airports,
    load_destinations,
    load_flights,
)


def test_ids_are_unique_within_each_file():
    for records in (load_destinations(), load_flights(), load_accommodations()):
        ids = [record.id for record in records]
        assert len(ids) == len(set(ids))

    codes = [airport.code for airport in load_airports()]
    assert len(codes) == len(set(codes))


def test_every_airport_code_refers_to_a_known_airport():
    known_codes = {airport.code for airport in load_airports()}

    for destination in load_destinations():
        assert destination.airport_code in known_codes
    for flight in load_flights():
        assert flight.origin_code in known_codes
        assert flight.destination_code in known_codes


def test_every_accommodation_belongs_to_a_known_destination():
    destination_ids = {destination.id for destination in load_destinations()}

    for accommodation in load_accommodations():
        assert accommodation.destination_id in destination_ids


def test_every_destination_has_at_least_two_accommodations():
    stays_per_destination = Counter(
        accommodation.destination_id for accommodation in load_accommodations()
    )

    for destination in load_destinations():
        assert stays_per_destination[destination.id] >= 2


def test_warm_months_are_calendar_months():
    for destination in load_destinations():
        assert destination.warm_months
        assert all(1 <= month <= 12 for month in destination.warm_months)


def test_no_route_is_listed_twice_in_either_direction():
    routes = [
        frozenset((flight.origin_code, flight.destination_code))
        for flight in load_flights()
    ]
    assert len(routes) == len(set(routes))
