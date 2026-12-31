"""Export the log as an action and as a download.

Author: Sascha Speidel
Created: 2026-12-31
"""

from __future__ import annotations

from collections.abc import Collection
from datetime import timedelta
from http import HTTPStatus

from aiohttp import web
import probatio
from yarl import URL

from homeassistant.components.http.auth import async_sign_path
from homeassistant.const import ATTR_DEVICE_ID
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv, device_registry as dr
from homeassistant.helpers.http import KEY_HASS, HomeAssistantView
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .coordinator import RefuelConfigEntry, RefuelCoordinator
from .refuel_csv import write_csv

SERVICE_EXPORT_LOG = "export_log"
SERVICE_EXPORT_LOG_SCHEMA = probatio.Schema(
    {
        probatio.Optional(ATTR_DEVICE_ID): probatio.All(
            cv.ensure_list, probatio.Length(min=1), [cv.string]
        )
    }
)

EXPORT_URL = f"/api/{DOMAIN}/export"
PARAM_VEHICLE = "vehicle"
# Time to click on the download link after it was created.
LINK_EXPIRATION = timedelta(minutes=15)


@callback
def async_setup_export(hass: HomeAssistant) -> None:
    """Register the action and the download."""
    hass.http.register_view(ExportView)
    hass.services.async_register(
        DOMAIN,
        SERVICE_EXPORT_LOG,
        _async_export_log,
        schema=SERVICE_EXPORT_LOG_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )


@callback
def async_create_download_url(hass: HomeAssistant, vehicle_ids: Collection[str]) -> str:
    """Return a link that downloads the log of the vehicles for a short time."""
    url = URL(EXPORT_URL).with_query([(PARAM_VEHICLE, item) for item in vehicle_ids])
    return async_sign_path(hass, str(url), LINK_EXPIRATION)


def create_file_name() -> str:
    """Return the name of an export file."""
    return f"{DOMAIN}-{dt_util.now().date().isoformat()}.csv"


@callback
def _async_get_coordinator(hass: HomeAssistant) -> RefuelCoordinator | None:
    """Return the coordinator if the integration is running."""
    entries: list[RefuelConfigEntry] = hass.config_entries.async_loaded_entries(DOMAIN)
    return entries[0].runtime_data if entries else None


def _create_csv(
    hass: HomeAssistant, coordinator: RefuelCoordinator, vehicle_ids: Collection[str]
) -> str:
    """Return the log of the vehicles as CSV."""
    return write_csv(
        [coordinator.vehicles[vehicle_id] for vehicle_id in vehicle_ids],
        coordinator.entries,
        hass.config.language,
    )


async def _async_export_log(call: ServiceCall) -> ServiceResponse:
    """Return the log of the chosen vehicles, or of all."""
    hass = call.hass
    if (coordinator := _async_get_coordinator(hass)) is None:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="not_loaded"
        )

    vehicle_ids = list(coordinator.vehicles)
    if device_ids := call.data.get(ATTR_DEVICE_ID):
        device_registry = dr.async_get(hass)
        vehicle_ids = []
        for device_id in dict.fromkeys(device_ids):
            device = device_registry.async_get(device_id)
            vehicle_id = device.config_subentry_id if device else None
            if vehicle_id is None or vehicle_id not in coordinator.vehicles:
                raise ServiceValidationError(
                    translation_domain=DOMAIN,
                    translation_key="unknown_vehicle",
                    translation_placeholders={"device_id": device_id},
                )
            vehicle_ids.append(vehicle_id)
    return {
        "file_name": create_file_name(),
        "content": _create_csv(hass, coordinator, vehicle_ids),
    }


class ExportView(HomeAssistantView):
    """Download the log as a file."""

    url = EXPORT_URL
    name = f"api:{DOMAIN}:export"

    async def get(self, request: web.Request) -> web.Response:
        """Return the file for the vehicles in the query, or for all."""
        hass = request.app[KEY_HASS]
        if (coordinator := _async_get_coordinator(hass)) is None:
            return self.json_message(
                "Refuel is not loaded", HTTPStatus.SERVICE_UNAVAILABLE
            )
        vehicle_ids = request.query.getall(PARAM_VEHICLE, list(coordinator.vehicles))
        if not coordinator.vehicles.keys() >= set(vehicle_ids):
            return self.json_message("Unknown vehicle", HTTPStatus.NOT_FOUND)
        return web.Response(
            # Spreadsheets recognise UTF-8 by the byte order mark.
            body=_create_csv(hass, coordinator, vehicle_ids).encode("utf-8-sig"),
            content_type="text/csv",
            charset="utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="{create_file_name()}"',
                "Cache-Control": "no-store",
            },
        )
