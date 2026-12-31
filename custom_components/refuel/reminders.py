"""Send the reminders to the phones of their recipients.

Author: Sascha Speidel
Created: 2026-12-31
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import replace
import datetime as dt

from homeassistant.components.notify import DOMAIN as NOTIFY_DOMAIN
from homeassistant.const import CONF_WEBHOOK_ID
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.translation import async_get_translations

from .const import DOMAIN, LOGGER
from .coordinator import RefuelCoordinator, async_get_coordinator
from .models import Reminder, ReminderStatus

MOBILE_APP_DOMAIN = "mobile_app"
CONF_USER_ID = "user_id"

# Once a day is enough, and nobody gets a message at night.
CHECK_HOUR = 9


@callback
def async_track_reminders(coordinator: RefuelCoordinator) -> CALLBACK_TYPE:
    """Check the reminders every day and return how to stop it."""

    async def async_check(now: dt.datetime) -> None:
        """Send what is due, and update open pages for the new day."""
        for reminder in coordinator.reminders:
            await _async_check_reminder(coordinator, reminder, now.date())
        coordinator.async_update_listeners()

    return async_track_time_change(
        coordinator.hass, async_check, hour=CHECK_HOUR, minute=0, second=0
    )


@callback
def async_find_phones(hass: HomeAssistant, users: Collection[str]) -> dict[str, str]:
    """Return the notify actions of the apps of the users, with the device name."""
    entries = [
        entry
        for entry in hass.config_entries.async_loaded_entries(MOBILE_APP_DOMAIN)
        if entry.data[CONF_USER_ID] in users
    ]
    if not entries:
        return {}
    # That integration imports many others, so it is only used if it is running.
    from homeassistant.components.mobile_app.util import get_notify_service  # noqa: PLC0415

    return {
        service: entry.title
        for entry in entries
        # Apps that are not allowed to send messages have no action.
        if (service := get_notify_service(hass, entry.data[CONF_WEBHOOK_ID]))
    }


async def _async_check_reminder(
    coordinator: RefuelCoordinator, reminder: Reminder, today: dt.date
) -> None:
    """Send a reminder once when it is near and once when it is due."""
    vehicle = coordinator.vehicles[reminder.vehicle_id]
    odometer = coordinator.async_get_odometer(reminder.vehicle_id)
    status = reminder.get_status(today, odometer)
    if (
        vehicle.archived
        or status is ReminderStatus.OK
        or reminder.notified in (status, ReminderStatus.DUE)
    ):
        return
    message = await _async_create_message(
        coordinator.hass, reminder, status, today, odometer
    )
    is_sent = await _async_send(coordinator.hass, reminder, vehicle.name, message)
    # Without anybody reached it is tried again the next day. If the reminder was
    # changed or deleted meanwhile, there is nothing to remember.
    # Sending takes a while, and a reload meanwhile leads to a new coordinator.
    current = async_get_coordinator(coordinator.hass)
    if is_sent and current is not None and reminder in current.reminders:
        await current.async_save_reminder(replace(reminder, notified=status))


async def _async_create_message(
    hass: HomeAssistant,
    reminder: Reminder,
    status: ReminderStatus,
    today: dt.date,
    odometer: float | None,
) -> str:
    """Return the text in the language of Home Assistant."""
    days = (reminder.due_date - today).days if reminder.due_date else None
    distance = 0.0
    if status is ReminderStatus.DUE:
        key = "reminder_due"
    elif days == 1:
        key = "reminder_tomorrow"
    elif days is not None and days <= reminder.notice_days:
        key = "reminder_days"
    else:
        key = "reminder_distance"
        distance = (reminder.due_odometer or 0) - (odometer or 0)
    translations = await async_get_translations(
        hass, hass.config.language, "common", {DOMAIN}
    )
    return translations[f"component.{DOMAIN}.common.{key}"].format(
        name=reminder.name, days=days, distance=round(distance)
    )


async def _async_send(
    hass: HomeAssistant, reminder: Reminder, title: str, message: str
) -> bool:
    """Send a message to all recipients and return if somebody was reached."""
    path = f"/{DOMAIN}/vehicle/{reminder.vehicle_id}/reminders"
    is_sent = False
    for service, phone in async_find_phones(hass, reminder.recipients).items():
        try:
            await hass.services.async_call(
                NOTIFY_DOMAIN,
                service,
                {
                    "title": title,
                    "message": message,
                    "data": {
                        # The first one is for iOS, the second one for Android.
                        "url": path,
                        "clickAction": path,
                        # What is due replaces the earlier announcement.
                        "tag": f"{DOMAIN}_{reminder.reminder_id}",
                    },
                },
                blocking=True,
            )
        except HomeAssistantError as err:
            LOGGER.warning("Could not send a reminder to %s: %s", phone, err)
        else:
            is_sent = True
    return is_sent
