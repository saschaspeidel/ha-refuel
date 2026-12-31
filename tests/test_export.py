"""Test the action, the errors of the download and the diagnostics."""

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator

from custom_components.refuel.const import DOMAIN
from custom_components.refuel.diagnostics import async_get_config_entry_diagnostics
from homeassistant.config_entries import ConfigSubentryData
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr


@pytest.fixture
async def entry_with_vehicles(hass: HomeAssistant) -> MockConfigEntry:
    """Return a config entry with a car in use and an archived one."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        subentries_data=[
            ConfigSubentryData(
                subentry_type="vehicle",
                title=name,
                unique_id=None,
                data={
                    "name": name,
                    "license_plate": "X-Y 1",
                    "energy_type": "diesel",
                    "archived": archived,
                },
            )
            for name, archived in (("Neu", False), ("Alt", True))
        ],
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _export(hass: HomeAssistant, **data: object) -> str:
    """Call the action and return the content."""
    response = await hass.services.async_call(
        DOMAIN, "export_log", data, blocking=True, return_response=True
    )
    assert response["file_name"].endswith(".csv")
    return response["content"]


async def test_action(
    hass: HomeAssistant, entry_with_vehicles: MockConfigEntry
) -> None:
    """Test exporting all vehicles and only the archived one."""
    content = await _export(hass)
    assert "\nNeu," in content
    assert "\nAlt," in content

    device = next(
        device
        for device in dr.async_entries_for_config_entry(
            dr.async_get(hass), entry_with_vehicles.entry_id
        )
        if device.name == "Alt"
    )
    content = await _export(hass, device_id=device.id)
    assert "\nNeu," not in content
    assert "\nAlt," in content

    with pytest.raises(ServiceValidationError) as err:
        await _export(hass, device_id="unknown")
    assert err.value.translation_key == "unknown_vehicle"

    await hass.config_entries.async_unload(entry_with_vehicles.entry_id)
    with pytest.raises(ServiceValidationError) as err:
        await _export(hass)
    assert err.value.translation_key == "not_loaded"


async def test_download_errors(
    hass: HomeAssistant,
    entry_with_vehicles: MockConfigEntry,
    hass_client: ClientSessionGenerator,
) -> None:
    """Test downloads that are not possible."""
    client = await hass_client()
    url = "/api/refuel/export"
    assert (await client.get(url)).status == 200
    assert (await client.get(url, params={"vehicle": "unknown"})).status == 404
    await hass.config_entries.async_unload(entry_with_vehicles.entry_id)
    assert (await client.get(url)).status == 503


async def test_diagnostics(
    hass: HomeAssistant, entry_with_vehicles: MockConfigEntry
) -> None:
    """Test that names and license plates are redacted."""
    result = await async_get_config_entry_diagnostics(hass, entry_with_vehicles)
    assert len(result["vehicles"]) == 2
    assert result["vehicles"][0]["config"]["energy_type"] == "diesel"
    assert "X-Y 1" not in str(result)
    assert "Neu" not in str(result)
