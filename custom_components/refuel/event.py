"""Events of the Refuel integration, as triggers for automations.

Author: Sascha Speidel
Created: 2026-12-31
"""

from __future__ import annotations

from typing import override

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN, SIGNAL_SUGGESTED
from .coordinator import RefuelConfigEntry
from .models import Suggestion, Vehicle

# The entities only wait for signals.
PARALLEL_UPDATES = 0

EVENT_SUGGESTED = "suggested"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RefuelConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up an event entity for every vehicle that gets suggestions."""
    for vehicle in entry.runtime_data.vehicles.values():
        if not vehicle.archived:
            async_add_entities(
                [SuggestionEvent(vehicle)], config_subentry_id=vehicle.vehicle_id
            )


class SuggestionEvent(EventEntity):
    """Tells that there is a new charge or fill to confirm."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_event_types = [EVENT_SUGGESTED]  # noqa: RUF012

    def __init__(self, vehicle: Vehicle) -> None:
        """Initialize the entity."""
        self._vehicle_id = vehicle.vehicle_id
        key = "charge_suggestion" if vehicle.can_charge else "fill_suggestion"
        self._attr_translation_key = key
        self._attr_unique_id = f"{vehicle.vehicle_id}_{key}"
        # The device itself is created during the setup of the config entry.
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, vehicle.vehicle_id)})

    @override
    async def async_added_to_hass(self) -> None:
        """Wait for suggestions."""
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, SIGNAL_SUGGESTED, self._async_handle_suggestion
            )
        )

    @callback
    def _async_handle_suggestion(self, suggestion: Suggestion) -> None:
        """Pass on a suggestion for this vehicle."""
        if suggestion.vehicle_id == self._vehicle_id:
            self._trigger_event(EVENT_SUGGESTED, suggestion.as_dict())
            self.async_write_ha_state()
