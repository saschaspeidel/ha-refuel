"""Test the mileage limit of leased cars."""

from datetime import date

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.typing import WebSocketGenerator

from custom_components.refuel.mileage import calculate_mileage
from custom_components.refuel.models import EntryType, LogEntry, MileageLimit
from homeassistant.config_entries import SOURCE_RECONFIGURE, SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

ODOMETER = "sensor.car_odometer"
# 1000 days, 30 km each.
LIMIT = MileageLimit(
    start=date(2026, 1, 1), end=date(2028, 9, 27), odometer=100, distance=30000
)
VALUES = {
    "limit_start": "2026-01-01",
    "limit_end": "2028-09-27",
    "limit_odometer": 100,
    "limit_distance": 30000,
}
VEHICLE = {
    "name": "Stromer",
    "energy_type": "electricity",
    "archived": False,
    "has_mileage_limit": True,
}


@pytest.mark.parametrize(
    ("day", "odometer", "driven", "planned", "forecast"),
    [
        # 100 days with 40 km each.
        (date(2026, 4, 11), 4100, 4000, 3000, 40000),
        # Too early for a forecast.
        (date(2026, 1, 11), 500, 400, 300, None),
        (date(2026, 1, 1), 90, 0, 0, None),
        # After the end nothing is added any more.
        (date(2029, 1, 1), 31100, 31000, 30000, 31000),
    ],
)
def test_status(
    day: date, odometer: float, driven: float, planned: float, forecast: float | None
) -> None:
    """Test the figures at different times of the contract."""
    status = calculate_mileage(LIMIT, odometer, day)
    assert (status.driven, status.planned) == (driven, planned)
    assert status.forecast == forecast


def test_monthly_left() -> None:
    """Test what can still be driven per month."""
    status = calculate_mileage(LIMIT, 3100, date(2026, 4, 11))
    assert status.monthly_left == pytest.approx(30 * 365.25 / 12)
    # The last month is not extrapolated, and too much driven leaves nothing.
    assert calculate_mileage(LIMIT, 29600, date(2028, 9, 26)).monthly_left == 500
    assert calculate_mileage(LIMIT, 40000, date(2028, 9, 26)).monthly_left == 0
    assert calculate_mileage(LIMIT, 40000, date(2028, 9, 27)).monthly_left is None
    assert calculate_mileage(LIMIT, 100, date(2025, 12, 31)) is None


@pytest.mark.freeze_time("2026-04-11 12:00:00")
async def test_flow_and_page(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
) -> None:
    """Test setting, keeping and removing the limit, and what the page gets."""
    await hass.config.async_set_time_zone("UTC")
    flows = hass.config_entries.subentries
    handler = (config_entry.entry_id, "vehicle")
    result = await flows.async_init(handler, context={"source": SOURCE_USER})
    result = await flows.async_configure(result["flow_id"], VEHICLE)
    assert (result["step_id"], result["last_step"]) == ("charging", False)
    result = await flows.async_configure(
        result["flow_id"], {"odometer_entity": ODOMETER}
    )
    assert (result["step_id"], result["last_step"]) == ("mileage_limit", True)
    result = await flows.async_configure(
        result["flow_id"], {**VALUES, "limit_end": "2026-01-01"}
    )
    assert result["errors"] == {"limit_end": "end_before_start"}
    result = await flows.async_configure(result["flow_id"], VALUES)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    (vehicle_id,) = config_entry.subentries
    assert config_entry.runtime_data.vehicles[vehicle_id].mileage_limit == LIMIT

    client = await hass_ws_client()

    async def get_vehicle() -> dict[str, object]:
        """Return the vehicle that a page receives."""
        await client.send_json_auto_id({"type": "refuel/subscribe"})
        assert (await client.receive_json())["success"]
        return (await client.receive_json())["event"]["vehicles"][0]

    vehicle = await get_vehicle()
    assert vehicle["mileage_limit"]["end"] == "2028-09-27"
    assert vehicle["mileage"] is None
    # The reading of the log is older, so the one of the car counts.
    wash = LogEntry(
        vehicle_id=vehicle_id,
        entry_type=EntryType.CAR_WASH,
        date=date(2026, 3, 1),
        cost=1,
        odometer=4100,
    )
    hass.states.async_set(ODOMETER, "4100", {"unit_of_measurement": "km"})
    await config_entry.runtime_data.async_add_entries([wash])
    client = await hass_ws_client()
    vehicle = await get_vehicle()
    assert vehicle["mileage"]["date"] == "2026-04-11"
    assert vehicle["mileage"]["forecast"] == 40000

    # The form shows the limit again. Turning it off removes it.
    context = {"source": SOURCE_RECONFIGURE, "subentry_id": vehicle_id}
    for has_limit in (True, False):
        result = await flows.async_init(handler, context=context)
        suggested = {
            key.schema: key.description["suggested_value"]
            for key in result["data_schema"].schema
            if key.description
        }
        assert suggested["has_mileage_limit"] is True
        data = {**VEHICLE, "archived": True, "has_mileage_limit": has_limit}
        result = await flows.async_configure(result["flow_id"], data)
        if has_limit:
            assert result["step_id"] == "mileage_limit"
            result = await flows.async_configure(result["flow_id"], VALUES)
        assert result["reason"] == "reconfigure_successful"
        await hass.async_block_till_done()
        data = config_entry.subentries[vehicle_id].data
        assert ("limit_distance" in data) is has_limit
        assert data["odometer_entity"] == ODOMETER
        assert "has_mileage_limit" not in data
        # Otherwise Home Assistant could not save any config entry.
        assert {type(key) for key in data} == {str}
