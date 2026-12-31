"""Notice from the location of the drivers when a vehicle was probably refuelled.

Author: Sascha Speidel
Created: 2026-12-31
"""

from __future__ import annotations

from datetime import datetime, timedelta
from functools import partial

from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import (
    CALLBACK_TYPE,
    Event,
    EventStateChangedData,
    State,
    callback,
)
from homeassistant.helpers.event import (
    TrackStates,
    async_call_later,
    async_track_state_change_filtered,
)
from homeassistant.util import dt as dt_util
from homeassistant.util.ulid import ulid_now

from .coordinator import RefuelCoordinator
from .entity_states import async_find_zones, parse_number
from .models import Station, Suggestion, Vehicle

# Persons and their attribute with the user, without depending on that integration.
PERSON_DOMAIN = "person"
ATTR_USER_ID = "user_id"
# Whoever only drives past is gone by then.
MIN_STAY = timedelta(minutes=3)
# A location that jumps, or a second person in the car, is not a second fill.
MIN_INTERVAL = timedelta(minutes=30)


class StationTracker:
    """Follow the drivers and suggest an entry when one of them stops at a station.

    A person belongs to a user of Home Assistant, and vehicles are assigned to users.
    """

    def __init__(self, coordinator: RefuelCoordinator) -> None:
        """Initialize the tracker."""
        self._hass = coordinator.hass
        self._coordinator = coordinator
        self._vehicles = [
            vehicle
            for vehicle in coordinator.vehicles.values()
            if vehicle.can_refuel and vehicle.users
        ]
        self._users = {user for vehicle in self._vehicles for user in vehicle.users}
        # The stations that a user is at. Users without a known location are missing.
        self._present: dict[str, set[str]] = {}
        # What ends the waiting, by user and zone.
        self._cancel_waiting: dict[tuple[str, str], CALLBACK_TYPE] = {}
        # When a vehicle got its last suggestion.
        self._suggested: dict[str, datetime] = {}

    @callback
    def async_start(self) -> CALLBACK_TYPE:
        """Start to follow the drivers and return how to stop it."""
        for state in self._hass.states.async_all(PERSON_DOMAIN):
            self._async_handle_state(state)
        # The whole domain, because persons can be added at any time.
        tracker = async_track_state_change_filtered(
            self._hass,
            TrackStates(all_states=False, entities=set(), domains={PERSON_DOMAIN}),
            self._async_handle_event,
        )

        @callback
        def async_stop() -> None:
            """Stop, also waiting."""
            tracker.async_remove()
            for cancel in self._cancel_waiting.values():
                cancel()
            self._cancel_waiting.clear()

        return async_stop

    @callback
    def _async_handle_event(self, event: Event[EventStateChangedData]) -> None:
        """Handle a new state of a person."""
        if (state := event.data["new_state"]) is not None:
            self._async_handle_state(state)

    @callback
    def _async_handle_state(self, state: State) -> None:
        """Handle where a person is."""
        user_id = state.attributes.get(ATTR_USER_ID)
        if user_id not in self._users or state.state in (
            STATE_UNAVAILABLE,
            STATE_UNKNOWN,
        ):
            return
        zones = self._coordinator.stations.keys() & async_find_zones(self._hass, state)
        previous = self._present.get(user_id)
        self._present[user_id] = zones
        if previous is None:
            # Nobody knows since when the person has been there.
            return
        for zone in previous - zones:
            if cancel := self._cancel_waiting.pop((user_id, zone), None):
                cancel()
        for zone in zones - previous:
            self._cancel_waiting[user_id, zone] = async_call_later(
                self._hass,
                MIN_STAY,
                partial(self._async_suggest, user_id, zone, dt_util.utcnow()),
            )

    @callback
    def _async_suggest(
        self, user_id: str, zone: str, arrival: datetime, now: datetime
    ) -> None:
        """Suggest an entry for every vehicle that the person may have come with."""
        del self._cancel_waiting[user_id, zone]
        station = self._coordinator.stations[zone]
        stop_id = ulid_now()
        for vehicle in self._vehicles:
            last = self._suggested.get(vehicle.vehicle_id)
            if user_id not in vehicle.users or (
                last is not None and now - last < MIN_INTERVAL
            ):
                continue
            self._suggested[vehicle.vehicle_id] = now
            self._coordinator.config_entry.async_create_task(
                self._hass,
                self._coordinator.async_add_suggestion(
                    Suggestion(
                        vehicle_id=vehicle.vehicle_id,
                        start=arrival,
                        end=now,
                        unit_price=self._find_price(station, vehicle),
                        comment=station.name,
                        stop_id=stop_id,
                    )
                ),
            )

    @callback
    def _find_price(self, station: Station, vehicle: Vehicle) -> float | None:
        """Return the current price of what the vehicle needs."""
        entity_id = station.price_entities.get(vehicle.energy_type)
        if entity_id is None or (state := self._hass.states.get(entity_id)) is None:
            return None
        price = parse_number(state)
        return price if price is not None and price > 0 else None
