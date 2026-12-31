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
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.http import KEY_HASS, HomeAssistantView
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .coordinator import (
    RefuelCoordinator,
    async_get_coordinator,
    async_require_coordinator,
)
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
    coordinator = async_require_coordinator(hass)
    vehicle_ids = list(coordinator.vehicles)
    if device_ids := call.data.get(ATTR_DEVICE_ID):
        vehicle_ids = [
            coordinator.async_get_vehicle_id(device_id)
            for device_id in dict.fromkeys(device_ids)
        ]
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
        if (coordinator := async_get_coordinator(hass)) is None:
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
