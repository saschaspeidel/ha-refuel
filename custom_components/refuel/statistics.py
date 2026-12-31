"""Calculate the figures of a vehicle from its log entries.

Author: Sascha Speidel
Created: 2026-12-31
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date

from .models import EntryType, LogEntry, Vehicle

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


@dataclass(frozen=True, slots=True)
class _Anchor:
    """A point at which both the odometer and the energy on board are known."""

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
    fills: list[tuple[float, LogEntry]] = []
    for entry in entries:
        costs[entry.entry_type] += entry.cost
        if entry.entry_type is EntryType.ENERGY and entry.odometer is not None:
            fills.append((entry.odometer, entry))
    # Entries of the same day can be in any order, the odometer cannot.
    fills.sort(key=lambda fill: (fill[0], fill[1].date))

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
        anchors.append(_Anchor(entry.odometer, filled, missing))
    return anchors


def _consumption_since(
    anchors: Sequence[_Anchor], min_distance: float | None
) -> float | None:
    """Return the consumption per 100 km up to the last anchor.

    The period starts at the latest anchor that is more than zero and at least
    min_distance kilometres back, or at the first anchor if there is none or if
    min_distance is None.
    """
    if not anchors:
        return None
    end = anchors[-1]
    start = anchors[0]
    if min_distance is not None:
        for anchor in reversed(anchors):
            distance = end.odometer - anchor.odometer
            if distance > 0 and distance >= min_distance:
                start = anchor
                break
    if (distance := end.odometer - start.odometer) <= 0:
        return None
    # What was filled in between, plus what the level dropped by.
    used = end.filled - start.filled + end.missing - start.missing
    # A negative value can only come from wrong levels, so show nothing instead.
    return used / distance * 100 if used >= 0 else None
