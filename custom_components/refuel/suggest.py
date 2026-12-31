"""Let automations suggest a charge, or complete a suggestion.

Author: Sascha Speidel
Created: 2026-12-31
"""

from __future__ import annotations

from dataclasses import replace

import probatio

from homeassistant.const import ATTR_DEVICE_ID
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .coordinator import async_require_coordinator
from .models import ChargeSuggestion

SERVICE_SUGGEST_CHARGE = "suggest_charge"
ATTR_START = "start"
ATTR_END = "end"
ATTR_SUGGESTION_ID = "suggestion_id"

_NOT_NEGATIVE = probatio.All(probatio.Coerce(float), probatio.Range(min=0))
_PERCENTAGE = probatio.All(probatio.Coerce(float), probatio.Range(min=0, max=100))
SERVICE_SUGGEST_CHARGE_SCHEMA = probatio.Schema(
    {
        probatio.Required(ATTR_DEVICE_ID): cv.string,
        probatio.Optional(ATTR_SUGGESTION_ID): cv.string,
        probatio.Optional(ATTR_START): cv.datetime,
        probatio.Optional(ATTR_END): cv.datetime,
        probatio.Optional("quantity"): _NOT_NEGATIVE,
        probatio.Optional("unit_price"): _NOT_NEGATIVE,
        probatio.Optional("odometer"): _NOT_NEGATIVE,
        probatio.Optional("level_before"): _PERCENTAGE,
        probatio.Optional("level_after"): _PERCENTAGE,
        probatio.Optional("comment"): cv.string,
    }
)


@callback
def async_setup_suggest(hass: HomeAssistant) -> None:
    """Register the action."""
    hass.services.async_register(
        DOMAIN,
        SERVICE_SUGGEST_CHARGE,
        _async_suggest_charge,
        schema=SERVICE_SUGGEST_CHARGE_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )


async def _async_suggest_charge(call: ServiceCall) -> ServiceResponse:
    """Complete the suggestion for the same charge, or add a new one."""
    coordinator = async_require_coordinator(call.hass)
    values = dict(call.data)
    vehicle_id = coordinator.async_get_vehicle_id(values.pop(ATTR_DEVICE_ID))
    if not coordinator.vehicles[vehicle_id].can_charge:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="cannot_charge"
        )
    for key in (ATTR_START, ATTR_END):
        if key in values:
            # Without a time zone it is the local time.
            values[key] = dt_util.as_utc(values[key])
    if "quantity" in values:
        values["is_estimated"] = False

    existing: ChargeSuggestion | None
    if (suggestion_id := values.pop(ATTR_SUGGESTION_ID, None)) is not None:
        existing = next(
            (
                item
                for item in coordinator.suggestions
                if item.suggestion_id == suggestion_id and item.vehicle_id == vehicle_id
            ),
            None,
        )
        if existing is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="unknown_suggestion"
            )
        start = values.get(ATTR_START, existing.start)
        end = values.get(ATTR_END, existing.end)
    else:
        end = values.get(ATTR_END, dt_util.utcnow())
        start = values.get(ATTR_START, end)
        existing = coordinator.find_overlapping_suggestion(vehicle_id, start, end)
    if start > end:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="end_before_start"
        )

    if existing is not None:
        suggestion = replace(existing, **values)
        await coordinator.async_update_suggestion(suggestion)
    else:
        values |= {ATTR_START: start, ATTR_END: end}
        suggestion = ChargeSuggestion(vehicle_id=vehicle_id, **values)
        await coordinator.async_add_suggestion(suggestion)
    return {ATTR_SUGGESTION_ID: suggestion.suggestion_id}
