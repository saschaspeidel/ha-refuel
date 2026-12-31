"""Tell in the repairs when a linked zone or sensor does not exist any more.

Author: Sascha Speidel
Created: 2026-12-31
"""

from __future__ import annotations

from homeassistant.config_entries import ConfigSubentry
from homeassistant.const import CONF_ZONE
from homeassistant.core import (
    CALLBACK_TYPE,
    Event,
    EventStateChangedData,
    HomeAssistant,
    callback,
)
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.start import async_at_started

from .const import (
    CONF_CHARGING_ENTITY,
    CONF_DIESEL_PRICE_ENTITY,
    CONF_LEVEL_ENTITY,
    CONF_LOCATION_ENTITY,
    CONF_NOTIFY_ENTITIES,
    CONF_ODOMETER_ENTITY,
    CONF_PETROL_PRICE_ENTITY,
    DOMAIN,
)
from .coordinator import RefuelConfigEntry

LINK_KEYS = (
    CONF_ZONE,
    CONF_CHARGING_ENTITY,
    CONF_LEVEL_ENTITY,
    CONF_ODOMETER_ENTITY,
    CONF_LOCATION_ENTITY,
    CONF_PETROL_PRICE_ENTITY,
    CONF_DIESEL_PRICE_ENTITY,
)


@callback
def async_check_linked_entities(hass: HomeAssistant, entry: RefuelConfigEntry) -> None:
    """Check the links as long as the config entry is loaded.

    Without them Refuel would silently stop to suggest or tell something.
    """
    vehicles = entry.runtime_data.vehicles
    for subentry in entry.subentries.values():
        vehicle = vehicles.get(subentry.subentry_id)
        if vehicle is not None and vehicle.archived:
            continue
        entity_ids = [subentry.data[key] for key in LINK_KEYS if key in subentry.data]
        entity_ids += subentry.data.get(CONF_NOTIFY_ENTITIES, [])
        if entity_ids:
            entry.async_on_unload(_async_check_subentry(hass, subentry, entity_ids))


@callback
def _async_check_subentry(
    hass: HomeAssistant, subentry: ConfigSubentry, entity_ids: list[str]
) -> CALLBACK_TYPE:
    """Check the links of a vehicle, station or price, and return how to stop it."""
    issue_id = f"missing_entities_{subentry.subentry_id}"

    @callback
    def async_check(_: HomeAssistant | Event[EventStateChangedData]) -> None:
        """Create or delete the issue."""
        missing = [item for item in entity_ids if not _is_available(hass, item)]
        if not missing:
            ir.async_delete_issue(hass, DOMAIN, issue_id)
            return
        ir.async_create_issue(
            hass,
            DOMAIN,
            issue_id,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="missing_entities",
            translation_placeholders={
                "name": subentry.title,
                "entities": "\n".join(f"- `{item}`" for item in missing),
            },
        )

    unsubscribe: list[CALLBACK_TYPE] = []

    @callback
    def async_start(hass: HomeAssistant) -> None:
        """Check now and whenever an entity appears or disappears."""
        async_check(hass)
        unsubscribe.append(
            async_track_state_change_event(hass, entity_ids, async_check)
        )

    # Before that, other integrations may not have created their entities yet.
    unsubscribe.append(async_at_started(hass, async_start))

    @callback
    def async_stop() -> None:
        """Stop. After a reload the check starts again."""
        for stop in unsubscribe:
            stop()
        ir.async_delete_issue(hass, DOMAIN, issue_id)

    return async_stop


@callback
def _is_available(hass: HomeAssistant, entity_id: str) -> bool:
    """Return if an entity exists. It is fine if it has no value at the moment."""
    if hass.states.get(entity_id) is not None:
        return True
    registry_entry = er.async_get(hass).async_get(entity_id)
    return registry_entry is not None and not registry_entry.disabled
