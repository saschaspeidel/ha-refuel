"""Test the page in the sidebar and its websocket commands."""

from base64 import b64encode
from typing import Any

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, MockUser
from pytest_homeassistant_custom_component.typing import (
    ClientSessionGenerator,
    MockHAClientWebSocket,
    WebSocketGenerator,
)

from custom_components.refuel.const import DOMAIN
from custom_components.refuel.models import LogEntry
from homeassistant.components.frontend import (
    DATA_EXTRA_MODULE_URL,
    DATA_PANELS,
    async_panel_exists,
)
from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    ConfigEntryDisabler,
    ConfigSubentryData,
)
from homeassistant.core import HomeAssistant

CHARGE = {
    "entry_type": "energy",
    "date": "2026-05-01",
    "odometer": 1000,
    "quantity": 40,
    "unit_price": 0.38,
    "cost": 15.2,
    "is_full": False,
    "level_after": 80,
    "comment": "Zuhause",
}
WASH = {"entry_type": "car_wash", "date": "2026-05-02", "cost": 12}


@pytest.fixture
async def entry_with_car(hass: HomeAssistant) -> MockConfigEntry:
    """Return a config entry with an electric car."""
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
                    "capacity": 80,
                    "initial_odometer": 800,
                },
            )
        ],
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _subscribe(client: MockHAClientWebSocket) -> dict[str, Any]:
    """Subscribe to the log and return the first state of the vehicle."""
    await client.send_json_auto_id({"type": "refuel/subscribe"})
    assert (await client.receive_json())["success"]
    return await _receive_vehicle(client)


async def _receive_vehicle(client: MockHAClientWebSocket) -> dict[str, Any]:
    """Return the only vehicle of the next event."""
    message = await client.receive_json()
    assert message["type"] == "event"
    (vehicle,) = message["event"]["vehicles"]
    return vehicle


async def test_panel(
    hass: HomeAssistant,
    entry_with_car: MockConfigEntry,
    hass_client: ClientSessionGenerator,
) -> None:
    """Test that the page is available as long as the integration is in use."""
    panel = hass.data[DATA_PANELS][DOMAIN]
    assert not panel.require_admin
    url = panel.config["_panel_custom"]["module_url"]
    client = await hass_client()
    for name in ("refuel-panel.js", "views.js"):
        response = await client.get(url.replace("refuel-panel.js", name))
        assert response.status == 200
        assert "javascript" in response.headers["Content-Type"]

    # It must not close during a reload, which happens after every vehicle change.
    assert await hass.config_entries.async_unload(entry_with_car.entry_id)
    assert async_panel_exists(hass, DOMAIN)
    assert await hass.config_entries.async_setup(entry_with_car.entry_id)

    entry_id = entry_with_car.entry_id
    await hass.config_entries.async_set_disabled_by(entry_id, ConfigEntryDisabler.USER)
    assert not async_panel_exists(hass, DOMAIN)
    await hass.config_entries.async_set_disabled_by(entry_id, None)
    assert async_panel_exists(hass, DOMAIN)
    await hass.config_entries.async_remove(entry_id)
    assert not async_panel_exists(hass, DOMAIN)


async def test_card(
    hass: HomeAssistant,
    entry_with_car: MockConfigEntry,
    hass_client: ClientSessionGenerator,
) -> None:
    """Test that dashboards load the card as long as the integration is in use."""
    (url,) = hass.data[DATA_EXTRA_MODULE_URL].urls
    client = await hass_client()
    response = await client.get(url)
    assert response.status == 200
    assert "refuel-card" in await response.text()

    entry_id = entry_with_car.entry_id
    assert await hass.config_entries.async_reload(entry_id)
    assert hass.data[DATA_EXTRA_MODULE_URL].urls == {url}
    await hass.config_entries.async_set_disabled_by(entry_id, ConfigEntryDisabler.USER)
    assert not hass.data[DATA_EXTRA_MODULE_URL].urls
    await hass.config_entries.async_set_disabled_by(entry_id, None)
    assert hass.data[DATA_EXTRA_MODULE_URL].urls == {url}
    await hass.config_entries.async_remove(entry_id)
    assert not hass.data[DATA_EXTRA_MODULE_URL].urls


