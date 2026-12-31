"""Test the calculations."""

from datetime import date

import pytest

from custom_components.refuel.models import EnergyType, EntryType, LogEntry, Vehicle
from custom_components.refuel.statistics import calculate_history, calculate_statistics


def _vehicle(
    energy_type: EnergyType = EnergyType.PETROL, **kwargs: float | None
) -> Vehicle:
    return Vehicle(vehicle_id="car", name="Car", energy_type=energy_type, **kwargs)


def _fill(odometer: float, quantity: float, **kwargs: object) -> LogEntry:
    values = {"date": date(2024, 1, 1), "is_full": True, **kwargs}
    return LogEntry(
        vehicle_id="car",
        entry_type=EntryType.ENERGY,
        odometer=odometer,
        quantity=quantity,
        unit_price=2.0,
        cost=quantity * 2,
        **values,
    )


def test_no_entries() -> None:
    """Test a vehicle without entries."""
    result = calculate_statistics(_vehicle(initial_odometer=100), [])
    assert result.energy_cost == 0
    assert result.odometer is None
    assert result.distance is None
    assert result.cost_per_km is None
    assert result.average_consumption is None


def test_partial_fill_counts_towards_next_full_fill() -> None:
    """Test full-to-full consumption, with entries in the wrong order."""
    entries = [
        _fill(1600, 30),
        _fill(1000, 50),
        _fill(1300, 12, is_full=False),
    ]
    result = calculate_statistics(_vehicle(initial_odometer=400), entries)
    assert result.average_consumption == pytest.approx(42 / 600 * 100)
    assert result.last_consumption == result.average_consumption
    assert result.distance == 1200
    assert result.cost_per_km == pytest.approx(184 / 1200)


def test_partial_fill_at_the_end_is_ignored_for_consumption() -> None:
    """Test that an open period does not distort the consumption."""
    entries = [_fill(1000, 50), _fill(1500, 30), _fill(1900, 5, is_full=False)]
    result = calculate_statistics(_vehicle(), entries)
    assert result.average_consumption == pytest.approx(6)
    assert result.odometer == 1900


def test_levels_with_capacity() -> None:
    """Test that known levels replace full fills."""
    entries = [
        _fill(1000, 40, is_full=False, level_after=80),
        # 30 kWh charged and 20 % of 80 kWh taken from the battery.
        _fill(1200, 30, is_full=False, level_after=60),
    ]
    assert calculate_statistics(
        _vehicle(capacity=80), entries
    ).last_consumption == pytest.approx(23)
    # The level cannot be converted without the capacity.
    assert calculate_statistics(_vehicle(), entries).last_consumption is None


def test_level_takes_precedence_over_full() -> None:
    """Test an entry that is marked as full but has a lower level."""
    entries = [_fill(1000, 40), _fill(1100, 10, level_after=90)]
    result = calculate_statistics(_vehicle(capacity=50), entries)
    assert result.last_consumption == pytest.approx(15)


def test_impossible_levels() -> None:
    """Test that wrong levels do not give a negative consumption."""
    entries = [_fill(1000, 40, level_after=10), _fill(1100, 1, level_after=100)]
    assert calculate_statistics(_vehicle(capacity=50), entries).last_consumption is None


def test_recent_consumption() -> None:
    """Test that the recent consumption covers enough distance."""
    entries = [_fill(0, 1), _fill(5000, 500), _fill(5600, 30), _fill(6100, 25)]
    result = calculate_statistics(_vehicle(), entries)
    assert result.recent_consumption == pytest.approx(5)
    assert result.last_consumption == pytest.approx(5)
    assert result.average_consumption == pytest.approx(555 / 6100 * 100)


def test_same_odometer() -> None:
    """Test two fills without driving in between."""
    result = calculate_statistics(_vehicle(), [_fill(500, 10), _fill(500, 10)])
    assert result.last_consumption is None
    assert result.cost_per_km is None


def test_other_costs_are_separate() -> None:
    """Test that car wash and tyre change stay out of the cost per km."""
    others = [
        LogEntry(vehicle_id="car", entry_type=kind, date=date(2024, 2, 1), cost=cost)
        for kind, cost in ((EntryType.CAR_WASH, 15), (EntryType.TYRE_CHANGE, 80))
    ]
    result = calculate_statistics(
        _vehicle(initial_odometer=0), [_fill(1000, 50), *others]
    )
    assert result.cost_per_km == pytest.approx(0.1)
    assert result.energy_cost == 100
    assert result.car_wash_cost == 15
    assert result.tyre_change_cost == 80


def test_distance_without_start() -> None:
    """Test that the first fill only marks the start if there is no other."""
    result = calculate_statistics(_vehicle(), [_fill(1000, 50), _fill(1500, 25)])
    assert result.distance == 500
    assert result.cost_per_km == pytest.approx(0.1)


@pytest.mark.parametrize("start", [None, 400])
def test_months_match_totals(start: float | None) -> None:
    """Test that the sums of the months are the totals of the vehicle."""
    vehicle = _vehicle(initial_odometer=start)
    entries = [
        _fill(1600, 30, date=date(2024, 3, 5)),
        _fill(1000, 50, date=date(2024, 1, 31)),
        _fill(1300, 12, date=date(2024, 3, 1)),
    ]
    months = calculate_history(vehicle, entries).months
    total = calculate_statistics(vehicle, entries)
    assert list(months) == ["2024-01", "2024-03"]
    assert months["2024-03"].distance == 600
    assert sum(month.distance for month in months.values()) == total.distance
    assert sum(month.energy_cost for month in months.values()) == total.energy_cost
    distance_cost = sum(month.distance_cost for month in months.values())
    assert distance_cost / total.distance == pytest.approx(total.cost_per_km)
    # The first fill only counts if the odometer before it is known.
    distance_quantity = sum(month.distance_quantity for month in months.values())
    assert distance_quantity == (42 if start is None else 92)


def test_consumption_per_fill() -> None:
    """Test that cars with a tank show the consumption of every fill."""
    entries = [_fill(1000, 50), _fill(1500, 30), _fill(1800, 24)]
    history = calculate_history(_vehicle(), entries)
    expected = [pytest.approx(6), pytest.approx(8)]
    assert [value for _, value in history.consumption_trend] == expected
    assert list(history.consumption.values()) == expected


def test_consumption_of_electric_cars() -> None:
    """Test that single charges only count with a level, the chart averages."""
    entries = [
        _fill(0, 10),
        _fill(500, 200),
        _fill(1000, 20),
        _fill(1200, 38, level_after=100),
        _fill(1300, 20, level_after=100),
    ]
    history = calculate_history(_vehicle(EnergyType.ELECTRICITY), entries)
    assert history.consumption == {entries[4].entry_id: pytest.approx(20)}
    assert [value for _, value in history.consumption_trend] == [
        pytest.approx(22),
        pytest.approx(258 / 1200 * 100),
        pytest.approx(278 / 1300 * 100),
    ]
