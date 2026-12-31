"""Diagnostics of the Refuel integration.

Author: Sascha Speidel
Created: 2026-12-31
"""

from collections import Counter
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_NAME
from homeassistant.core import HomeAssistant

from .const import (
    CONF_IMPORT_NAME,
    CONF_LICENSE_PLATE,
    CONF_LOCATION_ENTITY,
    CONF_NOTIFY_ENTITIES,
    CONF_NOTIFY_USERS,
    CONF_USERS,
)
from .coordinator import RefuelConfigEntry

TO_REDACT = {
    CONF_IMPORT_NAME,
    CONF_LICENSE_PLATE,
    CONF_LOCATION_ENTITY,
    CONF_NAME,
    CONF_NOTIFY_ENTITIES,
    CONF_NOTIFY_USERS,
    CONF_USERS,
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: RefuelConfigEntry
) -> dict[str, Any]:
    """Return the vehicles without private details and the size of their log."""
    coordinator = entry.runtime_data
    counts = Counter(
        (log_entry.vehicle_id, log_entry.entry_type)
        for log_entry in coordinator.entries
    )
    return {
        "vehicles": [
            {
                "vehicle_id": vehicle_id,
                "config": async_redact_data(
                    dict(entry.subentries[vehicle_id].data), TO_REDACT
                ),
                "entries": {
                    entry_type: count
                    for (counted_id, entry_type), count in counts.items()
                    if counted_id == vehicle_id
                },
                "suggestions": sum(
                    item.vehicle_id == vehicle_id for item in coordinator.suggestions
                ),
                "reminders": sum(
                    item.vehicle_id == vehicle_id for item in coordinator.reminders
                ),
                "is_charging": vehicle_id in coordinator.sessions,
            }
            for vehicle_id in coordinator.vehicles
        ],
    }
