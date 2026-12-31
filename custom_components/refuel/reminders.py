"""Send the reminders to the phones of their recipients.

Author: Sascha Speidel
Created: 2026-12-31
"""

from __future__ import annotations

from dataclasses import replace
import datetime as dt

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.event import async_track_time_change

from .const import DOMAIN
from .coordinator import RefuelCoordinator, async_get_coordinator
from .messages import async_create_text, async_send_to_phones
from .models import Reminder, ReminderStatus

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
    is_sent = await async_send_to_phones(
        coordinator.hass,
        reminder.recipients,
        vehicle.name,
        message,
        path=f"/{DOMAIN}/vehicle/{reminder.vehicle_id}/reminders",
        # What is due replaces the earlier announcement.
        tag=f"{DOMAIN}_{reminder.reminder_id}",
    )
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
    return await async_create_text(
        hass, key, name=reminder.name, days=days, distance=round(distance)
    )