async def test_edit_log(
    hass: HomeAssistant,
    entry_with_car: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    hass_storage: dict[str, Any],
) -> None:
    """Test adding, changing and deleting entries while the page is open."""
    client = await hass_ws_client()
    vehicle = await _subscribe(client)
    vehicle_id = vehicle["vehicle_id"]
    assert vehicle["quantity_unit"] == "kWh"
    assert vehicle["entries"] == []

    async def save(entry: dict[str, Any], **kwargs: Any) -> dict[str, Any]:
        """Save an entry and return the vehicle afterwards."""
        await client.send_json_auto_id(
            {
                "type": "refuel/entry/save",
                "entry": {"vehicle_id": vehicle_id, **entry},
                **kwargs,
            }
        )
        vehicle = await _receive_vehicle(client)
        assert (await client.receive_json())["success"]
        return vehicle

    vehicle = await save(CHARGE)
    first = vehicle["entries"][0]
    assert first == {
        **CHARGE,
        "vehicle_id": vehicle_id,
        "entry_id": first["entry_id"],
        "is_home": None,
        "consumption": None,
    }
    vehicle = await save(WASH)
    vehicle = await save({**CHARGE, "date": "2026-06-01", "odometer": 1200})
    assert [entry["entry_type"] for entry in vehicle["entries"]] == [
        "energy",
        "car_wash",
        "energy",
    ]
    assert vehicle["entries"][0]["consumption"] == pytest.approx(20)
    assert vehicle["months"][0]["month"] == "2026-05"
    assert vehicle["months"][0]["distance"] == 200
    assert vehicle["months"][0]["car_wash_cost"] == 12
    assert hass.states.get("sensor.stromer_odometer").state == "1200.0"

    vehicle = await save({**CHARGE, "cost": 20}, entry_id=first["entry_id"])
    assert len(vehicle["entries"]) == 3
    assert vehicle["entries"][2]["entry_id"] == first["entry_id"]
    assert vehicle["statistics"]["energy_cost"] == 35.2

    delete = {"type": "refuel/entry/delete", "entry_id": first["entry_id"]}
    await client.send_json_auto_id(delete)
    assert len((await _receive_vehicle(client))["entries"]) == 2
    assert (await client.receive_json())["success"]
    assert len(hass_storage[DOMAIN]["data"]["entries"]) == 2

    # Somebody else has deleted the entry in the meantime.
    save_deleted = {
        "type": "refuel/entry/save",
        "entry": {"vehicle_id": vehicle_id, **CHARGE},
        "entry_id": first["entry_id"],
    }
    for message in (delete, save_deleted):
        await client.send_json_auto_id(message)
        assert (await client.receive_json())["error"]["code"] == "not_found"


async def test_assign_places(
    hass: HomeAssistant,
    entry_with_car: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    hass_storage: dict[str, Any],
) -> None:
    """Test setting for several charges if they were at home."""
    coordinator = entry_with_car.runtime_data
    vehicle_id = next(iter(entry_with_car.subentries))
    # Entries of earlier versions do not have the field.
    stored = [
        {"entry_id": entry_id, "vehicle_id": vehicle_id, **values}
        for entry_id, values in (
            ("home", CHARGE),
            ("away", CHARGE),
            ("open", CHARGE),
            ("wash", WASH),
        )
    ]
    await coordinator.async_add_entries(LogEntry.from_dict(item) for item in stored)
    client = await hass_ws_client()
    assign = {
        "type": "refuel/entry/assign_place",
        "home": ["home", "wash", "deleted"],
        "away": ["away"],
    }
    await client.send_json_auto_id(assign)
    assert (await client.receive_json())["success"]
    expected = {"home": True, "away": False, "open": None, "wash": None}
    assert {
        entry["entry_id"]: entry["is_home"]
        for entry in hass_storage[DOMAIN]["data"]["entries"]
    } == expected

    await hass.config_entries.async_unload(entry_with_car.entry_id)
    await client.send_json_auto_id(assign)
    assert (await client.receive_json())["error"]["code"] == "not_loaded"


@pytest.mark.parametrize(
    "changes",
    [
        {"odometer": None},
        {"quantity": -1},
        {"level_after": 101},
        {"is_home": "yes"},
        {"date": "2026-02-30"},
        {"entry_type": "unknown"},
        # Only fills have a quantity.
        {"entry_type": "car_wash"},
    ],
)
async def test_invalid_entries(
    hass: HomeAssistant,
    entry_with_car: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    changes: dict[str, Any],
) -> None:
    """Test that invalid entries are not saved."""
    client = await hass_ws_client()
    entry = {"vehicle_id": next(iter(entry_with_car.subentries)), **CHARGE, **changes}
    await client.send_json_auto_id({"type": "refuel/entry/save", "entry": entry})
    assert (await client.receive_json())["error"]["code"] == "invalid_format"
    assert entry_with_car.runtime_data.entries == []


async def test_reload_while_open(
    hass: HomeAssistant,
    entry_with_car: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
) -> None:
    """Test that an open page survives a reload and gets the changes."""
    client = await hass_ws_client()
    vehicle = await _subscribe(client)
    entry = {"vehicle_id": "unknown", **WASH}
    save = {"type": "refuel/entry/save", "entry": entry}
    await client.send_json_auto_id(save)
    assert (await client.receive_json())["error"]["code"] == "not_found"

    await hass.config_entries.async_unload(entry_with_car.entry_id)
    for message in (save, {"type": "refuel/entry/delete", "entry_id": "unknown"}):
        await client.send_json_auto_id(message)
        assert (await client.receive_json())["error"]["code"] == "not_loaded"
    await hass.config_entries.async_setup(entry_with_car.entry_id)
    assert await _receive_vehicle(client) == vehicle

    subentry = entry_with_car.subentries[vehicle["vehicle_id"]]
    hass.config_entries.async_update_subentry(
        entry_with_car, subentry, data={**subentry.data, "name": "Neu"}
    )
    await hass.async_block_till_done()
    assert (await _receive_vehicle(client))["name"] == "Neu"


