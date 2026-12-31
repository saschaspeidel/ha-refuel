"""Test the suggestions for stops at filling stations."""

from collections.abc import Awaitable, Callable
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
from homeassistant.config_entries import SOURCE_RECONFIGURE, ConfigSubentryData
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

STATION = "zone.station"
PRICE = "sensor.station_super"
EVENT = "event.kombi_fill_suggestion"
type Move = Callable[..., Awaitable[None]]


def _vehicle(name: str, *users: str, **data: object) -> ConfigSubentryData:
    """Return a vehicle that belongs to the users."""
    return ConfigSubentryData(
        subentry_type="vehicle",
        title=name,
        unique_id=None,
        data={"name": name, "energy_type": "petrol", "users": list(users), **data},
    )


@pytest.fixture
async def entry(hass: HomeAssistant) -> MockConfigEntry:
    """Return a config entry with a station and vehicles of two users."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        subentries_data=[
            _vehicle("Kombi", "anna", "ben"),
            _vehicle("Roller", "ben"),
            _vehicle("Stromer", "anna", energy_type="electricity"),
            _vehicle("Oldie", "anna", archived=True),
            _vehicle("Bus"),
            ConfigSubentryData(
                subentry_type="station",
                title="Station",
                unique_id=None,
                data={"zone": STATION, "petrol_price_entity": PRICE},
            ),
        ],
    )
    hass.states.async_set(PRICE, "1.799")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


@pytest.fixture
def move(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> Move:
    """Return a function that moves a person and lets time pass."""

    async def _move(
        user: str, *zones: str, minutes: float = 5, state: str = "not_home"
    ) -> None:
        attributes = {"user_id": user, "in_zones": list(zones)}
        hass.states.async_set(f"person.{user}", state, attributes)
        await hass.async_block_till_done()
        freezer.tick(timedelta(minutes=minutes))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()

    return _move


def _names(entry: MockConfigEntry) -> list[str]:
    """Return the vehicles that have suggestions."""
    data = entry.runtime_data
    return [data.vehicles[item.vehicle_id].name for item in data.suggestions]


async def test_stop(hass: HomeAssistant, entry: MockConfigEntry, move: Move) -> None:
    """Test that a stop is suggested once, with the current price."""
    await move("anna")
    # Only driving past.
    await move("anna", STATION, minutes=2)
    await move("anna")
    assert _names(entry) == []

    await move("anna", "zone.home", STATION)
    assert _names(entry) == ["Kombi"]
    (suggestion,) = entry.runtime_data.suggestions
    assert suggestion.unit_price == 1.799
    assert suggestion.comment == "Station"
    assert suggestion.quantity is None
    attributes = hass.states.get(EVENT).attributes
    assert attributes["suggestion_id"] == suggestion.suggestion_id

    # The location jumps, and somebody else is in the same car.
    await move("anna")
    await move("anna", STATION)
    await move("anna")
    assert _names(entry) == ["Kombi"]
    # The next time counts again. A closed station has no price.
    hass.states.async_set(PRICE, "unavailable")
    await move("anna", minutes=30)
    await move("anna", STATION)
    assert _names(entry) == ["Kombi", "Kombi"]
    assert entry.runtime_data.suggestions[1].unit_price is None


async def test_unknown_arrival(
    hass: HomeAssistant, entry: MockConfigEntry, move: Move
) -> None:
    """Test that a start of Home Assistant or a lost location is not an arrival."""
    await move("anna", STATION)
    await move("anna", state="unknown")
    await move("anna", STATION)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await move("anna", STATION, "zone.home")
    # Nor does a stranger matter, or a stop that ends with a reload.
    await move("carl")
    await move("carl", STATION)
    await move("anna")
    await move("anna", STATION, minutes=1)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await move("anna", STATION)
    assert _names(entry) == []


async def test_several_vehicles(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    move: Move,
    hass_ws_client: WebSocketGenerator,
) -> None:
    """Test that confirming one vehicle rules out the others."""
    await move("ben")
    await move("ben", STATION)
    assert _names(entry) == ["Kombi", "Roller"]
    await move("anna")
    await move("anna", STATION)
    assert _names(entry) == ["Kombi", "Roller"]

    suggestion = entry.runtime_data.suggestions[1]
    client = await hass_ws_client()
    await client.send_json_auto_id(
        {
            "type": "refuel/entry/save",
            "suggestion_id": suggestion.suggestion_id,
            "entry": {
                "vehicle_id": suggestion.vehicle_id,
                "entry_type": "energy",
                "date": "2026-05-01",
                "odometer": 1000,
                "quantity": 5,
                "cost": 9,
            },
        }
    )
    assert (await client.receive_json())["success"]
    assert _names(entry) == []


async def test_station_flow(
    hass: HomeAssistant, entry: MockConfigEntry, hass_ws_client: WebSocketGenerator
) -> None:
    """Test adding and changing a station."""
    hass.states.async_set("zone.other", "0", {"friendly_name": "Other"})
    flows = hass.config_entries.subentries

    async def submit(context: dict[str, Any], data: dict[str, str]) -> dict[str, Any]:
        """Open the form and submit it."""
        result = await flows.async_init((entry.entry_id, "station"), context=context)
        result = await flows.async_configure(result["flow_id"], data)
        await hass.async_block_till_done()
        return result

    result = await submit({"source": "user"}, {"zone": STATION})
    assert result["errors"] == {"zone": "zone_has_station"}
    result = await submit({"source": "user"}, {"zone": "zone.other"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.runtime_data.stations["zone.other"].name == "Other"

    subentry_id = list(entry.subentries)[-1]
    result = await submit(
        {"source": SOURCE_RECONFIGURE, "subentry_id": subentry_id},
        {"zone": "zone.other", "diesel_price_entity": PRICE},
    )
    assert result["reason"] == "reconfigure_successful"
    station = entry.runtime_data.stations["zone.other"]
    assert station.price_entities == {"diesel": PRICE}

    client = await hass_ws_client()
    await client.send_json_auto_id({"type": "refuel/subscribe"})
    assert (await client.receive_json())["success"]
    stations = (await client.receive_json())["event"]["stations"]
    assert stations[1] == {
        "station_id": subentry_id,
        "name": "Other",
        "price_entities": {"diesel": PRICE},
    }
