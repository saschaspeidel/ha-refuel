"""Data model of the Refuel integration.

Author: Sascha Speidel
Created: 2026-12-31
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
import datetime as dt
from enum import StrEnum
from typing import Any, Self

from homeassistant.config_entries import ConfigSubentry
from homeassistant.const import CONF_NAME
from homeassistant.util.ulid import ulid_now

from .const import (
    CONF_ARCHIVED,
    CONF_CAPACITY,
    CONF_ENERGY_TYPE,
    CONF_IMPORT_NAME,
    CONF_INITIAL_ODOMETER,
    CONF_LICENSE_PLATE,
)


class EnergyType(StrEnum):
    """What a vehicle is filled with."""

    PETROL = "petrol"
    DIESEL = "diesel"
    LPG = "lpg"
    CNG = "cng"
    HYDROGEN = "hydrogen"
    ELECTRICITY = "electricity"


class EntryType(StrEnum):
    """Kind of a log entry."""

    ENERGY = "energy"
    CAR_WASH = "car_wash"
    TYRE_CHANGE = "tyre_change"


@dataclass(frozen=True, kw_only=True, slots=True)
class Vehicle:
    """A vehicle, as configured in its config subentry."""

    vehicle_id: str
    name: str
    energy_type: EnergyType
    license_plate: str | None = None
    # Tank size or usable battery size, in the unit of the energy type.
    capacity: float | None = None
    # Odometer reading at the start of the log, before the first entry.
    initial_odometer: float | None = None
    # Name of the vehicle in imported files, used to recognise it next time.
    import_name: str | None = None
    archived: bool = False

    @classmethod
    def from_subentry(cls, subentry: ConfigSubentry) -> Self:
        """Create a vehicle from its config subentry."""
        data = subentry.data
        return cls(
            vehicle_id=subentry.subentry_id,
            name=data[CONF_NAME],
            energy_type=EnergyType(data[CONF_ENERGY_TYPE]),
            license_plate=data.get(CONF_LICENSE_PLATE),
            capacity=data.get(CONF_CAPACITY),
            initial_odometer=data.get(CONF_INITIAL_ODOMETER),
            import_name=data.get(CONF_IMPORT_NAME),
            archived=data.get(CONF_ARCHIVED, False),
        )


@dataclass(frozen=True, kw_only=True, slots=True)
class LogEntry:
    """A single event in the log of a vehicle.

    Distances are in kilometres, quantities in the unit of the energy type and
    costs in the currency configured in Home Assistant.
    """

    vehicle_id: str
    entry_type: EntryType
    date: dt.date
    cost: float
    odometer: float | None = None
    quantity: float | None = None
    unit_price: float | None = None
    # True if the tank or battery was completely full afterwards.
    is_full: bool = False
    # Tank or battery level in percent afterwards. Takes precedence over is_full.
    level_after: float | None = None
    comment: str | None = None
    entry_id: str = field(default_factory=ulid_now)

    @property
    def known_level(self) -> float | None:
        """Return the level in percent after this entry, if it is known."""
        if self.level_after is not None:
            return self.level_after
        return 100.0 if self.is_full else None

    @property
    def identity(self) -> tuple[EntryType, dt.date, float | None]:
        """Return what makes two entries of a vehicle the same event.

        Cost and quantity are left out on purpose: an entry that was corrected
        after an import must not come back with the next import.
        """
        return (self.entry_type, self.date, self.odometer)

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON serialisable representation."""
        return {
            "entry_id": self.entry_id,
            "vehicle_id": self.vehicle_id,
            "entry_type": self.entry_type.value,
            "date": self.date.isoformat(),
            "cost": self.cost,
            "odometer": self.odometer,
            "quantity": self.quantity,
            "unit_price": self.unit_price,
            "is_full": self.is_full,
            "level_after": self.level_after,
            "comment": self.comment,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        """Create an entry from its stored representation."""
        return cls(
            **{
                **data,
                "entry_type": EntryType(data["entry_type"]),
                "date": dt.date.fromisoformat(data["date"]),
            }
        )
