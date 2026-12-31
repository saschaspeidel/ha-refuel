"""Sensors of the Refuel integration.

Author: Sascha Speidel
Created: 2026-12-31
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import override

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    UnitOfEnergy,
    UnitOfEnergyDistance,
    UnitOfLength,
    UnitOfMass,
    UnitOfVolume,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import RefuelConfigEntry, RefuelCoordinator
from .models import EnergyType, Vehicle
from .statistics import VehicleStatistics

# The entities only read from the coordinator.
PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True, slots=True)
class EnergyUnits:
    """Units that depend on what a vehicle is filled with."""

    quantity: str
    quantity_device_class: SensorDeviceClass
    consumption: str
    # Home Assistant has a device class for electric consumption only.
    consumption_device_class: SensorDeviceClass | None = None


LITRES = EnergyUnits(
    quantity=UnitOfVolume.LITERS,
    quantity_device_class=SensorDeviceClass.VOLUME,
    consumption="L/100km",
)
KILOGRAMS = EnergyUnits(
    quantity=UnitOfMass.KILOGRAMS,
    quantity_device_class=SensorDeviceClass.WEIGHT,
    consumption="kg/100km",
)
KILOWATT_HOURS = EnergyUnits(
    quantity=UnitOfEnergy.KILO_WATT_HOUR,
    quantity_device_class=SensorDeviceClass.ENERGY,
    consumption=UnitOfEnergyDistance.KILO_WATT_HOUR_PER_100_KM,
    consumption_device_class=SensorDeviceClass.ENERGY_DISTANCE,
)
ENERGY_UNITS = {
    EnergyType.PETROL: LITRES,
    EnergyType.DIESEL: LITRES,
    EnergyType.LPG: LITRES,
    EnergyType.CNG: KILOGRAMS,
    EnergyType.HYDROGEN: KILOGRAMS,
    EnergyType.ELECTRICITY: KILOWATT_HOURS,
}


@dataclass(frozen=True, kw_only=True)
class RefuelSensorDescription(SensorEntityDescription):
    """Describe a Refuel sensor."""

    value_fn: Callable[[VehicleStatistics], float | date | None]


def _create_descriptions(
    energy_type: EnergyType, currency: str
) -> tuple[RefuelSensorDescription, ...]:
    """Return the sensors of a vehicle with the units that apply to it."""
    units = ENERGY_UNITS[energy_type]
    return (
        RefuelSensorDescription(
            key="odometer",
            translation_key="odometer",
            device_class=SensorDeviceClass.DISTANCE,
            state_class=SensorStateClass.TOTAL,
            native_unit_of_measurement=UnitOfLength.KILOMETERS,
            suggested_display_precision=0,
            value_fn=lambda statistics: statistics.odometer,
        ),
        RefuelSensorDescription(
            key="distance",
            translation_key="distance",
            device_class=SensorDeviceClass.DISTANCE,
            state_class=SensorStateClass.TOTAL,
            native_unit_of_measurement=UnitOfLength.KILOMETERS,
            suggested_display_precision=0,
            value_fn=lambda statistics: statistics.distance,
        ),
        RefuelSensorDescription(
            key="quantity",
            translation_key="quantity",
            device_class=units.quantity_device_class,
            state_class=SensorStateClass.TOTAL,
            native_unit_of_measurement=units.quantity,
            suggested_display_precision=1,
            value_fn=lambda statistics: statistics.quantity,
        ),
        RefuelSensorDescription(
            key="energy_cost",
            translation_key="energy_cost",
            device_class=SensorDeviceClass.MONETARY,
            state_class=SensorStateClass.TOTAL,
            native_unit_of_measurement=currency,
            suggested_display_precision=2,
            value_fn=lambda statistics: statistics.energy_cost,
        ),
        RefuelSensorDescription(
            key="car_wash_cost",
            translation_key="car_wash_cost",
            device_class=SensorDeviceClass.MONETARY,
            state_class=SensorStateClass.TOTAL,
            native_unit_of_measurement=currency,
            suggested_display_precision=2,
            value_fn=lambda statistics: statistics.car_wash_cost,
        ),
        RefuelSensorDescription(
            key="tyre_change_cost",
            translation_key="tyre_change_cost",
            device_class=SensorDeviceClass.MONETARY,
            state_class=SensorStateClass.TOTAL,
            native_unit_of_measurement=currency,
            suggested_display_precision=2,
            value_fn=lambda statistics: statistics.tyre_change_cost,
        ),
        RefuelSensorDescription(
            key="cost_per_km",
            translation_key="cost_per_km",
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=f"{currency}/{UnitOfLength.KILOMETERS}",
            suggested_display_precision=3,
            value_fn=lambda statistics: statistics.cost_per_km,
        ),
        RefuelSensorDescription(
            key="last_price",
            translation_key="last_price",
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=f"{currency}/{units.quantity}",
            suggested_display_precision=3,
            value_fn=lambda statistics: statistics.last_price,
        ),
        RefuelSensorDescription(
            key="last_fill",
            translation_key="last_fill",
            device_class=SensorDeviceClass.DATE,
            value_fn=lambda statistics: statistics.last_fill,
        ),
        RefuelSensorDescription(
            key="average_consumption",
            translation_key="average_consumption",
            device_class=units.consumption_device_class,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=units.consumption,
            suggested_display_precision=1,
            value_fn=lambda statistics: statistics.average_consumption,
        ),
        RefuelSensorDescription(
            key="recent_consumption",
            translation_key="recent_consumption",
            device_class=units.consumption_device_class,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=units.consumption,
            suggested_display_precision=1,
            value_fn=lambda statistics: statistics.recent_consumption,
        ),
        RefuelSensorDescription(
            key="last_consumption",
            translation_key="last_consumption",
            device_class=units.consumption_device_class,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=units.consumption,
            suggested_display_precision=1,
            # Electric cars are rarely charged to 100 %, so a single charge is
            # misleading unless the battery level was recorded.
            entity_registry_enabled_default=energy_type is not EnergyType.ELECTRICITY,
            value_fn=lambda statistics: statistics.last_consumption,
        ),
    )


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RefuelConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors of all vehicles that are in use."""
    coordinator = entry.runtime_data
    for vehicle in coordinator.vehicles.values():
        if vehicle.archived:
            continue
        async_add_entities(
            (
                RefuelSensor(coordinator, vehicle, description)
                for description in _create_descriptions(
                    vehicle.energy_type, hass.config.currency
                )
            ),
            config_subentry_id=vehicle.vehicle_id,
        )


class RefuelSensor(CoordinatorEntity[RefuelCoordinator], SensorEntity):
    """A figure of a vehicle."""

    _attr_has_entity_name = True
    entity_description: RefuelSensorDescription

    def __init__(
        self,
        coordinator: RefuelCoordinator,
        vehicle: Vehicle,
        description: RefuelSensorDescription,
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        self.entity_description = description
        self._vehicle_id = vehicle.vehicle_id
        self._attr_unique_id = f"{vehicle.vehicle_id}_{description.key}"
        # The device itself is created during the setup of the config entry.
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, vehicle.vehicle_id)})

    @property
    @override
    def native_value(self) -> float | date | None:
        """Return the value of the sensor."""
        return self.entity_description.value_fn(self.coordinator.data[self._vehicle_id])
