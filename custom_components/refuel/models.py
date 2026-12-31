"""Data model of the Refuel integration.

Author: Sascha Speidel
Created: 2026-12-31
"""

from __future__ import annotations

import calendar
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field, replace
import datetime as dt
from enum import StrEnum
from typing import Any, Self

from homeassistant.config_entries import ConfigSubentry
from homeassistant.const import CONF_NAME
from homeassistant.util.ulid import ulid_now

from .const import (
    CONF_ARCHIVED,
    CONF_CAPACITY,
    CONF_CHARGING_ENTITY,
    CONF_DIESEL_PRICE_ENTITY,
    CONF_ENERGY_TYPE,
    CONF_IMPORT_NAME,
    CONF_INITIAL_ODOMETER,
    CONF_LEVEL_ENTITY,
    CONF_LICENSE_PLATE,
    CONF_LIMIT_DISTANCE,
    CONF_LIMIT_END,
    CONF_LIMIT_ODOMETER,
    CONF_LIMIT_START,
    CONF_LOCATION_ENTITY,
    CONF_NOTIFY_ENTITIES,
    CONF_NOTIFY_HOME_ASSISTANT,
    CONF_NOTIFY_USERS,
    CONF_ODOMETER_ENTITY,
    CONF_PETROL_PRICE_ENTITY,
    CONF_USERS,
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


class ReminderStatus(StrEnum):
    """How close a reminder is."""

    OK = "ok"
    SOON = "soon"
    DUE = "due"


@dataclass(frozen=True, kw_only=True, slots=True)
class MileageLimit:
    """The distance that a contract, for example a lease, allows."""

    start: dt.date
    end: dt.date
    # Odometer reading at the start of the contract.
    odometer: float
    # Kilometres for the whole contract.
    distance: float

    @classmethod
    def from_data(cls, data: Mapping[str, Any]) -> Self | None:
        """Create the limit from the data of a vehicle, if it has one."""
        if CONF_LIMIT_DISTANCE not in data:
            return None
        return cls(
            start=dt.date.fromisoformat(data[CONF_LIMIT_START]),
            end=dt.date.fromisoformat(data[CONF_LIMIT_END]),
            odometer=data[CONF_LIMIT_ODOMETER],
            distance=data[CONF_LIMIT_DISTANCE],
        )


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
    # IDs of the Home Assistant users who drive it. The page lists it first for them,
    # and their location tells when it was refuelled.
    users: tuple[str, ...] = ()
    # Entities of the car, used to notice when it was charged.
    charging_entity: str | None = None
    level_entity: str | None = None
    odometer_entity: str | None = None
    location_entity: str | None = None
    mileage_limit: MileageLimit | None = None
    # Who gets messages about new suggestions: users on their phones, notify
    # entities, and everybody in Home Assistant.
    notify_users: tuple[str, ...] = ()
    notify_entities: tuple[str, ...] = ()
    notify_home_assistant: bool = False

    @property
    def can_charge(self) -> bool:
        """Return if charges can be suggested for this vehicle."""
        return self.energy_type is EnergyType.ELECTRICITY and not self.archived

    @property
    def suggestion_key(self) -> str:
        """Return what kind of suggestions this vehicle gets."""
        if self.energy_type is EnergyType.ELECTRICITY:
            return "charge_suggestion"
        return "fill_suggestion"

    @property
    def has_notifications(self) -> bool:
        """Return if anybody gets messages about new suggestions."""
        return bool(
            self.notify_users or self.notify_entities or self.notify_home_assistant
        )

    @property
    def can_refuel(self) -> bool:
        """Return if stops at stations can be suggested for this vehicle."""
        return self.energy_type is not EnergyType.ELECTRICITY and not self.archived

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
            users=tuple(data.get(CONF_USERS, ())),
            charging_entity=data.get(CONF_CHARGING_ENTITY),
            level_entity=data.get(CONF_LEVEL_ENTITY),
            odometer_entity=data.get(CONF_ODOMETER_ENTITY),
            location_entity=data.get(CONF_LOCATION_ENTITY),
            mileage_limit=MileageLimit.from_data(data),
            notify_users=tuple(data.get(CONF_NOTIFY_USERS, ())),
            notify_entities=tuple(data.get(CONF_NOTIFY_ENTITIES, ())),
            notify_home_assistant=data.get(CONF_NOTIFY_HOME_ASSISTANT, False),
        )


