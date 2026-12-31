"""Config flow of the Refuel integration.

Author: Sascha Speidel
Created: 2026-12-31
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import replace
from types import MappingProxyType
from typing import Any, override

import probatio

from homeassistant.components.file_upload import process_uploaded_file
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentry,
    ConfigSubentryFlow,
    FlowType,
    OptionsFlow,
    SubentryFlowResult,
)
from homeassistant.const import CONF_NAME, UnitOfLength
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.selector import (
    BooleanSelector,
    FileSelector,
    FileSelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
)
from homeassistant.util.ulid import ulid_now

from .const import (
    CONF_ARCHIVED,
    CONF_CAPACITY,
    CONF_ENERGY_TYPE,
    CONF_IMPORT_NAME,
    CONF_INITIAL_ODOMETER,
    CONF_LICENSE_PLATE,
    DOMAIN,
    SUBENTRY_TYPE_VEHICLE,
)
from .coordinator import RefuelConfigEntry
from .export import async_create_download_url, create_file_name
from .file_import import parse_file
from .importer import (
    ImportedFile,
    ImportedVehicle,
    InvalidRowError,
    UnsupportedFileError,
)
from .models import EnergyType, LogEntry, Vehicle
from .statistics import calculate_statistics

CONF_FILE = "file"
CONF_TARGET = "target"
CONF_VEHICLES = "vehicles"
TARGET_NEW = "new"

STEP_IMPORT_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_FILE): FileSelector(
            FileSelectorConfig(accept=".csv,text/csv")
        )
    }
)
# Without the start odometer, because an import reads that from the file.
IMPORTED_VEHICLE_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_NAME): TextSelector(),
        probatio.Optional(CONF_LICENSE_PLATE): TextSelector(),
        # The frontend preselects the first option of required fields, which is easy
        # to miss. So this one is optional here and checked afterwards.
        probatio.Optional(CONF_ENERGY_TYPE): SelectSelector(
            SelectSelectorConfig(
                options=[energy_type.value for energy_type in EnergyType],
                translation_key=CONF_ENERGY_TYPE,
                mode=SelectSelectorMode.DROPDOWN,
            )
        ),
        probatio.Optional(CONF_CAPACITY): NumberSelector(
            NumberSelectorConfig(min=1, step="any", mode=NumberSelectorMode.BOX)
        ),
        probatio.Required(CONF_ARCHIVED, default=False): BooleanSelector(),
    }
)
VEHICLE_SCHEMA = IMPORTED_VEHICLE_SCHEMA.extend(
    {
        probatio.Optional(CONF_INITIAL_ODOMETER): NumberSelector(
            NumberSelectorConfig(
                min=0,
                step="any",
                mode=NumberSelectorMode.BOX,
                unit_of_measurement=UnitOfLength.KILOMETERS,
            )
        ),
    }
)


def _clean_vehicle_input(
    user_input: Mapping[str, Any],
) -> tuple[dict[str, Any], dict[str, str]]:
    """Return the vehicle data without surrounding spaces, and form errors."""
    data = {
        key: value.strip() if isinstance(value, str) else value
        for key, value in user_input.items()
    }
    if not data.get(CONF_LICENSE_PLATE):
        data.pop(CONF_LICENSE_PLATE, None)
    errors: dict[str, str] = {}
    if not data[CONF_NAME]:
        errors[CONF_NAME] = "name_required"
    if not data.get(CONF_ENERGY_TYPE):
        errors[CONF_ENERGY_TYPE] = "energy_type_required"
    return data, errors


def _vehicle_selector(vehicles: Iterable[tuple[str, str]]) -> SelectSelector:
    """Return a selector for several vehicles, given as value and label."""
    return SelectSelector(
        SelectSelectorConfig(
            options=[
                SelectOptionDict(value=value, label=label) for value, label in vehicles
            ],
            multiple=True,
            mode=SelectSelectorMode.LIST,
        )
    )


def _vehicle_title(data: Mapping[str, Any]) -> str:
    """Return the title of a vehicle in the list of the integration."""
    if license_plate := data.get(CONF_LICENSE_PLATE):
        return f"{data[CONF_NAME]} ({license_plate})"
    return str(data[CONF_NAME])


class RefuelConfigFlow(ConfigFlow, domain=DOMAIN):
    """Create the config entry."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize the flow."""
        self._start_import = False

    @staticmethod
    @callback
    @override
    def async_get_options_flow(config_entry: ConfigEntry) -> RefuelOptionsFlow:
        """Return the flow that imports data."""
        return RefuelOptionsFlow()

    @classmethod
    @callback
    @override
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        """Return the supported subentries."""
        return {SUBENTRY_TYPE_VEHICLE: VehicleSubentryFlow}

    @override
    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask how to start."""
        return self.async_show_menu(
            step_id="user", menu_options=["start_import", "start_empty"]
        )

    async def async_step_start_import(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Create the config entry and continue with the import."""
        self._start_import = True
        return await self.async_step_start_empty()

    async def async_step_start_empty(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Create the config entry."""
        return self.async_create_entry(title="Refuel", data={})

    @override
    async def async_on_create_entry(self, result: ConfigFlowResult) -> ConfigFlowResult:
        """Open the import right after the setup if it was chosen.

        The options flow starts with the import as long as there are no vehicles.
        """
        if (
            self._start_import
            and (entry := result["result"]).state is ConfigEntryState.LOADED
        ):
            options_flow = await self.hass.config_entries.options.async_init(
                entry.entry_id
            )
            result["next_flow"] = (FlowType.OPTIONS_FLOW, options_flow["flow_id"])
        return result


class VehicleSubentryFlow(ConfigSubentryFlow):
    """Add or change a vehicle."""

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Add a vehicle."""
        errors: dict[str, str] = {}
        if user_input is not None:
            data, errors = _clean_vehicle_input(user_input)
            if not errors:
                return self.async_create_entry(title=_vehicle_title(data), data=data)
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(VEHICLE_SCHEMA, user_input),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Change a vehicle."""
        subentry = self._get_reconfigure_subentry()
        errors: dict[str, str] = {}
        if user_input is not None:
            data, errors = _clean_vehicle_input(user_input)
            if not errors:
                if import_name := subentry.data.get(CONF_IMPORT_NAME):
                    data[CONF_IMPORT_NAME] = import_name
                # The update listener reloads the config entry.
                return self.async_update_and_abort(
                    self._get_entry(), subentry, title=_vehicle_title(data), data=data
                )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                VEHICLE_SCHEMA, user_input or subentry.data
            ),
            errors=errors,
        )


class RefuelOptionsFlow(OptionsFlow):
    """Import and export the log.

    During an import every vehicle of the file is assigned to a new or an existing
    vehicle. Nothing is saved before the last step has been confirmed.
    """

    config_entry: RefuelConfigEntry

    def __init__(self) -> None:
        """Initialize the flow."""
        self._file = ImportedFile()
        # Vehicles in the file that still have to be assigned.
        self._pending: list[str] = []
        # Vehicle ID by vehicle in the file.
        self._targets: dict[str, str] = {}
        self._new_vehicles: list[ConfigSubentry] = []

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose between import and export."""
        if self.config_entry.state is not ConfigEntryState.LOADED:
            return self.async_abort(reason="not_loaded")
        if not self._existing_vehicles:
            return await self.async_step_import_file()
        return self.async_show_menu(
            step_id="init", menu_options=["import_file", "export"]
        )

    async def async_step_export(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose which vehicles to export."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if selected := user_input[CONF_VEHICLES]:
                url = async_create_download_url(self.hass, selected)
                return self.async_abort(
                    reason="export_ready",
                    description_placeholders={
                        # Without a target the frontend takes the link for one of
                        # its own pages and does not download anything.
                        "link": f'<a href="{url}" target="_blank">'
                        f"{create_file_name()}</a>"
                    },
                )
            errors[CONF_VEHICLES] = "no_vehicle_selected"
        vehicles = {
            subentry.subentry_id: subentry.title for subentry in self._existing_vehicles
        }
        return self.async_show_form(
            step_id="export",
            data_schema=probatio.Schema(
                {
                    probatio.Required(
                        CONF_VEHICLES, default=list(vehicles)
                    ): _vehicle_selector(vehicles.items())
                }
            ),
            errors=errors,
        )

    async def async_step_import_file(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Upload the file."""
        errors: dict[str, str] = {}
        placeholders: dict[str, str] = {}
        if user_input is not None:
            try:
                self._file = await self.hass.async_add_executor_job(
                    _read_uploaded_file, self.hass, user_input[CONF_FILE]
                )
            except UnsupportedFileError:
                errors[CONF_FILE] = "unsupported_file"
            except InvalidRowError as err:
                errors[CONF_FILE] = "invalid_row"
                placeholders["line"] = str(err.line)
            else:
                if self._file.vehicles:
                    return await self.async_step_vehicles()
                errors[CONF_FILE] = "no_entries"
        return self.async_show_form(
            step_id="import_file",
            data_schema=STEP_IMPORT_SCHEMA,
            errors=errors,
            description_placeholders=placeholders,
        )

    async def async_step_vehicles(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose which vehicles of the file to import."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if selected := user_input[CONF_VEHICLES]:
                for key in selected:
                    if (vehicle_id := self._find_existing(key)) is not None:
                        self._targets[key] = vehicle_id
                    else:
                        self._pending.append(key)
                return await self._async_next_vehicle()
            errors[CONF_VEHICLES] = "no_vehicle_selected"
        labels = {
            key: f"{vehicle.data[CONF_NAME]} ({len(vehicle.entries)})"
            for key, vehicle in self._file.vehicles.items()
        }
        return self.async_show_form(
            step_id="vehicles",
            data_schema=probatio.Schema(
                {
                    probatio.Required(
                        CONF_VEHICLES, default=list(labels)
                    ): _vehicle_selector(labels.items())
                }
            ),
            errors=errors,
        )

    async def _async_next_vehicle(self) -> ConfigFlowResult:
        """Continue with the next vehicle that is not assigned yet."""
        if not self._pending:
            return await self.async_step_confirm()
        if self._existing_vehicles:
            return await self.async_step_target()
        return await self.async_step_new_vehicle()

    async def async_step_target(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Assign a vehicle of the file to a new or an existing vehicle."""
        if user_input is not None:
            if (target := user_input[CONF_TARGET]) == TARGET_NEW:
                return await self.async_step_new_vehicle()
            self._targets[self._pending.pop(0)] = target
            return await self._async_next_vehicle()
        return self.async_show_form(
            step_id="target",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_TARGET, default=TARGET_NEW): SelectSelector(
                        SelectSelectorConfig(
                            options=[
                                # The label comes from the translations.
                                SelectOptionDict(value=TARGET_NEW, label=TARGET_NEW),
                                *(
                                    SelectOptionDict(
                                        value=subentry.subentry_id, label=subentry.title
                                    )
                                    for subentry in self._existing_vehicles
                                ),
                            ],
                            translation_key=CONF_TARGET,
                            mode=SelectSelectorMode.LIST,
                        )
                    )
                }
            ),
            description_placeholders=self._describe_pending(),
        )

    async def async_step_new_vehicle(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Enter the details of a new vehicle that the file does not contain."""
        imported = self._file.vehicles[self._pending[0]]
        errors: dict[str, str] = {}
        if user_input is None and CONF_ENERGY_TYPE in imported.data:
            # Exports of this integration are complete, there is nothing to ask.
            user_input = {}
        if user_input is not None:
            data, errors = _clean_vehicle_input(imported.data | user_input)
            if not errors:
                self._add_new_vehicle(imported, data)
                return await self._async_next_vehicle()
        return self.async_show_form(
            step_id="new_vehicle",
            data_schema=self.add_suggested_values_to_schema(
                IMPORTED_VEHICLE_SCHEMA, user_input or imported.data
            ),
            errors=errors,
            description_placeholders=self._describe_pending(),
        )

    @callback
    def _add_new_vehicle(self, imported: ImportedVehicle, data: dict[str, Any]) -> None:
        """Remember a new vehicle and assign the pending one to it."""
        vehicle = ConfigSubentry(
            data=MappingProxyType(data),
            # Keeping the ID brings back the sensors with their history, and the
            # vehicle is recognised when the same file is imported again.
            subentry_id=imported.vehicle_id or ulid_now(),
            subentry_type=SUBENTRY_TYPE_VEHICLE,
            title=_vehicle_title(data),
            unique_id=None,
        )
        self._new_vehicles.append(vehicle)
        self._targets[self._pending.pop(0)] = vehicle.subentry_id

    async def async_step_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show what will be imported, then import it."""
        # The config entry can be unloaded while the dialog is open.
        if self.config_entry.state is not ConfigEntryState.LOADED:
            return self.async_abort(reason="not_loaded")
        candidates = [
            replace(entry, vehicle_id=vehicle_id)
            for key, vehicle_id in self._targets.items()
            for entry in self._file.vehicles[key].entries
        ]
        new_entries = self.config_entry.runtime_data.without_known(candidates)
        if user_input is not None:
            await self._async_import(new_entries)
            return self.async_create_entry(data=dict(self.config_entry.options))

        statistics = [
            calculate_statistics(
                Vehicle(
                    vehicle_id=key,
                    name=key,
                    energy_type=EnergyType.PETROL,
                    initial_odometer=vehicle.data.get(CONF_INITIAL_ODOMETER),
                ),
                vehicle.entries,
            )
            for key, vehicle in self._file.vehicles.items()
            if key in self._targets
        ]
        return self.async_show_form(
            step_id="confirm",
            data_schema=probatio.Schema({}),
            description_placeholders={
                "new": str(len(new_entries)),
                "known": str(len(candidates) - len(new_entries)),
                "unsupported": str(self._file.skipped.total()),
                "cost": f"{sum(item.energy_cost for item in statistics):.2f}",
                "currency": self.hass.config.currency,
                "distance": f"{sum(item.distance or 0 for item in statistics):.0f}",
            },
        )

    async def _async_import(self, entries: list[LogEntry]) -> None:
        """Save the entries and the vehicles."""
        manager = self.hass.config_entries
        config_entry = self.config_entry
        await config_entry.runtime_data.async_add_entries(entries)

        # Remember the names, so that the next import needs no questions.
        renamed: list[tuple[ConfigSubentry, str]] = []
        for subentry in self._existing_vehicles:
            for key, vehicle_id in self._targets.items():
                import_name = self._file.vehicles[key].data.get(CONF_IMPORT_NAME)
                if (
                    vehicle_id == subentry.subentry_id
                    and import_name
                    and CONF_IMPORT_NAME not in subentry.data
                ):
                    renamed.append((subentry, import_name))
                    break
        if not self._new_vehicles and not renamed:
            return

        # Every change of a loaded config entry starts a reload, and the first one
        # would already run while the other vehicles are still being added. So
        # unload it, make all changes and set it up once.
        await manager.async_unload(config_entry.entry_id)
        for vehicle in self._new_vehicles:
            manager.async_add_subentry(config_entry, vehicle)
        for subentry, import_name in renamed:
            manager.async_update_subentry(
                config_entry,
                subentry,
                data={**subentry.data, CONF_IMPORT_NAME: import_name},
            )
        manager.async_schedule_reload(config_entry.entry_id)

    @property
    def _existing_vehicles(self) -> list[ConfigSubentry]:
        """Return the vehicles that were there before the import."""
        return [
            subentry
            for subentry in self.config_entry.subentries.values()
            if subentry.subentry_type == SUBENTRY_TYPE_VEHICLE
        ]

    def _find_existing(self, key: str) -> str | None:
        """Return the ID of the existing vehicle that a vehicle in the file is."""
        imported = self._file.vehicles[key]
        for subentry in self._existing_vehicles:
            if subentry.subentry_id == imported.vehicle_id:
                return subentry.subentry_id
        if import_name := imported.data.get(CONF_IMPORT_NAME):
            for subentry in self._existing_vehicles:
                if subentry.data.get(CONF_IMPORT_NAME) == import_name:
                    return subentry.subentry_id
        return None

    def _describe_pending(self) -> dict[str, str]:
        """Return placeholders that describe the vehicle being assigned."""
        vehicle = self._file.vehicles[self._pending[0]]
        return {
            "vehicle": vehicle.data[CONF_NAME],
            "count": str(len(vehicle.entries)),
        }


def _read_uploaded_file(hass: HomeAssistant, file_id: str) -> ImportedFile:
    """Read the uploaded file. It is deleted afterwards."""
    with process_uploaded_file(hass, file_id) as path:
        return parse_file(path.read_bytes())
