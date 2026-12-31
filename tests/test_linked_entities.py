"""Test the repairs for linked entities that do not exist."""

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.refuel.const import DOMAIN
from homeassistant.config_entries import ConfigSubentryData
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, HomeAssistant
from homeassistant.helpers import entity_registry as er, issue_registry as ir

ZONE = "zone.station"
PRICE = "sensor.station_super"


@pytest.fixture
def entry(hass: HomeAssistant) -> MockConfigEntry:
    """Return a config entry with a station and an archived car."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        subentries_data=[
            ConfigSubentryData(
                subentry_type="station",
                title="Station",
                unique_id=None,
                data={"zone": ZONE, "petrol_price_entity": PRICE},
            ),
            ConfigSubentryData(
                subentry_type="vehicle",
                title="Oldie",
                unique_id=None,
                data={
                    "name": "Oldie",
                    "energy_type": "electricity",
                    "archived": True,
                    "charging_entity": "sensor.gone",
                },
            ),
        ],
    )
    entry.add_to_hass(hass)
    return entry


async def test_missing_entities(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Test that the issue follows the entities."""
    issues = ir.async_get(hass).issues
    hass.set_state(CoreState.starting)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert not issues

    hass.states.async_set(ZONE, "0")
    # It exists, but its integration has not created it yet.
    registry = er.async_get(hass)
    registry.async_get_or_create(
        "sensor", "demo", "1", suggested_object_id="station_super"
    )
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()
    assert not issues

    hass.states.async_set(PRICE, "1.7")
    await hass.async_block_till_done()
    registry.async_remove(PRICE)
    hass.states.async_remove(PRICE)
    await hass.async_block_till_done()
    (issue,) = issues.values()
    assert issue.translation_key == "missing_entities"
    assert issue.translation_placeholders == {
        "name": "Station",
        "entities": f"- `{PRICE}`",
    }

    hass.states.async_set(PRICE, "unavailable")
    await hass.async_block_till_done()
    assert not issues

    hass.states.async_remove(ZONE)
    await hass.async_block_till_done()
    assert len(issues) == 1
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert not issues
