"""Test the flows, and through them the sensors, the storage and the export."""

import asyncio
from collections.abc import Callable
from typing import Any
from unittest.mock import patch

from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator

from custom_components.refuel.const import DOMAIN
from homeassistant.config_entries import SOURCE_RECONFIGURE, SOURCE_USER, FlowType
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.storage import Store

type Upload = Callable[[bytes], str]
PETROL = {"name": "Benziner", "energy_type": "petrol", "archived": False}
ELECTRIC = {
    "name": "Stromer",
    "license_plate": "X-Y 1",
    "energy_type": "electricity",
    "capacity": 77,
    "archived": False,
}


async def _start_import(
    hass: HomeAssistant, entry: MockConfigEntry, file_id: str
) -> dict[str, Any]:
    """Upload a file."""
    options = hass.config_entries.options
    result = await options.async_init(entry.entry_id)
    if result["type"] is FlowResultType.MENU:
        result = await options.async_configure(
            result["flow_id"], {"next_step_id": "import_file"}
        )
    assert result["step_id"] == "import_file"
    return await options.async_configure(result["flow_id"], {"file": file_id})


async def _import_demo(
    hass: HomeAssistant, entry: MockConfigEntry, file_id: str
) -> None:
    """Import both vehicles of the GasManager file."""
    options = hass.config_entries.options
    result = await _start_import(hass, entry, file_id)
    flow_id = result["flow_id"]
    assert result["step_id"] == "vehicles"
    result = await options.async_configure(
        flow_id, {"vehicles": ["Demo Benziner", "Demo Stromer"]}
    )
    for vehicle in (PETROL, ELECTRIC):
        assert result["step_id"] == "new_vehicle"
        result = await options.async_configure(flow_id, vehicle)
    assert result["step_id"] == "confirm"
    assert result["description_placeholders"] == {
        "new": "6",
        "known": "0",
        "unsupported": "1",
        "cost": "186.10",
        "currency": "EUR",
        "distance": "2000",
    }
    result = await options.async_configure(flow_id, {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()


async def test_setup_with_import(hass: HomeAssistant) -> None:
    """Test that the setup continues with the import."""
    flow = hass.config_entries.flow
    result = await flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.MENU
    result = await flow.async_configure(
        result["flow_id"], {"next_step_id": "start_import"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    flow_type, flow_id = result["next_flow"]
    assert flow_type is FlowType.OPTIONS_FLOW
    options_flow = hass.config_entries.options.async_get(flow_id)
    assert options_flow["step_id"] == "import_file"

    result = await flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["reason"] == "single_instance_allowed"


async def test_setup_empty(hass: HomeAssistant) -> None:
    """Test the setup without an import."""
    flow = hass.config_entries.flow
    result = await flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await flow.async_configure(
        result["flow_id"], {"next_step_id": "start_empty"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert "next_flow" not in result


async def test_import(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    upload: Upload,
    gasmanager_file: bytes,
) -> None:
    """Test an import, the resulting sensors and importing again."""
    hass.config.currency = "EUR"
    await _import_demo(hass, config_entry, upload(gasmanager_file))
    assert [subentry.title for subentry in config_entry.subentries.values()] == [
        "Benziner",
        "Stromer (X-Y 1)",
    ]

    expected = {
        "sensor.benziner_odometer": ("11600.0", "km"),
        "sensor.benziner_distance_driven": ("1600.0", "km"),
        "sensor.benziner_total_filled": ("96.0", "L"),
        "sensor.benziner_energy_costs": ("154.5", "EUR"),
        "sensor.benziner_car_wash_costs": ("0.0", "EUR"),
        "sensor.benziner_energy_costs_per_km": ("0.0965625", "EUR/km"),
        "sensor.benziner_last_price": ("1.75", "EUR/L"),
        "sensor.benziner_last_fill": ("2024-04-02", None),
        "sensor.benziner_last_consumption": ("5.2", "L/100km"),
        "sensor.stromer_total_filled": ("70.0", "kWh"),
        "sensor.stromer_last_price": ("0.63", "EUR/kWh"),
    }
    for entity_id, (value, unit) in expected.items():
        state = hass.states.get(entity_id)
        assert state is not None, entity_id
        assert (state.state, state.attributes.get("unit_of_measurement")) == (
            value,
            unit,
        ), entity_id
    # A single charge says little, so this sensor is disabled for electric cars.
    assert hass.states.get("sensor.stromer_last_consumption") is None

    # The log is still there after a restart of the integration.
    assert await hass.config_entries.async_reload(config_entry.entry_id)
    assert len(config_entry.runtime_data.entries) == 6

    # The vehicles are recognised and only the new entry is added.
    content = (
        gasmanager_file + b"01.06.24;Demo Stromer;Kraftstoff;3,8;0,38;10;401;451;50;;"
    )
    options = hass.config_entries.options
    result = await _start_import(hass, config_entry, upload(content))
    result = await options.async_configure(
        result["flow_id"], {"vehicles": ["Demo Benziner", "Demo Stromer"]}
    )
    assert result["step_id"] == "confirm"
    assert result["description_placeholders"]["new"] == "1"
    assert result["description_placeholders"]["known"] == "6"
    await options.async_configure(result["flow_id"], {})
    await hass.async_block_till_done()
    assert hass.states.get("sensor.stromer_odometer").state == "451.0"


async def test_import_with_slow_storage(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    upload: Upload,
    gasmanager_file: bytes,
) -> None:
    """Test that all new vehicles are set up at once.

    Reloading after every single vehicle would miss some of them.
    """
    load = Store.async_load
    vehicles_at_load = []

    async def slow_load(self: Store[Any]) -> Any:
        """Give other tasks the chance to run, like reading from a disk does."""
        # The pictures are loaded as well, but once per setup is enough to count.
        if self.key == DOMAIN:
            vehicles_at_load.append(len(config_entry.subentries))
        await asyncio.sleep(0.01)
        return await load(self)

    with patch.object(Store, "async_load", slow_load):
        await _import_demo(hass, config_entry, upload(gasmanager_file))
    assert vehicles_at_load == [2]
    assert set(config_entry.runtime_data.vehicles) == set(config_entry.subentries)


async def test_import_into_existing_vehicle(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    upload: Upload,
    gasmanager_file: bytes,
) -> None:
    """Test assigning a vehicle of the file to an existing one."""
    subentries = hass.config_entries.subentries
    handler = (config_entry.entry_id, "vehicle")
    result = await subentries.async_init(handler, context={"source": SOURCE_USER})
    result = await subentries.async_configure(result["flow_id"], {"name": " "})
    assert result["errors"] == {
        "name": "name_required",
        "energy_type": "energy_type_required",
    }
    result = await subentries.async_configure(result["flow_id"], PETROL)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    vehicle_id = next(iter(config_entry.subentries))

    options = hass.config_entries.options
    result = await _start_import(hass, config_entry, upload(gasmanager_file))
    flow_id = result["flow_id"]
    result = await options.async_configure(flow_id, {"vehicles": []})
    assert result["errors"] == {"vehicles": "no_vehicle_selected"}
    result = await options.async_configure(
        flow_id, {"vehicles": ["Demo Benziner", "Demo Stromer"]}
    )
    assert result["step_id"] == "target"
    result = await options.async_configure(flow_id, {"target": vehicle_id})
    assert result["step_id"] == "target"
    result = await options.async_configure(flow_id, {"target": "new"})
    assert result["step_id"] == "new_vehicle"
    result = await options.async_configure(flow_id, ELECTRIC | {"name": " "})
    assert result["errors"] == {"name": "name_required"}
    result = await options.async_configure(flow_id, ELECTRIC)
    await options.async_configure(flow_id, {})
    await hass.async_block_till_done()

    assert len(config_entry.subentries) == 2
    assert config_entry.subentries[vehicle_id].data["import_name"] == "Demo Benziner"
    # Without a start the distance counts from the first entry.
    assert hass.states.get("sensor.benziner_distance_driven").state == "1100.0"


async def test_import_errors(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    upload: Upload,
    gasmanager_file: bytes,
) -> None:
    """Test files that cannot be imported."""
    result = await _start_import(hass, config_entry, upload(b"nothing"))
    assert result["errors"] == {"file": "unsupported_file"}
    options = hass.config_entries.options

    broken = gasmanager_file.replace(b"15.03.24", b"32.03.24", 1)
    result = await options.async_configure(result["flow_id"], {"file": upload(broken)})
    assert result["errors"] == {"file": "invalid_row"}
    assert result["description_placeholders"] == {"line": "3"}

    header = gasmanager_file.splitlines()[0]
    result = await options.async_configure(result["flow_id"], {"file": upload(header)})
    assert result["errors"] == {"file": "no_entries"}

    # The dialog stays open while the integration is unloaded.
    result = await options.async_configure(
        result["flow_id"], {"file": upload(gasmanager_file)}
    )
    await options.async_configure(result["flow_id"], {"vehicles": ["Demo Benziner"]})
    await hass.config_entries.async_unload(config_entry.entry_id)
    result = await options.async_configure(result["flow_id"], PETROL)
    assert result["reason"] == "not_loaded"
    result = await options.async_init(config_entry.entry_id)
    assert result["reason"] == "not_loaded"


async def test_import_into_deleted_vehicle(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    upload: Upload,
    gasmanager_file: bytes,
) -> None:
    """Test that nothing is imported if the vehicle was deleted meanwhile."""
    await _import_demo(hass, config_entry, upload(gasmanager_file))
    vehicle_id = next(iter(config_entry.subentries))
    result = await _start_import(hass, config_entry, upload(gasmanager_file))
    options = hass.config_entries.options
    result = await options.async_configure(
        result["flow_id"], {"vehicles": ["Demo Benziner"]}
    )
    assert result["step_id"] == "confirm"
    hass.config_entries.async_remove_subentry(config_entry, vehicle_id)
    await hass.async_block_till_done()
    count = len(config_entry.runtime_data.entries)
    result = await options.async_configure(result["flow_id"], {})
    assert result["reason"] == "vehicles_changed"
    assert len(config_entry.runtime_data.entries) == count


async def test_change_energy_type(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    upload: Upload,
    gasmanager_file: bytes,
) -> None:
    """Test that only the entity for the current kind of suggestions is kept."""
    await _import_demo(hass, config_entry, upload(gasmanager_file))
    vehicle_id = next(iter(config_entry.subentries))
    entity_registry = er.async_get(hass)

    def list_events() -> list[str]:
        """Return the unique IDs of the event entities of the vehicle."""
        return [
            entity.unique_id
            for entity in er.async_entries_for_config_entry(
                entity_registry, config_entry.entry_id
            )
            if entity.domain == "event" and entity.config_subentry_id == vehicle_id
        ]

    assert list_events() == [f"{vehicle_id}_fill_suggestion"]
    count = len(entity_registry.entities)
    subentry = config_entry.subentries[vehicle_id]
    hass.config_entries.async_update_subentry(
        config_entry, subentry, data={**subentry.data, "energy_type": "electricity"}
    )
    await hass.async_block_till_done()
    assert list_events() == [f"{vehicle_id}_charge_suggestion"]
    # The sensors stay the same.
    assert len(entity_registry.entities) == count


async def test_archive_change_and_remove(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    upload: Upload,
    gasmanager_file: bytes,
    hass_storage: dict[str, Any],
) -> None:
    """Test the life of a vehicle after the import."""
    await _import_demo(hass, config_entry, upload(gasmanager_file))
    petrol_id, electric_id = config_entry.subentries
    entity_registry = er.async_get(hass)
    device_registry = dr.async_get(hass)

    subentries = hass.config_entries.subentries
    context = {"source": SOURCE_RECONFIGURE, "subentry_id": petrol_id}
    handler = (config_entry.entry_id, "vehicle")
    result = await subentries.async_init(handler, context=context)
    result = await subentries.async_configure(result["flow_id"], PETROL | {"name": " "})
    assert result["errors"] == {"name": "name_required"}
    changed = PETROL | {"name": "Verkauft", "archived": True}
    result = await subentries.async_configure(result["flow_id"], changed)
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()

    # The sensors are gone, the device, the log and the import name are kept.
    assert config_entry.subentries[petrol_id].data["import_name"] == "Demo Benziner"
    entities = er.async_entries_for_config_entry(entity_registry, config_entry.entry_id)
    assert {entity.config_subentry_id for entity in entities} == {electric_id}
    devices = dr.async_entries_for_config_entry(device_registry, config_entry.entry_id)
    assert {device.name for device in devices} == {"Verkauft", "Stromer"}
    assert len(config_entry.runtime_data.entries) == 6

    # Removing a vehicle deletes its log only.
    hass.config_entries.async_remove_subentry(config_entry, petrol_id)
    await hass.async_block_till_done()
    stored = hass_storage[DOMAIN]["data"]["entries"]
    assert {entry["vehicle_id"] for entry in stored} == {electric_id}

    await hass.config_entries.async_remove(config_entry.entry_id)
    assert DOMAIN not in hass_storage


async def test_export_and_restore(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    upload: Upload,
    gasmanager_file: bytes,
    hass_client_no_auth: ClientSessionGenerator,
) -> None:
    """Test that a downloaded file brings back removed vehicles."""
    await _import_demo(hass, config_entry, upload(gasmanager_file))
    before = {
        subentry_id: dict(subentry.data)
        for subentry_id, subentry in config_entry.subentries.items()
    }
    options = hass.config_entries.options
    result = await options.async_init(config_entry.entry_id)
    flow_id = result["flow_id"]
    result = await options.async_configure(flow_id, {"next_step_id": "export"})
    result = await options.async_configure(flow_id, {"vehicles": []})
    assert result["errors"] == {"vehicles": "no_vehicle_selected"}
    result = await options.async_configure(flow_id, {"vehicles": list(before)})
    assert result["reason"] == "export_ready"

    client = await hass_client_no_auth()
    url = result["description_placeholders"]["link"].split('"')[1]
    assert (await client.get(url.partition("?")[0])).status == 401
    response = await client.get(url)
    assert response.status == 200
    assert "attachment" in response.headers["Content-Disposition"]
    content = await response.read()

    for subentry_id in before:
        hass.config_entries.async_remove_subentry(config_entry, subentry_id)
    await hass.async_block_till_done()
    assert config_entry.runtime_data.entries == []

    result = await _start_import(hass, config_entry, upload(content))
    result = await options.async_configure(
        result["flow_id"], {"vehicles": list(before)}
    )
    # Nothing has to be entered again.
    assert result["step_id"] == "confirm"
    await options.async_configure(result["flow_id"], {})
    await hass.async_block_till_done()
    assert {
        subentry_id: dict(subentry.data)
        for subentry_id, subentry in config_entry.subentries.items()
    } == before
    assert len(config_entry.runtime_data.entries) == 6
    assert hass.states.get("sensor.benziner_energy_costs").state == "154.5"

    # The same file again adds nothing.
    result = await _start_import(hass, config_entry, upload(content))
    result = await options.async_configure(
        result["flow_id"], {"vehicles": list(before)}
    )
    assert result["description_placeholders"]["new"] == "0"
