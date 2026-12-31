"""Write and read the CSV format of the integration itself.

Every row carries all details of its vehicle, so that a single file is enough to
restore vehicles and entries without loss. A vehicle without entries gets one row
without an entry type.

Author: Sascha Speidel
Created: 2026-12-31
"""

from __future__ import annotations

from collections.abc import Iterable
import csv
from datetime import date
import io
import math
from typing import Any

from homeassistant.const import CONF_NAME

from .const import (
    CONF_ARCHIVED,
    CONF_CAPACITY,
    CONF_ENERGY_TYPE,
    CONF_IMPORT_NAME,
    CONF_INITIAL_ODOMETER,
    CONF_LICENSE_PLATE,
)
from .importer import ImportedFile, ImportedVehicle, InvalidRowError
from .models import EnergyType, EntryType, LogEntry, Vehicle

COLUMNS = (
    "vehicle",
    "license_plate",
    "entry_type",
    "date",
    "odometer",
    "quantity",
    "unit_price",
    "cost",
    "is_full",
    "level_after",
    "comment",
    "energy_type",
    "capacity",
    "initial_odometer",
    "archived",
    "import_name",
    "vehicle_id",
    "is_home",
)
# Columns that files of earlier versions do not have.
OPTIONAL_COLUMNS = {"is_home"}
# Languages that write a decimal point. Spreadsheets expect commas between the
# columns there, and semicolons in all other languages.
DECIMAL_POINT_LANGUAGES = {"en", "he", "hi", "ja", "ko", "ms", "ta", "th", "zh"}


def write_csv(
    vehicles: Iterable[Vehicle], entries: Iterable[LogEntry], language: str
) -> str:
    """Return the vehicles and their entries as CSV."""
    decimal_point = language.split("-", maxsplit=1)[0] in DECIMAL_POINT_LANGUAGES

    def format_value(value: Any) -> str:
        """Format a value so that spreadsheets and the import understand it."""
        match value:
            case None:
                return ""
            case bool():
                return "yes" if value else "no"
            case float() | int():
                text = str(int(value)) if value == int(value) else repr(value)
                return text if decimal_point else text.replace(".", ",")
            case _:
                return str(value)

    output = io.StringIO(newline="")
    writer = csv.writer(output, delimiter="," if decimal_point else ";")
    writer.writerow(COLUMNS)

    entries_by_vehicle: dict[str, list[LogEntry]] = {}
    for entry in entries:
        entries_by_vehicle.setdefault(entry.vehicle_id, []).append(entry)
    for vehicle in vehicles:
        vehicle_values = {
            "vehicle": vehicle.name,
            "license_plate": vehicle.license_plate,
            "energy_type": vehicle.energy_type,
            "capacity": vehicle.capacity,
            "initial_odometer": vehicle.initial_odometer,
            "archived": vehicle.archived,
            "import_name": vehicle.import_name,
            "vehicle_id": vehicle.vehicle_id,
        }
        vehicle_entries = sorted(
            entries_by_vehicle.get(vehicle.vehicle_id, []),
            key=lambda entry: (entry.date, entry.odometer or 0),
        )
        for entry_values in [entry.as_dict() for entry in vehicle_entries] or [{}]:
            values = entry_values | vehicle_values
            writer.writerow([format_value(values.get(column)) for column in COLUMNS])
    return output.getvalue()


def is_supported(header: Iterable[str]) -> bool:
    """Return if a file with this header was written by this integration."""
    return (set(COLUMNS) - OPTIONAL_COLUMNS).issubset(header)


def read_rows(
    header: Iterable[str], rows: Iterable[tuple[int, list[str]]], delimiter: str
) -> ImportedFile:
    """Read the numbered rows of a file."""
    columns = list(header)
    decimal_separator = "." if delimiter == "," else ","
    imported = ImportedFile()
    for line, values in rows:
        try:
            row = dict(zip(columns, values, strict=True))
            _read_row(imported, row, decimal_separator)
        except ValueError as err:
            raise InvalidRowError(line) from err
    return imported


def _read_row(
    imported: ImportedFile, row: dict[str, str], decimal_separator: str
) -> None:
    """Add one row to the result."""

    def number(column: str) -> float | None:
        """Return an optional number."""
        if not (text := row[column]):
            return None
        value = float(text.replace(decimal_separator, "."))
        if not math.isfinite(value) or value < 0:
            raise ValueError(f"Not a valid number: {text}")
        return value

    if not (name := row["vehicle"]):
        raise ValueError("Vehicle is missing")
    vehicle_id = row["vehicle_id"]
    data = {
        CONF_NAME: name,
        CONF_LICENSE_PLATE: row["license_plate"] or None,
        CONF_ENERGY_TYPE: EnergyType(row["energy_type"]).value,
        CONF_CAPACITY: number("capacity"),
        CONF_INITIAL_ODOMETER: number("initial_odometer"),
        CONF_ARCHIVED: row["archived"] == "yes",
        CONF_IMPORT_NAME: row["import_name"] or None,
    }
    vehicle = imported.vehicles.setdefault(
        vehicle_id or name,
        ImportedVehicle(
            data={key: value for key, value in data.items() if value is not None},
            vehicle_id=vehicle_id or None,
        ),
    )
    if not row["entry_type"]:
        return

    if (cost := number("cost")) is None:
        raise ValueError("Cost is missing")
    level_after = number("level_after")
    if level_after is not None and level_after > 100:
        raise ValueError("Level is above 100 %")
    entry_type = EntryType(row["entry_type"])
    odometer = number("odometer")
    quantity = number("quantity")
    if entry_type is EntryType.ENERGY and None in (odometer, quantity):
        raise ValueError("Odometer or quantity is missing")
    vehicle.entries.append(
        LogEntry(
            vehicle_id="",
            entry_type=entry_type,
            date=date.fromisoformat(row["date"]),
            cost=cost,
            odometer=odometer,
            quantity=quantity,
            unit_price=number("unit_price"),
            is_full=row["is_full"] == "yes",
            level_after=level_after,
            is_home={"yes": True, "no": False}.get(row.get("is_home", "")),
            comment=row["comment"] or None,
        )
    )
