"""Test the reminders and who gets them."""

from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import date
import sys
from types import ModuleType
from typing import Any

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    MockModule,
    MockUser,
    async_fire_time_changed,
    async_mock_service,
    mock_integration,
)
from pytest_homeassistant_custom_component.typing import WebSocketGenerator

from custom_components.refuel.const import DOMAIN
from custom_components.refuel.diagnostics import async_get_config_entry_diagnostics
from custom_components.refuel.models import (
    EntryType,
    LogEntry,
    Reminder,
    ReminderStatus,
)
from homeassistant.config_entries import ConfigEntryState, ConfigSubentryData
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError

ODOMETER = "sensor.stromer_odometer"
type Command = Callable[..., Awaitable[dict[str, Any]]]


@pytest.fixture
async def entry(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> MockConfigEntry:
    """Return a config entry with a car that has an odometer sensor."""
    await hass.config.async_set_time_zone("UTC")
    freezer.move_to("2026-05-01 12:00:00")
    entry = MockConfigEntry(
        domain=DOMAIN,
        subentries_data=[
            ConfigSubentryData(
                subentry_type="vehicle",
                title="Stromer",
                unique_id=None,
                data={
                    "name": "Stromer",
                    "energy_type": "electricity",
                    "odometer_entity": ODOMETER,
                },
            )
        ],
    )
    hass.states.async_set(ODOMETER, "9000", {"unit_of_measurement": "km"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


@pytest.fixture
def vehicle_id(entry: MockConfigEntry) -> str:
    """Return the ID of the car."""
    return next(iter(entry.subentries))


@pytest.fixture
def phones(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> dict[str, list[ServiceCall]]:
    """Return the messages by user. Only Anna and Ben have an app that gets them.

    The real integration of the app needs a dozen packages that Refuel does not use,
    so there is only what Refuel needs of it.
    """
    mock_integration(hass, MockModule("mobile_app"))
    module = ModuleType("util")
    module.get_notify_service = lambda _, webhook_id: (
        None if webhook_id == "carl" else f"mobile_app_{webhook_id}"
    )
    monkeypatch.setitem(sys.modules, "homeassistant.components.mobile_app.util", module)
    for user in ("anna", "ben", "carl"):
        MockUser(id=user, name=user.title()).add_to_hass(hass)
        entry = MockConfigEntry(
            domain="mobile_app", title=user, data={"user_id": user, "webhook_id": user}
        )
        entry.add_to_hass(hass)
        entry.mock_state(hass, ConfigEntryState.LOADED)
    return {
        user: async_mock_service(hass, "notify", f"mobile_app_{user}")
        for user in ("anna", "ben")
    }


@pytest.fixture
async def command(
    hass_ws_client: WebSocketGenerator, entry: MockConfigEntry
) -> Command:
    """Return a function that runs a command of the page."""
    client = await hass_ws_client()

    async def _command(name: str, **data: object) -> dict[str, Any]:
        await client.send_json_auto_id({"type": f"refuel/{name}", **data})
        return await client.receive_json()

    return _command


async def _pass_nine(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, day: str
) -> None:
    """Let the daily check of a day happen."""
    # Home Assistant adds a fraction of a second.
    freezer.move_to(f"{day} 09:00:01")
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)


@pytest.mark.parametrize(
    ("today", "odometer", "expected"),
    [
        ("2026-05-31", 8999, "ok"),
        ("2026-06-01", 8999, "soon"),
        ("2026-06-15", 8999, "due"),
        ("2026-05-31", 9000, "soon"),
        ("2026-05-31", 10000, "due"),
        ("2026-05-31", None, "ok"),
    ],
)
def test_status(today: str, odometer: float | None, expected: str) -> None:
    """Test that whatever comes first counts."""
    reminder = Reminder(
        vehicle_id="1",
        name="Service",
        due_date=date(2026, 6, 15),
        due_odometer=10000,
        notice_days=14,
        notice_distance=1000,
    )
    status = reminder.get_status(date.fromisoformat(today), odometer)
    assert status == expected


def test_next() -> None:
    """Test when a reminder is due again."""
    today = date(2026, 8, 31)
    reminder = Reminder(
        vehicle_id="1",
        name="Service",
        due_date=date(2026, 9, 5),
        due_odometer=10000,
        notified=ReminderStatus.SOON,
    )
    assert reminder.get_next(today, 9800) is None
    values = {**reminder.as_dict(), "interval_months": 6, "interval_distance": 15000}
    following = Reminder.from_dict(values).get_next(today, 9800)
    assert following.due_date == date(2027, 2, 28)
    assert following.due_odometer == 24800
    assert following.notified is ReminderStatus.OK
    assert following.reminder_id == reminder.reminder_id
    # Without a reading it counts from when it was due.
    values["interval_months"] = None
    following = Reminder.from_dict(values).get_next(today, None)
    assert (following.due_date, following.due_odometer) == (None, 25000)


async def test_messages(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    vehicle_id: str,
    phones: dict[str, list[ServiceCall]],
    freezer: FrozenDateTimeFactory,
) -> None:
    """Test that only the recipients get a message, once per status."""
    reminder = Reminder(
        vehicle_id=vehicle_id,
        name="TÜV",
        due_date=date(2026, 5, 10),
        notice_days=3,
        recipients=("anna", "carl"),
    )
    await entry.runtime_data.async_save_reminder(reminder)
    path = f"/refuel/vehicle/{vehicle_id}/reminders"

    await _pass_nine(hass, freezer, "2026-05-06")
    assert phones["anna"] == []
    await _pass_nine(hass, freezer, "2026-05-07")
    assert phones["anna"][0].data == {
        "title": "Stromer",
        "message": "TÜV is due in 3 days.",
        "data": {
            "url": path,
            "clickAction": path,
            "tag": f"refuel_{reminder.reminder_id}",
        },
    }
    # A reload does not repeat the message.
    assert await hass.config_entries.async_reload(entry.entry_id)
    await _pass_nine(hass, freezer, "2026-05-09")
    assert len(phones["anna"]) == 1
    await _pass_nine(hass, freezer, "2026-05-10")
    await _pass_nine(hass, freezer, "2026-05-11")
    assert [call.data["message"] for call in phones["anna"][1:]] == ["TÜV is due."]

    changed = replace(reminder, due_date=date(2026, 5, 13))
    await entry.runtime_data.async_save_reminder(changed)
    await _pass_nine(hass, freezer, "2026-05-12")
    assert phones["anna"][2].data["message"] == "TÜV is due tomorrow."
    assert phones["ben"] == []


async def test_odometer_message(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    vehicle_id: str,
    phones: dict[str, list[ServiceCall]],
    freezer: FrozenDateTimeFactory,
) -> None:
    """Test a reminder by odometer for two people."""
    hass.config.language = "de"
    coordinator = entry.runtime_data
    await coordinator.async_save_reminder(
        Reminder(
            vehicle_id=vehicle_id,
            name="Service",
            due_odometer=10000,
            notice_distance=500,
            recipients=("anna", "ben"),
        )
    )
    await _pass_nine(hass, freezer, "2026-05-02")
    assert phones["anna"] == []
    # The log is ahead of the car, whose sensor has no value at the moment.
    hass.states.async_set(ODOMETER, "unavailable")
    wash = LogEntry(
        vehicle_id=vehicle_id,
        entry_type=EntryType.CAR_WASH,
        date=date(2026, 5, 2),
        cost=9,
        odometer=9600.4,
    )
    await coordinator.async_add_entries([wash])
    await _pass_nine(hass, freezer, "2026-05-03")
    for calls in phones.values():
        (call,) = calls
        assert call.data["message"] == "Service ist in 400 km fällig."


async def test_failed_message(  # noqa: PLR0917
    hass: HomeAssistant,
    entry: MockConfigEntry,
    vehicle_id: str,
    phones: dict[str, list[ServiceCall]],
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test that it is tried again if nobody was reached."""
    coordinator = entry.runtime_data
    await coordinator.async_save_reminder(
        Reminder(
            vehicle_id=vehicle_id,
            name="Service",
            due_odometer=9000,
            recipients=("anna",),
        )
    )
    async_mock_service(
        hass, "notify", "mobile_app_anna", raise_exception=HomeAssistantError("No")
    )
    await _pass_nine(hass, freezer, "2026-05-02")
    assert "Could not send a reminder to anna: No" in caplog.text
    calls = async_mock_service(hass, "notify", "mobile_app_anna")
    await _pass_nine(hass, freezer, "2026-05-03")
    await _pass_nine(hass, freezer, "2026-05-04")
    assert len(calls) == 1


async def test_commands(  # noqa: PLR0917
    hass: HomeAssistant,
    entry: MockConfigEntry,
    vehicle_id: str,
    phones: dict[str, list[ServiceCall]],
    command: Command,
    hass_storage: dict[str, Any],
) -> None:
    """Test the commands of the page."""
    users = (await command("reminder/recipients"))["result"]
    has_phone = {user["name"]: user["has_phone"] for user in users}
    assert (has_phone["Anna"], has_phone["Carl"]) == (True, False)

    reminder = {"vehicle_id": vehicle_id, "name": " Reifen ", "interval_months": 6}
    response = await command("reminder/save", reminder=reminder)
    assert response["error"]["code"] == "invalid_format"
    reminder["due_date"] = "2026-05-01"
    response = await command(
        "reminder/save", reminder={**reminder, "vehicle_id": "unknown"}
    )
    assert response["error"]["code"] == "not_found"
    response = await command("reminder/save", reminder_id="unknown", reminder=reminder)
    assert response["error"]["code"] == "not_found"
    result = (await command("reminder/save", reminder=reminder))["result"]
    (saved,) = hass_storage["refuel.reminders"]["data"]["reminders"]
    assert (saved["name"], saved["due_date"]) == ("Reifen", "2026-05-01")
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    assert diagnostics["vehicles"][0]["reminders"] == 1

    # Only another due date makes the recipients get another message.
    coordinator = entry.runtime_data
    (saved,) = coordinator.reminders
    await coordinator.async_save_reminder(replace(saved, notified=ReminderStatus.DUE))
    await command("reminder/save", **result, reminder={**reminder, "name": "Räder"})
    (saved,) = coordinator.reminders
    assert (saved.name, saved.notified) == ("Räder", "due")
    changed = {**reminder, "due_date": "2026-06-01"}
    await command("reminder/save", **result, reminder=changed)
    (saved,) = coordinator.reminders
    assert saved.notified == "ok"


async def test_complete_and_delete(
    hass: HomeAssistant, entry: MockConfigEntry, vehicle_id: str, command: Command
) -> None:
    """Test completing repeated and single reminders, and deleting them."""
    reminder = {"vehicle_id": vehicle_id, "name": "Service", "due_date": "2026-05-01"}
    repeated = {**reminder, "interval_months": 6, "interval_distance": 10000}
    result = (await command("reminder/save", reminder=repeated))["result"]
    single = (await command("reminder/save", reminder=reminder))["result"]
    coordinator = entry.runtime_data
    assert len(coordinator.reminders) == 2

    assert (await command("reminder/complete", **single))["success"]
    assert (await command("reminder/complete", **result))["success"]
    (following,) = coordinator.reminders
    assert (following.due_date, following.due_odometer) == (date(2026, 11, 1), 19000)
    response = await command("reminder/complete", **single)
    assert response["error"]["code"] == "not_found"

    assert (await command("reminder/delete", **result))["success"]
    assert (await command("reminder/delete", **result))["success"]
    assert coordinator.reminders == []


async def test_removed_vehicle(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    vehicle_id: str,
    hass_storage: dict[str, Any],
) -> None:
    """Test that the reminders go with the vehicle, and the file with the entry."""
    reminder = Reminder(vehicle_id=vehicle_id, name="Service", due_odometer=1)
    await entry.runtime_data.async_save_reminder(reminder)
    hass.config_entries.async_remove_subentry(entry, vehicle_id)
    await hass.async_block_till_done()
    assert hass_storage["refuel.reminders"]["data"] == {"reminders": []}
    await hass.config_entries.async_remove(entry.entry_id)
    assert "refuel.reminders" not in hass_storage
