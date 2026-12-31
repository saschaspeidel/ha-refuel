"""Read what the states of other integrations say.

Author: Sascha Speidel
Created: 2026-12-31
"""

from __future__ import annotations

import math

from homeassistant.components.device_tracker import ATTR_IN_ZONES
from homeassistant.components.zone import async_in_zones
from homeassistant.const import (
    ATTR_LATITUDE,
    ATTR_LONGITUDE,
    ATTR_UNIT_OF_MEASUREMENT,
    UnitOfLength,
)
from homeassistant.core import HomeAssistant, State, callback
from homeassistant.util.unit_conversion import DistanceConverter


def parse_number(state: State) -> float | None:
    """Return the number of a state, distances in kilometres."""
    try:
        value = float(state.state)
    except ValueError:
        return None
    if not math.isfinite(value):
        return None
    unit = state.attributes.get(ATTR_UNIT_OF_MEASUREMENT)
    if unit in DistanceConverter.VALID_UNITS:
        value = round(
            DistanceConverter.convert(value, unit, UnitOfLength.KILOMETERS), 1
        )
    return value


@callback
def async_find_zones(hass: HomeAssistant, state: State) -> list[str]:
    """Return the zones that a tracker or person is in, the smallest one first."""
    zones: list[str] = state.attributes.get(ATTR_IN_ZONES) or []
    latitude = state.attributes.get(ATTR_LATITUDE)
    longitude = state.attributes.get(ATTR_LONGITUDE)
    if not zones and latitude is not None and longitude is not None:
        zones = async_in_zones(hass, latitude, longitude)[1]
    return zones
