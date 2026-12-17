import pytest

from trip_agent.tools import (
    UnknownIdError,
    estimate_budget,
    list_accommodations,
    list_destinations,
    search_flights,
)


def test_list_destinations_without_filters_returns_everything():
    assert len(list_destinations()) == 12


def test_list_destinations_filters_case_insensitively():
    europe = list_destinations(continent="europe")
    caribbean = list_destinations(region="CARIBBEAN")

    assert europe and all(d.continent == "Europe" for d in europe)
    assert {d.id for d in caribbean} == {"dest_cancun", "dest_san_juan"}


def test_list_destinations_with_unknown_region_is_empty():
    assert list_destinations(region="Antarctica") == []


def test_search_flights_accepts_codes_and_cities_in_any_case():
    by_code = search_flights("jfk", "HND")
    by_city = search_flights("new york", "Tokyo")

    assert [f.id for f in by_code.flights] == ["fl_jfk_hnd"]
    assert by_city.flights == by_code.flights


def test_search_flights_finds_the_return_direction():
    assert [f.id for f in search_flights("Porto", "Lisbon").flights] == ["fl_lis_opo"]


def test_search_flights_applies_the_price_cap():
    assert search_flights("JFK", "HND", max_price=500).flights == []


def test_search_flights_with_no_direct_route_is_empty_without_suggestions():
    result = search_flights("JFK", "Seville")

    assert result.flights == []
    assert result.unrecognised_places == []
    assert result.known_airports == []


def test_search_flights_names_an_unrecognised_place_and_lists_airports():
    result = search_flights("JFK", "Tokio")

    assert result.flights == []
    assert result.unrecognised_places == ["Tokio"]
    assert "HND" in {airport.code for airport in result.known_airports}


def test_list_accommodations_returns_only_that_destination_under_the_cap():
    stays = list_accommodations("dest_san_juan", max_price_per_night=200)

    assert {s.id for s in stays} == {
        "acc_san_juan_casa_sol",
        "acc_san_juan_ocean_park",
    }


def test_list_accommodations_rejects_an_unknown_destination():
    with pytest.raises(UnknownIdError):
        list_accommodations("dest_atlantis")


def test_estimate_budget_charges_a_return_flight_per_traveller():
    # JFK-San Juan is $160 one way; Casa Sol is $185 a night.
    budget = estimate_budget(
        "acc_san_juan_casa_sol", nights=7, travellers=2, flight_id="fl_jfk_sju"
    )

    assert budget.flights_usd == 160 * 2 * 2
    assert budget.accommodation_usd == 185 * 7
    assert budget.total_usd == 1935


def test_estimate_budget_adds_a_room_for_every_two_travellers():
    # Parkside Suites is $170 a night.
    for_three = estimate_budget("acc_orlando_parkside_suites", nights=5, travellers=3)
    for_four = estimate_budget("acc_orlando_parkside_suites", nights=5, travellers=4)

    assert for_three.accommodation_usd == 170 * 5 * 2
    assert for_four.accommodation_usd == 170 * 5 * 2


def test_estimate_budget_without_a_flight_covers_accommodation_only():
    budget = estimate_budget("acc_san_juan_casa_sol", nights=5, travellers=2)

    assert budget.flights_usd == 0
    assert budget.total_usd == budget.accommodation_usd


def test_estimate_budget_rejects_unknown_ids_and_non_positive_counts():
    with pytest.raises(UnknownIdError):
        estimate_budget("acc_nowhere", nights=5, travellers=2)
    with pytest.raises(UnknownIdError):
        estimate_budget(
            "acc_san_juan_casa_sol", nights=5, travellers=2, flight_id="fl_nowhere"
        )
    with pytest.raises(ValueError):
        estimate_budget("acc_san_juan_casa_sol", nights=0, travellers=2)


def test_a_negative_price_cap_is_read_as_a_sign_typo():
    assert search_flights("JFK", "HND", max_price=-500).flights == []
    assert search_flights("Porto", "Lisbon", max_price=-10_000) == search_flights(
        "Porto", "Lisbon", max_price=10_000
    )
    assert list_accommodations(
        "dest_san_juan", max_price_per_night=-200
    ) == list_accommodations("dest_san_juan", max_price_per_night=200)


def test_a_zero_price_cap_is_rejected():
    with pytest.raises(ValueError):
        search_flights("JFK", "HND", max_price=0)
    with pytest.raises(ValueError):
        list_accommodations("dest_san_juan", max_price_per_night=0)


def test_estimate_budget_for_one_traveller_is_one_room_and_one_return_flight():
    budget = estimate_budget(
        "acc_san_juan_casa_sol", nights=7, travellers=1, flight_id="fl_jfk_sju"
    )

    assert budget.accommodation_usd == 185 * 7
    assert budget.flights_usd == 160 * 2
