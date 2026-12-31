"""Websocket commands for the page of the integration.

Author: Sascha Speidel
Created: 2026-12-31
"""

from __future__ import annotations

from base64 import b64decode
import binascii
from dataclasses import asdict
from hashlib import sha256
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

# The page scales pictures down to a fraction of this.
MAX_PICTURE_LENGTH = 1_000_000
JPEG_START = b"\xff\xd8\xff"


def _validate_picture(value: Any) -> str:
    """Validate a JPEG file in base64."""
    if not isinstance(value, str) or len(value) > MAX_PICTURE_LENGTH:
        raise probatio.Invalid("Not a picture of a valid size")
    try:
        content = b64decode(value, validate=True)
    except binascii.Error as err:
        raise probatio.Invalid("Not valid base64") from err
    if not content.startswith(JPEG_START):
        raise probatio.Invalid("Not a JPEG file")
    return value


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
            probatio.Optional("is_home"): probatio.Any(None, bool),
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
    websocket_api.async_register_command(hass, ws_assign_place)
    websocket_api.async_register_command(hass, ws_delete_entry)
    websocket_api.async_register_command(hass, ws_dismiss_suggestion)
    websocket_api.async_register_command(hass, ws_get_picture)
    websocket_api.async_register_command(hass, ws_set_picture)


@websocket_api.websocket_command({probatio.Required("type"): f"{DOMAIN}/subscribe"})
@callback
def ws_subscribe(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Send all vehicles with their log and the stations, now and after every change."""

    @callback
    def async_send(coordinator: RefuelCoordinator) -> None:
        """Send the current state."""
        connection.send_event(
            msg["id"],
            {
                "config_entry_id": coordinator.config_entry.entry_id,
                "vehicles": _describe_vehicles(coordinator, connection.user.id),
                "stations": [asdict(item) for item in coordinator.stations.values()],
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
        # The suggestion that this entry confirms.
        probatio.Optional("suggestion_id"): str,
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
    if not _check_vehicle_exists(coordinator, connection, msg, values["vehicle_id"]):
        return
    if (entry_id := msg.get("entry_id")) is None:
        entry = LogEntry(**values)
        await coordinator.async_add_entries([entry])
    else:
        if not _check_entry_exists(coordinator, connection, msg):
            return
        entry = LogEntry(**values, entry_id=entry_id)
        await coordinator.async_update_entry(entry)
    if (suggestion_id := msg.get("suggestion_id")) is not None:
        await coordinator.async_confirm_suggestion(suggestion_id)
    connection.send_result(msg["id"], {"entry_id": entry.entry_id})


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/entry/assign_place",
        # IDs of the charges at home and elsewhere.
        probatio.Required("home"): [str],
        probatio.Required("away"): [str],
    }
)
@websocket_api.async_response
async def ws_assign_place(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Set where cars were charged. Entries deleted in the meantime are ignored."""
    if (coordinator := _get_coordinator(hass, connection, msg)) is not None:
        await coordinator.async_assign_places(
            dict.fromkeys(msg["home"], True) | dict.fromkeys(msg["away"], False)
        )
        connection.send_result(msg["id"])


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


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/suggestion/dismiss",
        probatio.Required("suggestion_id"): str,
    }
)
@websocket_api.async_response
async def ws_dismiss_suggestion(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Delete a suggestion. It is fine if somebody else was faster."""
    if (coordinator := _get_coordinator(hass, connection, msg)) is not None:
        await coordinator.async_delete_suggestion(msg["suggestion_id"])
        connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/picture/get",
        probatio.Required("vehicle_id"): str,
    }
)
@callback
def ws_get_picture(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Return the picture of a vehicle."""
    if (coordinator := _get_coordinator(hass, connection, msg)) is None:
        return
    if _check_vehicle_exists(coordinator, connection, msg, msg["vehicle_id"]):
        picture = coordinator.pictures.get(msg["vehicle_id"])
        connection.send_result(msg["id"], {"picture": picture})


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/picture/set",
        probatio.Required("vehicle_id"): str,
        # None deletes the picture.
        probatio.Required("picture"): probatio.Any(None, _validate_picture),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_set_picture(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Save or delete the picture of a vehicle."""
    if (coordinator := _get_coordinator(hass, connection, msg)) is None:
        return
    if _check_vehicle_exists(coordinator, connection, msg, msg["vehicle_id"]):
        await coordinator.async_set_picture(msg["vehicle_id"], msg["picture"])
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
def _check_vehicle_exists(
    coordinator: RefuelCoordinator,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    vehicle_id: str,
) -> bool:
    """Return if the vehicle exists, and send an error if not."""
    if vehicle_id in coordinator.vehicles:
        return True
    connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Unknown vehicle")
    return False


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


def _describe_vehicles(
    coordinator: RefuelCoordinator, user_id: str
) -> list[dict[str, Any]]:
    """Return everything that the page shows to a user."""
    entries = coordinator.entries_by_vehicle()
    return [
        {
            **_describe_vehicle(
                vehicle, coordinator.data[vehicle_id], entries[vehicle_id]
            ),
            "suggestions": [
                suggestion.as_dict()
                for suggestion in sorted(
                    coordinator.suggestions, key=lambda item: item.start, reverse=True
                )
                if suggestion.vehicle_id == vehicle_id
            ],
            "is_own": user_id in vehicle.users,
            "picture_hash": _hash_picture(coordinator.pictures.get(vehicle_id)),
        }
        for vehicle_id, vehicle in coordinator.vehicles.items()
    ]


def _hash_picture(picture: str | None) -> str | None:
    """Return a hash that tells the page when to load the picture again."""
    return sha256(picture.encode()).hexdigest()[:12] if picture else None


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
