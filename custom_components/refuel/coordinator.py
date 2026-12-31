"""Coordinator that owns the log entries of all vehicles.

Author: Sascha Speidel
Created: 2026-12-31
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from typing import Any, override

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .const import (
    DOMAIN,
    LOGGER,
    STORAGE_KEY,
    STORAGE_KEY_PICTURES,
    STORAGE_VERSION,
    SUBENTRY_TYPE_VEHICLE,
)
from .models import LogEntry, Vehicle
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


@callback
def async_get_coordinator(hass: HomeAssistant) -> RefuelCoordinator | None:
    """Return the coordinator if the integration is running."""
    entries: list[RefuelConfigEntry] = hass.config_entries.async_loaded_entries(DOMAIN)
    return entries[0].runtime_data if entries else None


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
        self.entries: list[LogEntry] = []
        # JPEG files as base64 by vehicle ID.
        self.pictures: dict[str, str] = {}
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
        await self._picture_store.async_save(pictures)
        self.async_update_listeners()

    async def async_purge_removed_vehicles(self) -> None:
        """Delete log and picture of vehicles that were removed since the setup."""
        removed = self.vehicles.keys() - self.config_entry.subentries.keys()
        if removed:
            await self._async_replace_entries(
                [entry for entry in self.entries if entry.vehicle_id not in removed]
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
        await self._store.async_save(
            {"entries": [entry.as_dict() for entry in entries]}
        )
        self.async_set_updated_data(self._calculate())
