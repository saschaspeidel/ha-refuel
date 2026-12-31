"""Websocket commands for the page of the integration.

Author: Sascha Speidel
Created: 2026-12-31
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

import probatio

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .const import DOMAIN, SIGNAL_UPDATED
from .coordinator import RefuelCoordinator, async_get_coordinator
from .models import EntryType, LogEntry, Vehicle
from .sensor import ENERGY_UNITS
from .statistics import VehicleStatistics, calculate_history

ERR_NOT_LOADED = "not_loaded"

_NOT_NEGATIVE = probatio.All(probatio.Coerce(float), probatio.Range(min=0))
_COMMON_FIELDS = {
    probatio.Required("vehicle_id"): str,
    probatio.Required("date"): cv.date,
    probatio.Required("cost"): _NOT_NEGATIVE,
    probatio.Optional("comment"): probatio.Any(None, str),
}
# The fields of an entry depend on its type.
ENTRY_SCHEMA = probatio.Any(
    probatio.Schema(
        {
            **_COMMON_FIELDS,
            probatio.Required("entry_type"): probatio.All(
                EntryType.ENERGY.value, probatio.Coerce(EntryType)
            ),
            probatio.Required("odometer"): _NOT_NEGATIVE,
            probatio.Required("quantity"): _NOT_NEGATIVE,
            probatio.Optional("unit_price"): probatio.Any(None, _NOT_NEGATIVE),
            probatio.Optional("is_full"): bool,
            probatio.Optional("level_after"): probatio.Any(
                None, probatio.All(probatio.Coerce(float), probatio.Range(0, 100))
            ),
        }
    ),
    probatio.Schema(
        {
            **_COMMON_FIELDS,
            probatio.Required("entry_type"): probatio.All(
                probatio.In([EntryType.CAR_WASH.value, EntryType.TYRE_CHANGE.value]),
                probatio.Coerce(EntryType),
            ),
            probatio.Optional("odometer"): probatio.Any(None, _NOT_NEGATIVE),
        }
    ),
)


@callback
def async_setup_websocket(hass: HomeAssistant) -> None:
    """Register the commands."""
    websocket_api.async_register_command(hass, ws_subscribe)
    websocket_api.async_register_command(hass, ws_save_entry)
    websocket_api.async_register_command(hass, ws_delete_entry)


@websocket_api.websocket_command({probatio.Required("type"): f"{DOMAIN}/subscribe"})
@callback
def ws_subscribe(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Send all vehicles with their log, now and after every change."""

    @callback
    def async_send(coordinator: RefuelCoordinator) -> None:
        """Send the current state."""
        connection.send_event(
            msg["id"],
            {
                "config_entry_id": coordinator.config_entry.entry_id,
                "vehicles": _describe_vehicles(coordinator),
            },
        )

    connection.subscriptions[msg["id"]] = async_dispatcher_connect(
        hass, SIGNAL_UPDATED, async_send
    )
    connection.send_result(msg["id"])
    # During a reload there is nothing to send yet, the signal follows afterwards.
    if (coordinator := async_get_coordinator(hass)) is not None:
        async_send(coordinator)


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/entry/save",
        # Without an ID the entry is added.
        probatio.Optional("entry_id"): str,
        probatio.Required("entry"): ENTRY_SCHEMA,
    }
)
@websocket_api.async_response
async def ws_save_entry(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Add or change a log entry."""
    if (coordinator := _get_coordinator(hass, connection, msg)) is None:
        return
    values = msg["entry"]
    if values["vehicle_id"] not in coordinator.vehicles:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Unknown vehicle")
        return
    if (entry_id := msg.get("entry_id")) is None:
        entry = LogEntry(**values)
        await coordinator.async_add_entries([entry])
    else:
        if not _check_entry_exists(coordinator, connection, msg):
            return
        entry = LogEntry(**values, entry_id=entry_id)
        await coordinator.async_update_entry(entry)
    connection.send_result(msg["id"], {"entry_id": entry.entry_id})


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/entry/delete",
        probatio.Required("entry_id"): str,
    }
)
@websocket_api.async_response
async def ws_delete_entry(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Delete a log entry."""
    if (coordinator := _get_coordinator(hass, connection, msg)) is None:
        return
    if _check_entry_exists(coordinator, connection, msg):
        await coordinator.async_delete_entry(msg["entry_id"])
        connection.send_result(msg["id"])


@callback
def _get_coordinator(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> RefuelCoordinator | None:
    """Return the coordinator, or send an error if the integration is not running."""
    if (coordinator := async_get_coordinator(hass)) is None:
        connection.send_error(msg["id"], ERR_NOT_LOADED, "Refuel is not loaded")
    return coordinator


@callback
def _check_entry_exists(
    coordinator: RefuelCoordinator,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> bool:
    """Return if the entry of the message exists, and send an error if not."""
    if any(entry.entry_id == msg["entry_id"] for entry in coordinator.entries):
        return True
    connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Unknown entry")
    return False


def _describe_vehicles(coordinator: RefuelCoordinator) -> list[dict[str, Any]]:
    """Return everything that the page shows."""
    entries = coordinator.entries_by_vehicle()
    return [
        _describe_vehicle(vehicle, coordinator.data[vehicle_id], entries[vehicle_id])
        for vehicle_id, vehicle in coordinator.vehicles.items()
    ]


def _describe_vehicle(
    vehicle: Vehicle, statistics: VehicleStatistics, entries: list[LogEntry]
) -> dict[str, Any]:
    """Return a vehicle with its figures and its log, latest entry first."""
    history = calculate_history(vehicle, entries)
    units = ENERGY_UNITS[vehicle.energy_type]
    return {
        **asdict(vehicle),
        "quantity_unit": units.quantity,
        "consumption_unit": units.consumption,
        "statistics": asdict(statistics),
        "months": [
            {"month": month, **asdict(figures)}
            for month, figures in history.months.items()
        ],
        "consumption_trend": [
            {"date": day, "value": value} for day, value in history.consumption_trend
        ],
        "entries": [
            {**entry.as_dict(), "consumption": history.consumption.get(entry.entry_id)}
            for entry in sorted(
                entries,
                key=lambda entry: (entry.date, entry.odometer or 0),
                reverse=True,
            )
        ],
    }
