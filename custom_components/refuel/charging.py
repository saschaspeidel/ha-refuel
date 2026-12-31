"""Notice from the entities of a car when it was charged.

Author: Sascha Speidel
Created: 2026-12-31
"""

from __future__ import annotations

from datetime import datetime, timedelta
import math

from homeassistant.components.device_tracker import ATTR_IN_ZONES
from homeassistant.components.zone import async_in_zones
from homeassistant.const import (
    ATTR_LATITUDE,
    ATTR_LONGITUDE,
    ATTR_UNIT_OF_MEASUREMENT,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    UnitOfLength,
)
from homeassistant.core import (
    CALLBACK_TYPE,
    Event,
    EventStateChangedData,
    HomeAssistant,
    State,
    callback,
)
from homeassistant.helpers.event import async_call_later, async_track_state_change_event
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import DistanceConverter

from .coordinator import RefuelCoordinator
from .models import ChargeSession, ChargeSuggestion, Vehicle

# States that integrations use while a car is charging.
CHARGING_STATES = {
    STATE_ON,
    "charge_in_progress",
    "charging",
    "charging_ac",
    "charging_dc",
    "fast_charging",
    "in_progress",
}
# Cars report their values one after the other, and a charge can pause briefly.
SETTLE_TIME = timedelta(minutes=5)
# Keeping a full battery full is not worth an entry.
MIN_LEVEL_GAIN = 2


