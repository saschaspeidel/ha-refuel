"""Test that no data is lost or left behind."""

import asyncio
from typing import Any
from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.typing import WebSocketGenerator

from custom_components.refuel.const import DOMAIN, STORAGE_KEY
from homeassistant.config_entries import ConfigEntryDisabler, ConfigSubentryData
from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

ENTRY = {
    "entry_type": "energy",
    "date": "2026-05-01",
    "odometer": 1000,
    "quantity": 40,
    "cost": 70,
}


@pytest.fixture
async def entry_with_car(hass: HomeAssistant) -> MockConfigEntry:
    """Return a config entry with a vehicle."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        subentries_data=[
            ConfigSubentryData(
                subentry_type="vehicle",
                title="Car",
                unique_id=None,
                data={"name": "Car", "energy_type": "petrol"},
            )
        ],
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_save_during_reload(
    hass: HomeAssistant,
    entry_with_car: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
) -> None:
    """Test that a reload waits until an entry is written.

    Otherwise it would read the old file, and the next change would drop the entry.
    """
    client = await hass_ws_client(hass)
    (vehicle_id,) = entry_with_car.subentries
    is_writing = asyncio.Event()
    may_write = asyncio.Event()
    original = Store.async_save

    async def save_slowly(store: Store[Any], data: Any) -> None:
        if store.key == STORAGE_KEY:
            is_writing.set()
            await may_write.wait()
        await original(store, data)

    with patch.object(Store, "async_save", save_slowly):
        await client.send_json_auto_id(
            {"type": "refuel/entry/save", "entry": {**ENTRY, "vehicle_id": vehicle_id}}
        )
        await is_writing.wait()
        reload = hass.async_create_task(
            hass.config_entries.async_reload(entry_with_car.entry_id)
        )
        # Enough for a reload that does not wait.
        await asyncio.sleep(0.2)
        may_write.set()
        assert await reload
    assert (await client.receive_json())["success"]
    assert len(entry_with_car.runtime_data.entries) == 1


async def test_remove_disabled(
    hass: HomeAssistant, hass_storage: dict[str, Any]
) -> None:
    """Test that the data is deleted if Refuel was not started since the restart."""
    hass_storage[STORAGE_KEY] = {
        "version": 1,
        "minor_version": 1,
        "key": STORAGE_KEY,
        "data": {"entries": []},
    }
    entry = MockConfigEntry(domain=DOMAIN, disabled_by=ConfigEntryDisabler.USER)
    entry.add_to_hass(hass)
    await hass.config_entries.async_remove(entry.entry_id)
    assert STORAGE_KEY not in hass_storage


@pytest.mark.parametrize("field", ["cost", "quantity", "odometer", "unit_price"])
async def test_infinite_number(
    hass: HomeAssistant,
    entry_with_car: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    field: str,
) -> None:
    """Test that a number is rejected that a file cannot contain."""
    client = await hass_ws_client(hass)
    (vehicle_id,) = entry_with_car.subentries
    await client.send_json_auto_id(
        {
            "type": "refuel/entry/save",
            "entry": {**ENTRY, "vehicle_id": vehicle_id, field: "inf"},
        }
    )
    assert (await client.receive_json())["error"]["code"] == "invalid_format"
    assert await hass.config_entries.async_reload(entry_with_car.entry_id)
