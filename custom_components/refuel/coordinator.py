"""Coordinator that owns the log entries of all vehicles.

Author: Sascha Speidel
Created: 2026-12-31
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import replace
from datetime import date, datetime
from typing import Any, override

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_ZONE
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .const import (
    CONF_PRICE,
    DOMAIN,
    LOGGER,
    SIGNAL_SUGGESTED,
    STORAGE_KEY,
    STORAGE_KEY_CHARGING,
    STORAGE_KEY_PICTURES,
    STORAGE_KEY_REMINDERS,
    STORAGE_VERSION,
    SUBENTRY_TYPE_STATION,
    SUBENTRY_TYPE_VEHICLE,
    SUBENTRY_TYPE_ZONE_PRICE,
)
from .entity_states import parse_number
from .models import (
    ChargeSession,
    EntryType,
    LogEntry,
    Reminder,
    Station,
    Suggestion,
    Vehicle,
)
from .statistics import VehicleStatistics, calculate_statistics

type RefuelConfigEntry = ConfigEntry[RefuelCoordinator]
type RefuelStore = Store[dict[str, list[dict[str, Any]]]]


def get_store(hass: HomeAssistant) -> RefuelStore:
    """Return the store that holds the log entries."""
    return Store(hass, STORAGE_VERSION, STORAGE_KEY)


def get_picture_store(hass: HomeAssistant) -> Store[dict[str, str]]:
    """Return the store that holds the pictures by vehicle ID.

    They have a file of their own, so that saving the log does not write them again.
    """
    return Store(hass, STORAGE_VERSION, STORAGE_KEY_PICTURES)


def get_charging_store(hass: HomeAssistant) -> Store[dict[str, Any]]:
    """Return the store that holds the suggestions and the running charges."""
    return Store(hass, STORAGE_VERSION, STORAGE_KEY_CHARGING)


def get_reminder_store(hass: HomeAssistant) -> Store[dict[str, Any]]:
    """Return the store that holds the reminders."""
    return Store(hass, STORAGE_VERSION, STORAGE_KEY_REMINDERS)


@callback
def async_get_coordinator(hass: HomeAssistant) -> RefuelCoordinator | None:
    """Return the coordinator if the integration is running."""
    entries: list[RefuelConfigEntry] = hass.config_entries.async_loaded_entries(DOMAIN)
    return entries[0].runtime_data if entries else None


@callback
def async_require_coordinator(hass: HomeAssistant) -> RefuelCoordinator:
    """Return the coordinator for an action, which fails if there is none."""
    if (coordinator := async_get_coordinator(hass)) is None:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="not_loaded"
        )
    return coordinator


class RefuelCoordinator(DataUpdateCoordinator[dict[str, VehicleStatistics]]):
    """Keep the log entries and provide the figures per vehicle.

    There is nothing to poll. The data changes only through the methods here.
    """

    config_entry: RefuelConfigEntry

    def __init__(self, hass: HomeAssistant, config_entry: RefuelConfigEntry) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass, LOGGER, config_entry=config_entry, name=DOMAIN, update_interval=None
        )
        self._store = get_store(hass)
        self._picture_store = get_picture_store(hass)
        self._charging_store = get_charging_store(hass)
        self._reminder_store = get_reminder_store(hass)
        self.entries: list[LogEntry] = []
        # JPEG files as base64 by vehicle ID.
        self.pictures: dict[str, str] = {}
        self.suggestions: list[Suggestion] = []
        self.reminders: list[Reminder] = []
        # Running charges by vehicle ID.
        self.sessions: dict[str, ChargeSession] = {}
        # Prices by the entity ID of the zone.
        self.zone_prices: dict[str, float] = {
            subentry.data[CONF_ZONE]: subentry.data[CONF_PRICE]
            for subentry in config_entry.subentries.values()
            if subentry.subentry_type == SUBENTRY_TYPE_ZONE_PRICE
        }
        # Stations by the entity ID of the zone.
        self.stations: dict[str, Station] = {
            subentry.data[CONF_ZONE]: Station.from_subentry(subentry)
            for subentry in config_entry.subentries.values()
            if subentry.subentry_type == SUBENTRY_TYPE_STATION
        }
        # Vehicles as they were when the config entry was set up. The config
        # entry is reloaded whenever they change.
        self.vehicles = {
            subentry.subentry_id: Vehicle.from_subentry(subentry)
            for subentry in config_entry.subentries.values()
            if subentry.subentry_type == SUBENTRY_TYPE_VEHICLE
        }

    @override
    async def _async_setup(self) -> None:
        """Load the log entries."""
        if stored := await self._store.async_load():
            self.entries = [LogEntry.from_dict(entry) for entry in stored["entries"]]
        self.pictures = await self._picture_store.async_load() or {}
        if charging := await self._charging_store.async_load():
            self.suggestions = [
                Suggestion.from_dict(item) for item in charging["suggestions"]
            ]
            self.sessions = {
                vehicle_id: ChargeSession.from_dict(session)
                for vehicle_id, session in charging["sessions"].items()
            }
        if reminders := await self._reminder_store.async_load():
            self.reminders = [
                Reminder.from_dict(item)
                for item in reminders["reminders"]
                # A vehicle can be deleted while the integration is disabled.
                if item["vehicle_id"] in self.vehicles
            ]

    @override
    async def _async_update_data(self) -> dict[str, VehicleStatistics]:
        """Calculate the figures of all vehicles."""
        return self._calculate()

    def _calculate(self) -> dict[str, VehicleStatistics]:
        """Calculate the figures of all vehicles."""
        entries = self.entries_by_vehicle()
        return {
            vehicle_id: calculate_statistics(vehicle, entries[vehicle_id])
            for vehicle_id, vehicle in self.vehicles.items()
        }

    def entries_by_vehicle(self) -> dict[str, list[LogEntry]]:
        """Return the log entries of every vehicle."""
        entries: dict[str, list[LogEntry]] = {
            vehicle_id: [] for vehicle_id in self.vehicles
        }
        for entry in self.entries:
            if entry.vehicle_id in entries:
                entries[entry.vehicle_id].append(entry)
        return entries

    @callback
    def async_get_vehicle_id(self, device_id: str) -> str:
        """Return the vehicle of a device, for an action."""
        device = dr.async_get(self.hass).async_get(device_id)
        vehicle_id = device.config_subentry_id if device else None
        if vehicle_id is None or vehicle_id not in self.vehicles:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="unknown_vehicle",
                translation_placeholders={"device_id": device_id},
            )
        return vehicle_id

    @callback
    def async_get_reading(self, vehicle_id: str) -> tuple[float, date] | None:
        """Return the highest known odometer reading and its latest day.

        It comes from the log, or from the car if that is linked.
        """
        readings = [
            (entry.odometer, entry.date)
            for entry in self.entries
            if entry.vehicle_id == vehicle_id and entry.odometer is not None
        ]
        entity_id = self.vehicles[vehicle_id].odometer_entity
        if (
            entity_id is not None
            and (state := self.hass.states.get(entity_id)) is not None
            and (odometer := parse_number(state)) is not None
        ):
            readings.append((odometer, dt_util.now().date()))
        return max(readings, default=None)

    @callback
    def async_get_odometer(self, vehicle_id: str) -> float | None:
        """Return the highest known odometer reading."""
        reading = self.async_get_reading(vehicle_id)
        return reading[0] if reading else None

    def without_known(self, candidates: Iterable[LogEntry]) -> list[LogEntry]:
        """Return the candidates that are not in the log yet.

        Two identical events can be real, so they are counted: a candidate is
        known only as often as the log already contains it.
        """
        known = Counter((entry.vehicle_id, entry.identity) for entry in self.entries)
        new: list[LogEntry] = []
        for candidate in candidates:
            key = (candidate.vehicle_id, candidate.identity)
            if known[key]:
                known[key] -= 1
            else:
                new.append(candidate)
        return new

    async def async_add_entries(self, entries: Iterable[LogEntry]) -> None:
        """Add entries to the log."""
        await self._async_replace_entries([*self.entries, *entries])

    async def async_update_entry(self, changed: LogEntry) -> None:
        """Replace the entry that has the same ID."""
        await self._async_replace_entries(
            [
                changed if entry.entry_id == changed.entry_id else entry
                for entry in self.entries
            ]
        )

    async def async_assign_places(self, places: Mapping[str, bool]) -> None:
        """Set by entry ID if charges were at home. Other entries stay as they are."""
        await self._async_replace_entries(
            [
                replace(entry, is_home=places[entry.entry_id])
                if entry.entry_id in places and entry.entry_type is EntryType.ENERGY
                else entry
                for entry in self.entries
            ]
        )

    async def async_delete_entry(self, entry_id: str) -> None:
        """Delete an entry from the log."""
        await self._async_replace_entries(
            [entry for entry in self.entries if entry.entry_id != entry_id]
        )

    async def async_set_picture(self, vehicle_id: str, picture: str | None) -> None:
        """Save the picture of a vehicle, or delete it."""
        pictures = {**self.pictures}
        pictures.pop(vehicle_id, None)
        if picture is not None:
            pictures[vehicle_id] = picture
        await self._async_replace_pictures(pictures)

    async def _async_replace_pictures(self, pictures: dict[str, str]) -> None:
        """Save the pictures and update open pages."""
        self.pictures = pictures
        await self._async_save(self._picture_store, pictures)
        self.async_update_listeners()

    def find_overlapping_suggestion(
        self, vehicle_id: str, start: datetime, end: datetime
    ) -> Suggestion | None:
        """Return the suggestion for a charge of the same vehicle at that time."""
        for suggestion in self.suggestions:
            if (
                suggestion.vehicle_id == vehicle_id
                and suggestion.start <= end
                and suggestion.end >= start
            ):
                return suggestion
        return None

    async def async_add_suggestion(self, suggestion: Suggestion) -> None:
        """Add a suggestion and tell automations about it."""
        self.suggestions = [*self.suggestions, suggestion]
        await self.async_save_charging()
        async_dispatcher_send(self.hass, SIGNAL_SUGGESTED, suggestion)

    async def async_update_suggestion(self, changed: Suggestion) -> None:
        """Replace the suggestion that has the same ID."""
        self.suggestions = [
            changed if item.suggestion_id == changed.suggestion_id else item
            for item in self.suggestions
        ]
        await self.async_save_charging()

    async def async_delete_suggestion(self, suggestion_id: str) -> None:
        """Delete a suggestion that was dismissed."""
        self.suggestions = [
            item for item in self.suggestions if item.suggestion_id != suggestion_id
        ]
        await self.async_save_charging()

    async def async_confirm_suggestion(self, suggestion_id: str) -> None:
        """Delete a suggestion that is in the log now.

        Then the other vehicles were not refuelled at this stop.
        """
        stop_id = next(
            (
                item.stop_id
                for item in self.suggestions
                if item.suggestion_id == suggestion_id
            ),
            None,
        )
        self.suggestions = [
            item
            for item in self.suggestions
            if item.suggestion_id != suggestion_id
            and (stop_id is None or item.stop_id != stop_id)
        ]
        await self.async_save_charging()

    async def async_add_detected(self, detected: Suggestion) -> None:
        """Suggest a charge that the entities of the car have shown.

        An automation can have been faster. What it entered is more accurate than
        what the car tells, so only the gaps are filled.
        """
        existing = self.find_overlapping_suggestion(
            detected.vehicle_id, detected.start, detected.end
        )
        if existing is None:
            await self.async_add_suggestion(detected)
            return
        gaps = {
            name: getattr(detected, name)
            for name in ("odometer", "unit_price", "level_before", "level_after")
            if getattr(existing, name) is None
        }
        if existing.quantity is None:
            gaps |= {
                "quantity": detected.quantity,
                "is_estimated": detected.is_estimated,
            }
        await self.async_update_suggestion(
            replace(
                existing,
                **gaps,
                start=min(existing.start, detected.start),
                end=max(existing.end, detected.end),
            )
        )

    async def async_save_charging(self) -> None:
        """Save suggestions and running charges, and update open pages."""
        self.async_update_listeners()
        await self._async_save(
            self._charging_store,
            {
                "suggestions": [item.as_dict() for item in self.suggestions],
                "sessions": {
                    vehicle_id: session.as_dict()
                    for vehicle_id, session in self.sessions.items()
                },
            },
        )

    async def async_save_reminder(self, reminder: Reminder) -> None:
        """Add a reminder, or replace the one that has the same ID."""
        reminders = {item.reminder_id: item for item in self.reminders}
        reminders[reminder.reminder_id] = reminder
        await self._async_replace_reminders(list(reminders.values()))

    async def async_delete_reminder(self, reminder_id: str) -> None:
        """Delete a reminder."""
        await self._async_replace_reminders(
            [item for item in self.reminders if item.reminder_id != reminder_id]
        )

    async def _async_replace_reminders(self, reminders: list[Reminder]) -> None:
        """Save the reminders and update open pages."""
        self.reminders = reminders
        self.async_update_listeners()
        await self._async_save(
            self._reminder_store,
            {"reminders": [item.as_dict() for item in reminders]},
        )

    async def async_purge_removed_vehicles(self) -> None:
        """Delete all data of vehicles that were removed since the setup."""
        removed = self.vehicles.keys() - self.config_entry.subentries.keys()
        if removed:
            await self._async_replace_entries(
                [entry for entry in self.entries if entry.vehicle_id not in removed]
            )
            self.suggestions = [
                item for item in self.suggestions if item.vehicle_id not in removed
            ]
            for vehicle_id in removed:
                self.sessions.pop(vehicle_id, None)
            await self.async_save_charging()
            await self._async_replace_reminders(
                [item for item in self.reminders if item.vehicle_id not in removed]
            )
        if removed & self.pictures.keys():
            await self._async_replace_pictures(
                {
                    vehicle_id: picture
                    for vehicle_id, picture in self.pictures.items()
                    if vehicle_id not in removed
                }
            )

    async def _async_replace_entries(self, entries: list[LogEntry]) -> None:
        """Save the log and update the entities."""
        self.entries = entries
        await self._async_save(
            self._store, {"entries": [entry.as_dict() for entry in entries]}
        )
        self.async_set_updated_data(self._calculate())

    async def _async_save[DataT: Mapping[str, Any]](
        self, store: Store[DataT], data: DataT
    ) -> None:
        """Write a file as a task of the config entry.

        Unloading waits for these tasks. Otherwise a reload could read the old file,
        and the next change would overwrite what was saved here.
        """
        await self.config_entry.async_create_task(self.hass, store.async_save(data))