@dataclass(frozen=True, kw_only=True, slots=True)
class Station:
    """A zone with a filling station, as configured in its config subentry."""

    station_id: str
    name: str
    # Sensors with the current price, by what they are the price of.
    price_entities: Mapping[EnergyType, str]

    @classmethod
    def from_subentry(cls, subentry: ConfigSubentry) -> Self:
        """Create a station from its config subentry."""
        return cls(
            station_id=subentry.subentry_id,
            name=subentry.title,
            price_entities={
                energy_type: subentry.data[key]
                for energy_type, key in (
                    (EnergyType.PETROL, CONF_PETROL_PRICE_ENTITY),
                    (EnergyType.DIESEL, CONF_DIESEL_PRICE_ENTITY),
                )
                if key in subentry.data
            },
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
    # True if an electric car was charged at home, None if that is not known.
    is_home: bool | None = None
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
            "is_home": self.is_home,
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


@dataclass(frozen=True, kw_only=True, slots=True)
class Suggestion:
    """A charge or fill that is not in the log before a person has confirmed it."""

    vehicle_id: str
    start: dt.datetime
    end: dt.datetime
    odometer: float | None = None
    quantity: float | None = None
    # True if the quantity was calculated from the battery level.
    is_estimated: bool = False
    unit_price: float | None = None
    level_before: float | None = None
    level_after: float | None = None
    comment: str | None = None
    # The same for all vehicles that may have been refuelled at one stop.
    stop_id: str | None = None
    suggestion_id: str = field(default_factory=ulid_now)

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON serialisable representation."""
        return {
            **asdict(self),
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        """Create a suggestion from its stored representation."""
        return cls(
            **{
                **data,
                "start": dt.datetime.fromisoformat(data["start"]),
                "end": dt.datetime.fromisoformat(data["end"]),
            }
        )


@dataclass(kw_only=True, slots=True)
class ChargeSession:
    """A charge that is still running, or has just ended."""

    start: dt.datetime
    level_before: float | None = None
    # The highest level so far, None before the level has risen.
    level_after: float | None = None
    # Odometer and price where the car was when the level rose last.
    odometer: float | None = None
    unit_price: float | None = None

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON serialisable representation."""
        return {**asdict(self), "start": self.start.isoformat()}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        """Create a session from its stored representation."""
        return cls(**{**data, "start": dt.datetime.fromisoformat(data["start"])})


@dataclass(frozen=True, kw_only=True, slots=True)
class Reminder:
    """Something that has to be done at a date or an odometer reading.

    With both of them it is due at whatever comes first.
    """

    vehicle_id: str
    name: str
    due_date: dt.date | None = None
    due_odometer: float | None = None
    # When it is due again after it was done. Without them it is only due once.
    interval_months: int | None = None
    interval_distance: float | None = None
    # How long before it is due it is announced.
    notice_days: int = 0
    notice_distance: float = 0
    # IDs of the Home Assistant users who get a message.
    recipients: tuple[str, ...] = ()
    # The last status that the recipients were told about.
    notified: ReminderStatus = ReminderStatus.OK
    reminder_id: str = field(default_factory=ulid_now)

    def get_status(self, today: dt.date, odometer: float | None) -> ReminderStatus:
        """Return the status. An unknown odometer reading does not count."""
        days = None if self.due_date is None else (self.due_date - today).days
        distance = (
            None
            if self.due_odometer is None or odometer is None
            else self.due_odometer - odometer
        )
        if (days is not None and days <= 0) or (distance is not None and distance <= 0):
            return ReminderStatus.DUE
        if (days is not None and days <= self.notice_days) or (
            distance is not None and distance <= self.notice_distance
        ):
            return ReminderStatus.SOON
        return ReminderStatus.OK

    def get_next(self, today: dt.date, odometer: float | None) -> Self | None:
        """Return the reminder for the next time after it was done today."""
        due_date = due_odometer = None
        if self.interval_months is not None:
            due_date = _add_months(today, self.interval_months)
        if self.interval_distance is not None:
            if odometer is None:
                odometer = self.due_odometer or 0
            due_odometer = odometer + self.interval_distance
        if due_date is None and due_odometer is None:
            return None
        return replace(
            self,
            due_date=due_date,
            due_odometer=due_odometer,
            notified=ReminderStatus.OK,
        )

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON serialisable representation."""
        return {
            **asdict(self),
            "due_date": self.due_date and self.due_date.isoformat(),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        """Create a reminder from its stored representation."""
        due_date = data["due_date"]
        return cls(
            **{
                **data,
                "due_date": due_date and dt.date.fromisoformat(due_date),
                "recipients": tuple(data["recipients"]),
                "notified": ReminderStatus(data["notified"]),
            }
        )


def _add_months(day: dt.date, months: int) -> dt.date:
    """Return the same day some months later, or the last day of a shorter month."""
    years, month = divmod(day.month - 1 + months, 12)
    year = day.year + years
    last_day = calendar.monthrange(year, month + 1)[1]
    return dt.date(year, month + 1, min(day.day, last_day))