async def test_picture(
    hass: HomeAssistant,
    entry_with_car: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    hass_storage: dict[str, Any],
) -> None:
    """Test the picture of a vehicle from saving to removing the vehicle."""
    client = await hass_ws_client()
    vehicle = await _subscribe(client)
    assert vehicle["picture_hash"] is None
    vehicle_id = vehicle["vehicle_id"]
    get = {"type": "refuel/picture/get", "vehicle_id": vehicle_id}
    save = {"type": "refuel/picture/set", "vehicle_id": vehicle_id}
    picture = b64encode(b"\xff\xd8\xff made up").decode()

    async def set_picture(value: str | None) -> dict[str, Any]:
        """Set the picture and return the vehicle afterwards."""
        await client.send_json_auto_id({**save, "picture": value})
        vehicle = await _receive_vehicle(client)
        assert (await client.receive_json())["success"]
        return vehicle

    assert (await set_picture(picture))["picture_hash"]
    assert await hass.config_entries.async_reload(entry_with_car.entry_id)
    assert (await _receive_vehicle(client))["picture_hash"]
    await client.send_json_auto_id(get)
    assert (await client.receive_json())["result"] == {"picture": picture}

    svg = b64encode(b"<svg/>").decode()
    for invalid in ("?", svg, "A" * 1_000_001, 1):
        await client.send_json_auto_id({**save, "picture": invalid})
        assert (await client.receive_json())["error"]["code"] == "invalid_format"
    await client.send_json_auto_id({**get, "vehicle_id": "unknown"})
    assert (await client.receive_json())["error"]["code"] == "not_found"

    assert (await set_picture(None))["picture_hash"] is None
    await set_picture(picture)
    hass.config_entries.async_remove_subentry(entry_with_car, vehicle_id)
    await hass.async_block_till_done()
    assert hass_storage["refuel.pictures"]["data"] == {}
    await hass.config_entries.async_remove(entry_with_car.entry_id)
    assert "refuel.pictures" not in hass_storage


async def test_picture_needs_admin(
    hass: HomeAssistant,
    entry_with_car: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    hass_read_only_access_token: str,
) -> None:
    """Test that only administrators change pictures, like the vehicles."""
    client = await hass_ws_client(hass, hass_read_only_access_token)
    vehicle_id = next(iter(entry_with_car.subentries))
    await client.send_json_auto_id(
        {"type": "refuel/picture/set", "vehicle_id": vehicle_id, "picture": None}
    )
    assert (await client.receive_json())["error"]["code"] == "unauthorized"


async def test_users(
    hass: HomeAssistant,
    entry_with_car: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    hass_read_only_user: MockUser,
    hass_read_only_access_token: str,
) -> None:
    """Test assigning a vehicle, which marks it for the user and hides nothing."""
    admin = await hass_ws_client()
    other = await hass_ws_client(hass, hass_read_only_access_token)
    assert not (await _subscribe(admin))["is_own"]
    assert not (await _subscribe(other))["is_own"]

    vehicle_id = next(iter(entry_with_car.subentries))
    subentries = hass.config_entries.subentries
    system_user = await hass.auth.async_create_system_user("System")
    deleted_user = await hass.auth.async_create_user("Deleted")

    async def assign(users: list[str], expected: list[str]) -> None:
        """Change the vehicle through its form, which suggests the current users."""
        result = await subentries.async_init(
            (entry_with_car.entry_id, "vehicle"),
            context={"source": SOURCE_RECONFIGURE, "subentry_id": vehicle_id},
        )
        ((key, selector),) = [
            item for item in result["data_schema"].schema.items() if item[0] == "users"
        ]
        assert key.description["suggested_value"] == expected
        options = {option["value"] for option in selector.config["options"]}
        assert hass_read_only_user.id in options
        # Home Assistant has created this one for itself.
        assert system_user.id not in options
        data = {"name": "Stromer", "energy_type": "petrol", "users": users}
        result = await subentries.async_configure(result["flow_id"], data)
        assert result["reason"] == "reconfigure_successful"
        await hass.async_block_till_done()

    await assign([hass_read_only_user.id, deleted_user.id], [])
    assert not (await _receive_vehicle(admin))["is_own"]
    assert (await _receive_vehicle(other))["is_own"]

    await hass.auth.async_remove_user(deleted_user)
    await assign([], [hass_read_only_user.id])
    assert not (await _receive_vehicle(other))["is_own"]
    assert "users" not in entry_with_car.subentries[vehicle_id].data