class ChargeTracker:
    """Follow the entities of one car and suggest a charge when it has ended.

    Cars often report late, in bursts, or not at all while they are parked. So the
    level counts more than the charging state: a charge begins with the lowest level
    since the last drive and ends with the highest one before the next drive.
    """

    def __init__(self, coordinator: RefuelCoordinator, vehicle: Vehicle) -> None:
        """Initialize the tracker."""
        self._hass = coordinator.hass
        self._coordinator = coordinator
        self._vehicle = vehicle
        # The last known values. Entities that are unavailable do not change them.
        self._is_charging: bool | None = None
        self._level: float | None = None
        self._odometer: float | None = None
        # The lowest level since the last drive or charge.
        self._lowest_level: float | None = None
        # When charging has stopped, while waiting whether it continues.
        self._ended: datetime | None = None
        self._cancel_finish: CALLBACK_TYPE | None = None

    @callback
    def async_start(self) -> CALLBACK_TYPE:
        """Start to follow the entities and return how to stop it."""
        vehicle = self._vehicle
        # The charging state comes last, because it can begin or end a charge.
        entity_ids = [
            entity_id
            for entity_id in (
                vehicle.odometer_entity,
                vehicle.level_entity,
                vehicle.charging_entity,
            )
            if entity_id
        ]
        for entity_id in entity_ids:
            self._async_handle_state(self._hass.states.get(entity_id))
        unsubscribe = async_track_state_change_event(
            self._hass, entity_ids, self._async_handle_event
        )

        @callback
        def async_stop() -> None:
            """Stop. A running charge is saved and continues with the next start."""
            unsubscribe()
            self._async_cancel_finish()

        return async_stop

    @callback
    def _async_handle_event(self, event: Event[EventStateChangedData]) -> None:
        """Handle a new state of one of the entities."""
        self._async_handle_state(event.data["new_state"])

    @callback
    def _async_handle_state(self, state: State | None) -> None:
        """Handle a state, unless it says nothing."""
        if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            return
        if state.entity_id == self._vehicle.charging_entity:
            self._async_handle_charging(
                state.state.lower() in CHARGING_STATES, state.last_changed
            )
        elif (value := _parse_number(state)) is None:
            return
        elif state.entity_id == self._vehicle.level_entity:
            self._async_handle_level(value)
        else:
            self._async_handle_odometer(value)

    @callback
    def _async_handle_charging(self, is_charging: bool, since: datetime) -> None:
        """Handle that charging has started or stopped."""
        if is_charging is self._is_charging:
            return
        self._is_charging = is_charging
        if not is_charging:
            if self._session is not None:
                self._async_cancel_finish()
                self._ended = since
                self._cancel_finish = async_call_later(
                    self._hass, SETTLE_TIME, self._async_finish
                )
        elif self._session is None:
            self._async_begin(since)
        else:
            self._async_cancel_finish()

    @callback
    def _async_handle_level(self, level: float) -> None:
        """Handle a new battery level."""
        self._level = level
        if (session := self._session) is None:
            has_risen = self._lowest_level is not None and level > self._lowest_level
            if has_risen and self._is_charging:
                # The car was driven and charged again, but never stopped to say
                # that it is charging.
                self._async_begin(dt_util.utcnow())
            elif not has_risen or self._vehicle.odometer_entity is None:
                # Without the odometer nothing tells when a drive has ended, so a
                # low level from an earlier drive must not stay.
                self._lowest_level = level
            return
        if session.level_before is None:
            session.level_before = level
        elif level > (session.level_after or session.level_before):
            session.level_after = level
            self._async_note_place(session)
        elif session.level_after is None and level < session.level_before:
            # The level from the end of the last drive arrived late.
            session.level_before = level
        else:
            return
        self._async_save()

    @callback
    def _async_handle_odometer(self, odometer: float) -> None:
        """Handle a new odometer reading."""
        previous, self._odometer = self._odometer, odometer
        if previous is None or odometer <= previous:
            return
        if (session := self._session) is None:
            self._lowest_level = self._level
        elif session.level_after is not None:
            # The car is driving, so the charge is over, whatever the state says.
            # Before the level has risen it is only a reading that arrived late.
            self._async_finish()

    @property
    def _session(self) -> ChargeSession | None:
        """Return the running charge."""
        return self._coordinator.sessions.get(self._vehicle.vehicle_id)

    @callback
    def _async_begin(self, start: datetime) -> None:
        """Begin a charge."""
        session = ChargeSession(start=start, level_before=self._lowest_level)
        self._async_note_place(session)
        if (
            self._level is not None
            and self._lowest_level is not None
            and self._level > self._lowest_level
        ):
            session.level_after = self._level
        self._coordinator.sessions[self._vehicle.vehicle_id] = session
        self._async_save()

    @callback
    def _async_note_place(self, session: ChargeSession) -> None:
        """Remember odometer and price while the car is certainly plugged in."""
        session.odometer = self._odometer
        price = _find_price(
            self._hass, self._vehicle.location_entity, self._coordinator.zone_prices
        )
        if price is not None:
            session.unit_price = price

    @callback
    def _async_finish(self, _now: datetime | None = None) -> None:
        """Suggest the charge that has ended."""
        end = self._ended or dt_util.utcnow()
        self._async_cancel_finish()
        self._lowest_level = self._level
        session = self._coordinator.sessions.pop(self._vehicle.vehicle_id, None)
        if session is None:
            return
        quantity: float | None = None
        gain: float | None = None
        if session.level_before is not None:
            gain = (session.level_after or session.level_before) - session.level_before
            if gain < MIN_LEVEL_GAIN:
                self._async_save()
                return
            if self._vehicle.capacity is not None:
                quantity = round(gain / 100 * self._vehicle.capacity, 1)
        self._coordinator.config_entry.async_create_task(
            self._hass,
            self._coordinator.async_add_detected(
                ChargeSuggestion(
                    vehicle_id=self._vehicle.vehicle_id,
                    start=session.start,
                    end=max(session.start, end),
                    # Without a level the last reading is the best there is.
                    odometer=self._odometer if gain is None else session.odometer,
                    quantity=quantity,
                    is_estimated=quantity is not None,
                    unit_price=session.unit_price,
                    level_before=session.level_before,
                    level_after=session.level_after,
                )
            ),
        )

    @callback
    def _async_cancel_finish(self) -> None:
        """Do not end the charge yet."""
        self._ended = None
        if self._cancel_finish is not None:
            self._cancel_finish()
            self._cancel_finish = None

    @callback
    def _async_save(self) -> None:
        """Save the running charge, so that it survives a restart."""
        self._coordinator.config_entry.async_create_task(
            self._hass, self._coordinator.async_save_charging()
        )


def _parse_number(state: State) -> float | None:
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
def _find_price(
    hass: HomeAssistant, location_entity: str | None, prices: dict[str, float]
) -> float | None:
    """Return the price of the smallest zone with a price that the car is in."""
    if location_entity is None or (state := hass.states.get(location_entity)) is None:
        return None
    zones: list[str] = state.attributes.get(ATTR_IN_ZONES) or []
    latitude = state.attributes.get(ATTR_LATITUDE)
    longitude = state.attributes.get(ATTR_LONGITUDE)
    if not zones and latitude is not None and longitude is not None:
        zones = async_in_zones(hass, latitude, longitude)[1]
    return next((prices[zone] for zone in zones if zone in prices), None)
