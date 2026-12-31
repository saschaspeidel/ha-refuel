"""Test the suggestions for charges."""

from collections.abc import Generator
from datetime import timedelta
from typing import Any

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)
from pytest_homeassistant_custom_component.typing import WebSocketGenerator

from custom_components.refuel.const import DOMAIN
from custom_components.refuel.models import ChargeSuggestion
from homeassistant.config_entries import SOURCE_RECONFIGURE, ConfigSubentryData
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

STATE = "sensor.car_charging_state"
LEVEL = "sensor.car_level"
ODOMETER = "sensor.car_odometer"
TRACKER = "device_tracker.car"
EVENT = "event.stromer_charge_suggestion"
ENTITIES = {
    "charging_entity": STATE,
    "level_entity": LEVEL,
    "odometer_entity": ODOMETER,
    "location_entity": TRACKER,
}
CAR = {
    "name": "Stromer",
    "energy_type": "electricity",
    "capacity": 50,
    "archived": False,
}


class Car:
    """A car whose integration reports only what has changed."""

    def __init__(self, hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
        """Initialize the car, parked and not charging."""
        self.hass = hass
        self.freezer = freezer
        hass.states.async_set(STATE, "off")
        hass.states.async_set(LEVEL, "40", {"unit_of_measurement": "%"})
        hass.states.async_set(ODOMETER, "1000", {"unit_of_measurement": "km"})
        hass.states.async_set(TRACKER, "not_home", {"in_zones": []})

    async def report(
        self,
        state: str | None = None,
        level: float | None = None,
        odometer: float | None = None,
        minutes: float = 15,
    ) -> None:
        """Change some values and let time pass."""
        if odometer is not None:
            self.hass.states.async_set(
                ODOMETER, str(odometer), {"unit_of_measurement": "km"}
            )
        if level is not None:
            self.hass.states.async_set(LEVEL, str(level), {"unit_of_measurement": "%"})
        if state is not None:
            self.hass.states.async_set(STATE, state)
        await self.hass.async_block_till_done()
        self.freezer.tick(timedelta(minutes=minutes))
        async_fire_time_changed(self.hass)
        await self.hass.async_block_till_done()


@pytest.fixture
def car(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> Generator[Car]:
    """Return the entities of a car."""
    freezer.move_to("2026-05-01 10:00:00+00:00")
    return Car(hass, freezer)


@pytest.fixture
async def entry(hass: HomeAssistant, car: Car) -> MockConfigEntry:
    """Return a config entry with a linked electric car and a price at home."""
    assert await async_setup_component(hass, "zone", {})
    entry = MockConfigEntry(
        domain=DOMAIN,
        subentries_data=[
            ConfigSubentryData(
                subentry_type="vehicle",
                title="Stromer",
                unique_id=None,
                data={**CAR, **ENTITIES},
            ),
            ConfigSubentryData(
                subentry_type="zone_price",
                title="Home",
                unique_id=None,
                data={"zone": "zone.home", "price": 0.3},
            ),
        ],
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _suggestions(entry: MockConfigEntry) -> list[ChargeSuggestion]:
    """Return the open suggestions."""
    return entry.runtime_data.suggestions


def _device_id(hass: HomeAssistant, entry: MockConfigEntry) -> str:
    """Return the device of the car."""
    (device,) = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    return device.id


async def test_charge(hass: HomeAssistant, car: Car, entry: MockConfigEntry) -> None:
    """Test a normal charge, with a pause and a lost connection."""
    hass.states.async_set(TRACKER, "home", {"in_zones": ["zone.home"]})
    # Level and odometer from the drive before arrive after the start.
    await car.report("charging", minutes=1)
    await car.report(odometer=1002, level=39)
    await car.report(level=60)
    await car.report("ready_for_charging", minutes=1)
    await car.report("charging")
    await car.report("unavailable")
    await car.report("unknown")
    await car.report("charging", level=80)
    assert _suggestions(entry) == []
    assert hass.states.get(EVENT).state == "unknown"

    await car.report("off")
    (suggestion,) = _suggestions(entry)
    assert suggestion.odometer == 1002
    assert (suggestion.level_before, suggestion.level_after) == (39, 80)
    assert suggestion.quantity == 20.5
    assert suggestion.is_estimated
    assert suggestion.unit_price == 0.3
    assert suggestion.start.isoformat() == "2026-05-01T10:00:00+00:00"
    attributes = hass.states.get(EVENT).attributes
    assert attributes["event_type"] == "suggested"
    assert attributes["suggestion_id"] == suggestion.suggestion_id

    # The next charge at the same place begins where this one has ended.
    await car.report("charging", level=90)
    await car.report("off")
    assert len(_suggestions(entry)) == 2
    assert _suggestions(entry)[1].level_before == 80


async def test_no_charge(car: Car, entry: MockConfigEntry) -> None:
    """Test that plugging in a full car is not worth a suggestion."""
    await car.report("charging", level=41)
    await car.report("off")
    assert _suggestions(entry) == []


async def test_late_start(car: Car, entry: MockConfigEntry) -> None:
    """Test that the level counts from the last drive on, not from the state."""
    await car.report(odometer=1010, level=30)
    await car.report(level=45)
    await car.report("charging", level=50)
    await car.report("off")
    (suggestion,) = _suggestions(entry)
    assert (suggestion.level_before, suggestion.level_after) == (30, 50)


async def test_stuck_state(car: Car, entry: MockConfigEntry) -> None:
    """Test a car that still says charging while it is driven and charged again."""
    await car.report("charging")
    await car.report(level=80)
    await car.report(odometer=1100, level=60)
    (first,) = _suggestions(entry)
    assert (first.odometer, first.level_after) == (1000, 80)
    await car.report(odometer=1200, level=40)
    await car.report(level=70)
    await car.report("off")
    second = _suggestions(entry)[1]
    assert second.odometer == 1200
    assert (second.level_before, second.level_after) == (40, 70)
    assert second.unit_price is None


async def test_restart(hass: HomeAssistant, car: Car, entry: MockConfigEntry) -> None:
    """Test that a charge continues after a restart, also if its end was missed."""
    await car.report("charging", level=60)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await car.report("off", level=70)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await car.report()
    (suggestion,) = _suggestions(entry)
    assert (suggestion.level_before, suggestion.level_after) == (40, 70)
    assert await hass.config_entries.async_reload(entry.entry_id)
    assert _suggestions(entry) == [suggestion]


async def test_only_charging_state(
    hass: HomeAssistant, car: Car, entry: MockConfigEntry
) -> None:
    """Test a car without other entities, whose place has coordinates only."""
    hass.states.async_set(
        TRACKER,
        "home",
        {"latitude": hass.config.latitude, "longitude": hass.config.longitude},
    )
    vehicle = next(iter(entry.subentries.values()))
    data = {**CAR, "charging_entity": STATE, "location_entity": TRACKER}
    hass.config_entries.async_update_subentry(entry, vehicle, data=data)
    await hass.async_block_till_done()
    await car.report("charging")
    await car.report("off")
    (suggestion,) = _suggestions(entry)
    assert suggestion.quantity is None
    assert suggestion.odometer is None
    assert suggestion.unit_price == 0.3


async def test_action(hass: HomeAssistant, car: Car, entry: MockConfigEntry) -> None:
    """Test that automations can complete and add suggestions."""
    device_id = _device_id(hass, entry)

    async def suggest(**data: Any) -> str:
        """Call the action and return the ID of the suggestion."""
        response = await hass.services.async_call(
            DOMAIN,
            "suggest_charge",
            {"device_id": device_id, **data},
            blocking=True,
            return_response=True,
        )
        return response["suggestion_id"]

    await car.report("charging", level=60)
    await car.report("off")
    suggestion_id = _suggestions(entry)[0].suggestion_id
    changed_at = hass.states.get(EVENT).state
    assert await suggest(suggestion_id=suggestion_id, quantity=11) == suggestion_id
    # Without a time zone the time is local.
    local = {"start": "2026-05-01 03:10:00", "end": "2026-05-01 03:20:00"}
    assert await suggest(**local, unit_price=0.4) == suggestion_id
    (suggestion,) = _suggestions(entry)
    assert (suggestion.quantity, suggestion.unit_price) == (11, 0.4)
    assert not suggestion.is_estimated
    assert suggestion.level_after == 60
    assert hass.states.get(EVENT).state == changed_at

    # An automation is faster than the car. Its values win, the car fills the gaps.
    car.freezer.tick(timedelta(hours=1))
    await car.report("charging", level=70)
    second_id = await suggest(quantity=6)
    assert second_id != suggestion_id
    await car.report("off")
    second = _suggestions(entry)[1]
    assert (second.suggestion_id, second.quantity) == (second_id, 6)
    assert (second.level_before, second.level_after) == (60, 70)
    assert second.odometer == 1000

    for data, key in (
        ({"suggestion_id": "unknown"}, "unknown_suggestion"),
        ({"start": "2026-05-02 10:00:00"}, "end_before_start"),
        ({"device_id": "unknown"}, "unknown_vehicle"),
    ):
        with pytest.raises(ServiceValidationError) as error:
            await suggest(**data)
        assert error.value.translation_key == key

    vehicle = next(iter(entry.subentries.values()))
    hass.config_entries.async_update_subentry(
        entry, vehicle, data={**vehicle.data, "archived": True}
    )
    await hass.async_block_till_done()
    with pytest.raises(ServiceValidationError) as error:
        await suggest(quantity=1)
    assert error.value.translation_key == "cannot_charge"


async def test_confirm_and_dismiss(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
) -> None:
    """Test what the page does with suggestions."""
    now = dt_util.utcnow()
    first, second = (
        ChargeSuggestion(vehicle_id=next(iter(entry.subentries)), start=time, end=time)
        for time in (now - timedelta(days=1), now)
    )
    for suggestion in (first, second):
        await entry.runtime_data.async_add_suggestion(suggestion)
    client = await hass_ws_client()
    await client.send_json_auto_id({"type": "refuel/subscribe"})
    assert (await client.receive_json())["success"]
    (vehicle,) = (await client.receive_json())["event"]["vehicles"]
    assert vehicle["entries"] == []
    assert [item["suggestion_id"] for item in vehicle["suggestions"]] == [
        second.suggestion_id,
        first.suggestion_id,
    ]

    await client.send_json_auto_id(
        {
            "type": "refuel/entry/save",
            "suggestion_id": first.suggestion_id,
            "entry": {
                "vehicle_id": vehicle["vehicle_id"],
                "entry_type": "energy",
                "date": "2026-05-01",
                "odometer": 1000,
                "quantity": 11,
                "cost": 3,
            },
        }
    )
    # The page gets the new entry and the shorter list before the result.
    messages = [await client.receive_json() for _ in range(3)]
    assert messages[-1]["success"]
    assert len(entry.runtime_data.entries) == 1
    assert _suggestions(entry) == [second]

    dismiss = {
        "type": "refuel/suggestion/dismiss",
        "suggestion_id": second.suggestion_id,
    }
    await client.send_json_auto_id(dismiss)
    assert (await client.receive_json())["event"]["vehicles"][0]["suggestions"] == []
    assert (await client.receive_json())["success"]
    assert len(entry.runtime_data.entries) == 1
    assert _suggestions(entry) == []


async def test_remove_vehicle(
    hass: HomeAssistant,
    car: Car,
    entry: MockConfigEntry,
    hass_storage: dict[str, Any],
) -> None:
    """Test that nothing is left of a removed vehicle."""
    await car.report("charging", level=60)
    await car.report("off")
    await car.report("charging", level=70)
    assert len(hass_storage["refuel.charging"]["data"]["suggestions"]) == 1
    assert len(hass_storage["refuel.charging"]["data"]["sessions"]) == 1
    hass.config_entries.async_remove_subentry(entry, next(iter(entry.subentries)))
    await hass.async_block_till_done()
    assert hass_storage["refuel.charging"]["data"] == {
        "suggestions": [],
        "sessions": {},
    }
    await hass.config_entries.async_remove(entry.entry_id)
    assert "refuel.charging" not in hass_storage


async def test_vehicle_flow(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Test linking the entities of a car, and that archiving keeps them."""
    vehicle = next(iter(entry.subentries.values()))
    flows = hass.config_entries.subentries

    async def reconfigure(data: dict[str, Any]) -> dict[str, Any]:
        """Submit the first step."""
        result = await flows.async_init(
            (entry.entry_id, "vehicle"),
            context={"source": SOURCE_RECONFIGURE, "subentry_id": vehicle.subentry_id},
        )
        return await flows.async_configure(result["flow_id"], data)

    result = await reconfigure({**CAR, "archived": True})
    assert result["reason"] == "reconfigure_successful"
    assert vehicle.data == {**CAR, **ENTITIES, "archived": True}

    result = await reconfigure(CAR)
    assert result["step_id"] == "charging"
    assert result["last_step"]
    result = await flows.async_configure(result["flow_id"], {"charging_entity": STATE})
    assert result["reason"] == "reconfigure_successful"
    assert vehicle.data == {**CAR, "charging_entity": STATE}

    result = await reconfigure({**CAR, "energy_type": "petrol"})
    assert result["reason"] == "reconfigure_successful"
    assert "charging_entity" not in vehicle.data
    await hass.async_block_till_done()


async def test_zone_price_flow(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Test that every zone can have one price."""
    hass.states.async_set("zone.work", "0", {"friendly_name": "Work"})
    flows = hass.config_entries.subentries
    result = await flows.async_init(
        (entry.entry_id, "zone_price"), context={"source": "user"}
    )
    result = await flows.async_configure(
        result["flow_id"], {"zone": "zone.home", "price": 0.5}
    )
    assert result["errors"] == {"zone": "zone_has_price"}
    result = await flows.async_configure(
        result["flow_id"], {"zone": "zone.work", "price": 0.5}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Work"
    await hass.async_block_till_done()
    assert entry.runtime_data.zone_prices == {"zone.home": 0.3, "zone.work": 0.5}

    subentry = list(entry.subentries.values())[-1]
    result = await flows.async_init(
        (entry.entry_id, "zone_price"),
        context={"source": SOURCE_RECONFIGURE, "subentry_id": subentry.subentry_id},
    )
    result = await flows.async_configure(
        result["flow_id"], {"zone": "zone.work", "price": 0.6}
    )
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert entry.runtime_data.zone_prices["zone.work"] == 0.6
