"""Tell the chosen people about new suggestions.

Author: Sascha Speidel
Created: 2026-12-31
"""

from __future__ import annotations

from datetime import datetime, timedelta
from functools import partial

from homeassistant.components import persistent_notification
from homeassistant.core import CALLBACK_TYPE, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.event import async_call_later

from .const import DOMAIN, SIGNAL_SUGGESTED
from .coordinator import RefuelCoordinator
from .messages import async_create_text, async_send_to_entity, async_send_to_phones
from .models import Suggestion, Vehicle

# One stop leads to a suggestion per vehicle, but only to one message. Automations
# can also use this time to complete a suggestion.
COLLECT_TIME = timedelta(seconds=5)


class SuggestionNotifier:
    """Send a message for every new suggestion, in the ways chosen per vehicle."""

    def __init__(self, coordinator: RefuelCoordinator) -> None:
        """Initialize the notifier."""
        self._hass = coordinator.hass
        self._coordinator = coordinator
        # What ends the waiting, by the key of the message.
        self._cancel_waiting: dict[str, CALLBACK_TYPE] = {}
        # Keys of all open suggestions.
        self._open = self._find_open()

    @callback
    def async_start(self) -> CALLBACK_TYPE:
        """Start to wait for suggestions and return how to stop it."""
        unsubscribe = [
            async_dispatcher_connect(
                self._hass, SIGNAL_SUGGESTED, self._async_handle_suggestion
            ),
            self._coordinator.async_add_listener(self._async_dismiss_done),
        ]

        @callback
        def async_stop() -> None:
            """Stop. What is waiting is sent now, because a reload would lose it."""
            for stop in unsubscribe:
                stop()
            for key, cancel in list(self._cancel_waiting.items()):
                cancel()
                self._async_finish_waiting(key)

        return async_stop

    @callback
    def _async_handle_suggestion(self, suggestion: Suggestion) -> None:
        """Wait for other suggestions of the same stop."""
        key = _get_key(suggestion)
        if (
            key not in self._cancel_waiting
            and self._coordinator.vehicles[suggestion.vehicle_id].has_notifications
        ):
            self._cancel_waiting[key] = async_call_later(
                self._hass, COLLECT_TIME, partial(self._async_finish_waiting, key)
            )

    @callback
    def _async_finish_waiting(self, key: str, _now: datetime | None = None) -> None:
        """Send the message."""
        del self._cancel_waiting[key]
        self._hass.async_create_task(self._async_send(key))

    async def _async_send(self, key: str) -> None:
        """Tell every recipient about the vehicles that they are chosen for."""
        # Suggestions that were confirmed or dismissed meanwhile are not in there.
        suggestions = [
            (item, self._coordinator.vehicles[item.vehicle_id])
            for item in self._coordinator.suggestions
            if _get_key(item) == key
        ]
        tag = f"{DOMAIN}_{key}"
        for_everybody = [item for item in suggestions if item[1].notify_home_assistant]
        if for_everybody:
            title, message, path = await self._async_describe(for_everybody)
            persistent_notification.async_create(
                self._hass, f"{message}\n\n[Refuel]({path})", title, tag
            )
        for user in {user for _, item in suggestions for user in item.notify_users}:
            title, message, path = await self._async_describe(
                [item for item in suggestions if user in item[1].notify_users]
            )
            await async_send_to_phones(self._hass, [user], title, message, path, tag)
        for entity_id in {
            entity_id for _, item in suggestions for entity_id in item.notify_entities
        }:
            title, message, _ = await self._async_describe(
                [item for item in suggestions if entity_id in item[1].notify_entities]
            )
            await async_send_to_entity(self._hass, entity_id, title, message)

    async def _async_describe(
        self, suggestions: list[tuple[Suggestion, Vehicle]]
    ) -> tuple[str, str, str]:
        """Return title, message and path for the vehicles of a recipient."""
        path = f"/{DOMAIN}"
        if len(suggestions) == 1:
            path += f"/vehicle/{suggestions[0][1].vehicle_id}"
        title = ", ".join(vehicle.name for _, vehicle in suggestions)
        return title, await self._async_create_message(*suggestions[0]), path

    async def _async_create_message(
        self, suggestion: Suggestion, vehicle: Vehicle
    ) -> str:
        """Return what has happened and what to do."""
        if vehicle.can_refuel:
            return await async_create_text(
                self._hass, "suggestion_fill", station=suggestion.comment
            )
        if suggestion.level_before is None or suggestion.level_after is None:
            return await async_create_text(self._hass, "suggestion_charge")
        return await async_create_text(
            self._hass,
            "suggestion_charge_levels",
            before=round(suggestion.level_before),
            after=round(suggestion.level_after),
        )

    @callback
    def _async_dismiss_done(self) -> None:
        """Remove notifications in Home Assistant that nobody needs any more."""
        still_open = self._find_open()
        for key in self._open - still_open:
            persistent_notification.async_dismiss(self._hass, f"{DOMAIN}_{key}")
        self._open = still_open

    def _find_open(self) -> set[str]:
        """Return the keys of all open suggestions."""
        return {_get_key(item) for item in self._coordinator.suggestions}


def _get_key(suggestion: Suggestion) -> str:
    """Return what all suggestions with a common message share."""
    return suggestion.stop_id or suggestion.suggestion_id
