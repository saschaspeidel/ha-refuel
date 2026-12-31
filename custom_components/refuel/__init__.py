"""The Refuel integration: a fuel and charging log for vehicles.

Author: Sascha Speidel
Created: 2026-12-31
"""

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import (
    config_validation as cv,
    device_registry as dr,
    entity_registry as er,
)
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.typing import ConfigType

from .charging import ChargeTracker
from .const import DOMAIN, SIGNAL_UPDATED
from .coordinator import (
    RefuelConfigEntry,
    RefuelCoordinator,
    get_charging_store,
    get_picture_store,
    get_reminder_store,
    get_store,
)
from .export import async_setup_export
from .linked_entities import async_check_linked_entities
from .panel import async_register_panel, async_remove_panel, async_setup_panel
from .refuelling import StationTracker
from .reminders import async_track_reminders
from .suggest import async_setup_suggest
from .suggestion_messages import SuggestionNotifier
from .websocket import async_setup_websocket

PLATFORMS = [Platform.EVENT, Platform.SENSOR]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up what does not depend on the config entry."""
    async_setup_export(hass)
    async_setup_suggest(hass)
    async_setup_websocket(hass)
    await async_setup_panel(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: RefuelConfigEntry) -> bool:
    """Set up Refuel from a config entry."""
    coordinator = RefuelCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    # Only from here on, because the listener writes the log that was just loaded.
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))

    _async_update_devices(hass, entry)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await async_register_panel(hass)

    @callback
    def async_send_update() -> None:
        """Tell open pages about the current log."""
        async_dispatcher_send(hass, SIGNAL_UPDATED, coordinator)

    entry.async_on_unload(coordinator.async_add_listener(async_send_update))
    async_send_update()

    if any(vehicle.has_notifications for vehicle in coordinator.vehicles.values()):
        entry.async_on_unload(SuggestionNotifier(coordinator).async_start())
    # After the event entities exist, because a charge can have ended meanwhile.
    for vehicle in coordinator.vehicles.values():
        if vehicle.can_charge and vehicle.charging_entity:
            entry.async_on_unload(ChargeTracker(coordinator, vehicle).async_start())
    if coordinator.stations:
        entry.async_on_unload(StationTracker(coordinator).async_start())
    entry.async_on_unload(async_track_reminders(coordinator))
    async_check_linked_entities(hass, entry)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: RefuelConfigEntry) -> bool:
    """Unload a config entry."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    # Every change of a vehicle reloads the config entry. The page stays registered
    # meanwhile, otherwise it would close while somebody is using it.
    if unloaded and entry.disabled_by:
        async_remove_panel(hass)
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: RefuelConfigEntry) -> None:
    """Delete all data together with the config entry."""
    async_remove_panel(hass)
    await get_store(hass).async_remove()
    await get_picture_store(hass).async_remove()
    await get_charging_store(hass).async_remove()
    await get_reminder_store(hass).async_remove()


async def _async_update_listener(hass: HomeAssistant, entry: RefuelConfigEntry) -> None:
    """Apply added, changed and removed vehicles."""
    await entry.runtime_data.async_purge_removed_vehicles()
    hass.config_entries.async_schedule_reload(entry.entry_id)


@callback
def _async_update_devices(hass: HomeAssistant, entry: RefuelConfigEntry) -> None:
    """Create a device per vehicle and remove entities that are not used any more.

    An archived vehicle keeps its device, so that it can still be exported. If a
    vehicle changes between fuel and electricity, it gets another kind of suggestions.
    """
    device_registry = dr.async_get(hass)
    entity_registry = er.async_get(hass)
    vehicles = entry.runtime_data.vehicles
    for vehicle in vehicles.values():
        device_registry.async_get_or_create(
            config_entry_id=entry.entry_id,
            config_subentry_id=vehicle.vehicle_id,
            identifiers={(DOMAIN, vehicle.vehicle_id)},
            name=vehicle.name,
        )
    for entity in er.async_entries_for_config_entry(entity_registry, entry.entry_id):
        owner = vehicles.get(entity.config_subentry_id or "")
        if owner is not None and (
            owner.archived
            or (
                entity.domain == Platform.EVENT
                and entity.unique_id != f"{owner.vehicle_id}_{owner.suggestion_key}"
            )
        ):
            entity_registry.async_remove(entity.entity_id)
