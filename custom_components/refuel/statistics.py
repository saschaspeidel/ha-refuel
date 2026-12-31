"""Calculate the figures of a vehicle from its log entries.

Author: Sascha Speidel
Created: 2026-12-31
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date

from .models import EnergyType, EntryType, LogEntry, Vehicle

# The recent consumption covers at least this distance in kilometres. A single
# fill says little, above all for electric cars that are rarely charged to 100 %.
RECENT_DISTANCE = 1000


@dataclass(frozen=True, kw_only=True, slots=True)
class VehicleStatistics:
    """Figures of one vehicle. None means that there is not enough data."""

    odometer: float | None
    distance: float | None
    quantity: float
    energy_cost: float
    car_wash_cost: float
    tyre_change_cost: float
    cost_per_km: float | None
    last_price: float | None
    last_fill: date | None
    average_consumption: float | None
    recent_consumption: float | None
    last_consumption: float | None


@dataclass(kw_only=True, slots=True)
class MonthFigures:
    """Sums of one calendar month."""

    distance: float = 0
    quantity: float = 0
    energy_cost: float = 0
    # Part of the energy costs that belongs to the distance.
    distance_cost: float = 0
    # Part of the quantity that belongs to the distance.
    distance_quantity: float = 0
    car_wash_cost: float = 0
    tyre_change_cost: float = 0


@dataclass(frozen=True, kw_only=True, slots=True)
class VehicleHistory:
    """Development of the figures of one vehicle over time."""

    # By month in the format YYYY-MM. Months without entries are missing.
    months: dict[str, MonthFigures]
    # Consumption since the previous fill, by entry ID.
    consumption: dict[str, float]
    # Consumption by date that is suitable for a chart.
    consumption_trend: list[tuple[date, float]]


@dataclass(frozen=True, slots=True)
class _Anchor:
    """A point at which both the odometer and the energy on board are known."""

    entry: LogEntry
    odometer: float
    # Quantity filled since the start of the log, including this entry.
    filled: float
    # Quantity that was missing in the tank or battery after this entry.
    missing: float


def calculate_statistics(
    vehicle: Vehicle, entries: Iterable[LogEntry]
) -> VehicleStatistics:
    """Calculate all figures of a vehicle."""
    costs = dict.fromkeys(EntryType, 0.0)
    entries = list(entries)
    for entry in entries:
        costs[entry.entry_type] += entry.cost
    fills = _sort_fills(entries)

    odometer = fills[-1][0] if fills else None
    distance: float | None = None
    distance_cost = costs[EntryType.ENERGY]
    if odometer is not None:
        if (start := vehicle.initial_odometer) is None:
            # Without a start value the distance begins at the first fill, whose
            # energy was used up to replace what had been driven before.
            start = fills[0][0]
            distance_cost -= fills[0][1].cost
        distance = max(odometer - start, 0)

    anchors = _find_anchors(vehicle, [entry for _, entry in fills])
    last_fill = fills[-1][1] if fills else None
    return VehicleStatistics(
        odometer=odometer,
        distance=distance,
        quantity=round(sum(entry.quantity or 0 for _, entry in fills), 3),
        energy_cost=round(costs[EntryType.ENERGY], 2),
        car_wash_cost=round(costs[EntryType.CAR_WASH], 2),
        tyre_change_cost=round(costs[EntryType.TYRE_CHANGE], 2),
        cost_per_km=distance_cost / distance if distance else None,
        last_price=last_fill.unit_price if last_fill else None,
        last_fill=last_fill.date if last_fill else None,
        average_consumption=_consumption_since(anchors, None),
        recent_consumption=_consumption_since(anchors, RECENT_DISTANCE),
        last_consumption=_consumption_since(anchors, 0),
    )


def calculate_history(vehicle: Vehicle, entries: Iterable[LogEntry]) -> VehicleHistory:
    """Calculate how the figures of a vehicle developed."""
    entries = list(entries)
    fills = _sort_fills(entries)
    anchors = _find_anchors(vehicle, [entry for _, entry in fills])
    history = VehicleHistory(
        months=_calculate_months(vehicle, entries, fills),
        consumption={},
        consumption_trend=[],
    )
    for index, anchor in enumerate(anchors):
        known = anchors[: index + 1]
        consumption = _consumption_since(known, 0)
        chart_value = consumption
        if vehicle.energy_type is EnergyType.ELECTRICITY:
            # Apps mark every charge as full, although the battery rarely is. So a
            # single charge only counts if the level was recorded both times, and
            # the chart shows averages over a longer distance.
            levels = (anchor.entry.level_after, _find_start(known, 0).entry.level_after)
            if None in levels:
                consumption = None
            chart_value = None
            if anchor.odometer - anchors[0].odometer >= RECENT_DISTANCE:
                chart_value = _consumption_since(known, RECENT_DISTANCE)
        if consumption is not None:
            history.consumption[anchor.entry.entry_id] = consumption
        if chart_value is not None:
            history.consumption_trend.append((anchor.entry.date, chart_value))
    return history


def _calculate_months(
    vehicle: Vehicle,
    entries: Iterable[LogEntry],
    fills: Iterable[tuple[float, LogEntry]],
) -> dict[str, MonthFigures]:
    """Return the sums of all months that have entries."""
    months: defaultdict[str, MonthFigures] = defaultdict(MonthFigures)
    for entry in entries:
        month = months[f"{entry.date:%Y-%m}"]
        match entry.entry_type:
            case EntryType.ENERGY:
                month.energy_cost += entry.cost
                month.quantity += entry.quantity or 0
            case EntryType.CAR_WASH:
                month.car_wash_cost += entry.cost
            case EntryType.TYRE_CHANGE:
                month.tyre_change_cost += entry.cost

    # The whole distance since the previous fill counts for the month of the fill.
    previous = vehicle.initial_odometer
    for odometer, entry in fills:
        if previous is not None:
            month = months[f"{entry.date:%Y-%m}"]
            month.distance += max(odometer - previous, 0)
            month.distance_cost += entry.cost
            month.distance_quantity += entry.quantity or 0
        previous = max(odometer, previous or 0)
    return dict(sorted(months.items()))


def _sort_fills(entries: Iterable[LogEntry]) -> list[tuple[float, LogEntry]]:
    """Return all fills with their odometer reading in the order they happened.

    Entries of the same day can be in any order, the odometer cannot.
    """
    return sorted(
        (
            (entry.odometer, entry)
            for entry in entries
            if entry.entry_type is EntryType.ENERGY and entry.odometer is not None
        ),
        key=lambda fill: (fill[0], fill[1].date),
    )


def _find_anchors(vehicle: Vehicle, fills: Sequence[LogEntry]) -> list[_Anchor]:
    """Return all fills after which the energy on board is known.

    A full tank always works. Any other level needs the capacity to be turned
    into a quantity.
    """
    anchors: list[_Anchor] = []
    filled = 0.0
    for entry in fills:
        filled += entry.quantity or 0
        level = entry.known_level
        if level is None or entry.odometer is None:
            continue
        if level == 100:
            missing = 0.0
        elif vehicle.capacity is not None:
            missing = (100 - level) / 100 * vehicle.capacity
        else:
            continue
        anchors.append(_Anchor(entry, entry.odometer, filled, missing))
    return anchors


def _find_start(anchors: Sequence[_Anchor], min_distance: float | None) -> _Anchor:
    """Return the start of the period that ends at the last anchor.

    This is the latest anchor that is more than zero and at least min_distance
    kilometres back, or the first anchor if there is none or if min_distance is
    None.
    """
    if min_distance is not None:
        for anchor in reversed(anchors):
            distance = anchors[-1].odometer - anchor.odometer
            if distance > 0 and distance >= min_distance:
                return anchor
    return anchors[0]


def _consumption_since(
    anchors: Sequence[_Anchor], min_distance: float | None
) -> float | None:
    """Return the consumption per 100 km from _find_start up to the last anchor."""
    if not anchors:
        return None
    end = anchors[-1]
    start = _find_start(anchors, min_distance)
    if (distance := end.odometer - start.odometer) <= 0:
        return None
    # What was filled in between, plus what the level dropped by.
    used = end.filled - start.filled + end.missing - start.missing
    # A negative value can only come from wrong levels, so show nothing instead.
    return used / distance * 100 if used >= 0 else None
