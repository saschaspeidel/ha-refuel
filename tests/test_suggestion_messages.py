"""Test who is told about new suggestions, and how."""

from datetime import timedelta
from typing import Any

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)

from custom_components.refuel.const import DOMAIN
from custom_components.refuel.diagnostics import async_get_config_entry_diagnostics
from custom_components.refuel.models import Suggestion
from homeassistant.components.persistent_notification import (
    _async_get_or_create_notifications as get_notifications,
)
from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    SOURCE_USER,
    ConfigSubentryData,
)
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.util import dt as dt_util

MAIL = "notify.mail"
CHAT = "notify.chat"
type Phones = dict[str, list[ServiceCall]]


def _vehicle(name: str, energy_type: str, **data: object) -> ConfigSubentryData:
    """Return a vehicle."""
    return ConfigSubentryData(
        subentry_type="vehicle",
        title=name,
        unique_id=None,
        data={"name": name, "energy_type": energy_type, **data},
    )


@pytest.fixture
async def entry(hass: HomeAssistant, phones: Phones) -> MockConfigEntry:
    """Return a config entry with vehicles that have different recipients."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        subentries_data=[
            _vehicle(
                "Stromer",
                "electricity",
                notify_users=["anna"],
                notify_entities=[MAIL, CHAT],
            ),
            _vehicle(
                "Kombi",
                "petrol",
                notify_users=["anna", "ben"],
                notify_home_assistant=True,
            ),
            _vehicle("Roller", "petrol", notify_users=["ben"]),
            _vehicle("Bus", "petrol"),
        ],
    )
    hass.states.async_set(MAIL, "unknown", {"supported_features": 1})
    hass.states.async_set(CHAT, "unknown")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _suggest(
    hass: HomeAssistant, entry: MockConfigEntry, name: str, **values: Any
) -> Suggestion:
    """Add a suggestion for a vehicle."""
    coordinator = entry.runtime_data
    (vehicle_id,) = (
        key for key, vehicle in coordinator.vehicles.items() if vehicle.name == name
    )
    now = dt_util.utcnow()
    suggestion = Suggestion(vehicle_id=vehicle_id, start=now, end=now, **values)
    await coordinator.async_add_suggestion(suggestion)
    await hass.async_block_till_done()
    return suggestion


async def _wait(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Let the time pass in which suggestions are collected."""
    freezer.tick(timedelta(seconds=6))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def test_charge(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    phones: Phones,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test messages on phones and with notify entities."""
    sent = async_mock_service(hass, "notify", "send_message")
    suggestion = await _suggest(
        hass, entry, "Stromer", level_before=40.6, level_after=80
    )
    assert phones["anna"] == []
    await _wait(hass, freezer)
    path = f"/refuel/vehicle/{suggestion.vehicle_id}"
    message = "Charged from 41 to 80 %. Check and confirm it in Refuel."
    (call,) = phones["anna"]
    assert call.data == {
        "title": "Stromer",
        "message": message,
        "data": {
            "url": path,
            "clickAction": path,
            "tag": f"refuel_{suggestion.suggestion_id}",
        },
    }
    assert phones["ben"] == []
    # Without support for titles the name of the vehicle is part of the message.
    messages = {call.data["entity_id"]: call.data for call in sent}
    assert (messages[MAIL]["title"], messages[MAIL]["message"]) == ("Stromer", message)
    assert messages[CHAT]["message"] == f"Stromer: {message}"
    assert "title" not in messages[CHAT]
    assert get_notifications(hass) == {}

    # An automation may not know the levels. A service that fails stops nobody else.
    async_mock_service(
        hass, "notify", "send_message", raise_exception=HomeAssistantError("No")
    )
    await _suggest(hass, entry, "Stromer")
    await _wait(hass, freezer)
    assert phones["anna"][1].data["message"].startswith("New charge.")
    assert f"Could not send a message with {MAIL}: No" in caplog.text
    assert f"Could not send a message with {CHAT}: No" in caplog.text


async def test_stop(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    phones: Phones,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Test that a stop with several vehicles leads to one message per person."""
    hass.config.language = "de"
    stop: dict[str, Any] = {"stop_id": "1", "comment": "Station"}
    # The first one has no recipients and must not suppress the others.
    await _suggest(hass, entry, "Bus", **stop)
    kombi = await _suggest(hass, entry, "Kombi", **stop)
    await _suggest(hass, entry, "Roller", **stop)
    await _wait(hass, freezer)
    message = "Bei Station getankt? Trage Menge und Kilometerstand in Refuel ein."
    (anna,), (ben,) = phones["anna"], phones["ben"]
    path = f"/refuel/vehicle/{kombi.vehicle_id}"
    assert (anna.data["title"], anna.data["message"]) == ("Kombi", message)
    assert anna.data["data"]["url"] == path
    assert ben.data["title"] == "Kombi, Roller"
    assert ben.data["data"]["url"] == "/refuel"

    # The notification in Home Assistant disappears when there is nothing to do.
    (notification,) = get_notifications(hass).values()
    assert notification["title"] == "Kombi"
    assert notification["message"] == f"{message}\n\n[Refuel]({path})"
    await entry.runtime_data.async_confirm_suggestion(kombi.suggestion_id)
    assert get_notifications(hass) == {}


async def test_dismissed_and_reload(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    phones: Phones,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Test that done suggestions are not sent, and that a reload loses nothing."""
    suggestion = await _suggest(hass, entry, "Roller", comment="Station")
    await entry.runtime_data.async_delete_suggestion(suggestion.suggestion_id)
    await _wait(hass, freezer)
    assert phones["ben"] == []

    await _suggest(hass, entry, "Roller", comment="Station")
    assert await hass.config_entries.async_reload(entry.entry_id)
    await _wait(hass, freezer)
    assert len(phones["ben"]) == 1


async def test_flow(
    hass: HomeAssistant, config_entry: MockConfigEntry, phones: Phones
) -> None:
    """Test choosing, keeping and removing the recipients."""
    registry = er.async_get(hass)
    registry.async_get_or_create(
        "notify", "mobile_app", "1", suggested_object_id="phone"
    )
    flows = hass.config_entries.subentries
    handler = (config_entry.entry_id, "vehicle")
    vehicle = {
        "name": "Stromer",
        "energy_type": "electricity",
        "archived": False,
        "has_notifications": True,
    }
    result = await flows.async_init(handler, context={"source": SOURCE_USER})
    result = await flows.async_configure(result["flow_id"], vehicle)
    assert (result["step_id"], result["last_step"]) == ("charging", False)
    result = await flows.async_configure(result["flow_id"], {})
    assert (result["step_id"], result["last_step"]) == ("notifications", True)
    selectors = result["data_schema"].schema
    # Carl has no app that gets messages, and phones are chosen by their user.
    users = selectors["notify_users"].config["options"]
    assert [user["value"] for user in users] == ["anna", "ben"]
    assert selectors["notify_entities"].config["exclude_entities"] == ["notify.phone"]

    result = await flows.async_configure(result["flow_id"], {"notify_users": []})
    assert result["errors"] == {"notify_users": "recipient_required"}
    chosen = {"notify_users": ["ben"], "notify_entities": [MAIL]}
    result = await flows.async_configure(result["flow_id"], chosen)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    (vehicle_id,) = config_entry.subentries
    data = config_entry.subentries[vehicle_id].data
    assert {key: data[key] for key in data if key.startswith("notify")} == chosen
    assert "has_notifications" not in data
    diagnostics = await async_get_config_entry_diagnostics(hass, config_entry)
    assert diagnostics["vehicles"][0]["config"]["notify_users"] == "**REDACTED**"

    context = {"source": SOURCE_RECONFIGURE, "subentry_id": vehicle_id}
    result = await flows.async_init(handler, context=context)
    vehicle["energy_type"] = "petrol"
    result = await flows.async_configure(result["flow_id"], vehicle)
    suggested = {
        key.schema: key.description["suggested_value"]
        for key in result["data_schema"].schema
        if key.description
    }
    assert suggested == chosen
    flows.async_abort(result["flow_id"])
    result = await flows.async_init(handler, context=context)
    result = await flows.async_configure(
        result["flow_id"], {**vehicle, "has_notifications": False}
    )
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert not config_entry.runtime_data.vehicles[vehicle_id].has_notifications


async def test_missing_entity(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Test the repair for a notify entity that was deleted."""
    hass.states.async_remove(MAIL)
    await hass.async_block_till_done()
    (issue,) = ir.async_get(hass).issues.values()
    assert issue.translation_placeholders == {
        "name": "Stromer",
        "entities": f"- `{MAIL}`",
    }
