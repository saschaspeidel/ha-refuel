"""Compare the driven distance with the mileage limit of a vehicle.

Author: Sascha Speidel
Created: 2026-12-31
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from .models import MileageLimit

# Before that a single trip would change the forecast too much.
MIN_FORECAST_DAYS = 30
DAYS_PER_MONTH = 365.25 / 12


@dataclass(frozen=True, kw_only=True, slots=True)
class MileageStatus:
    """How a vehicle does compared to its mileage limit, all in kilometres."""

    # Day of the odometer reading that the figures are based on.
    date: date
    driven: float
    # What an even distribution over the contract allows up to that day.
    planned: float
    # Expected distance at the end if it goes on like this.
    forecast: float | None
    # What is left per month until the end.
    monthly_left: float | None


def calculate_mileage(
    limit: MileageLimit, odometer: float, day: date
) -> MileageStatus | None:
    """Return the status at an odometer reading, or None if it is too old."""
    if day < limit.start:
        return None
    total_days = (limit.end - limit.start).days
    days = min((day - limit.start).days, total_days)
    driven = max(odometer - limit.odometer, 0)
    days_left = total_days - days
    return MileageStatus(
        date=day,
        driven=driven,
        planned=limit.distance * days / total_days,
        forecast=(
            driven / days * total_days
            if days >= MIN_FORECAST_DAYS or not days_left
            else None
        ),
        monthly_left=(
            max(limit.distance - driven, 0) / max(days_left / DAYS_PER_MONTH, 1)
            if days_left
            else None
        ),
    )
