"""Read the CSV export of the iOS app GasManager.

Author: Sascha Speidel
Created: 2026-12-31
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
import re

from homeassistant.const import CONF_NAME

from .const import CONF_IMPORT_NAME, CONF_INITIAL_ODOMETER
from .importer import ImportedFile, ImportedVehicle, InvalidRowError
from .models import EntryType, LogEntry

# Column names of the German export. The unit in parentheses is removed, because
# the app writes the same unit for every vehicle, even for litres.
COLUMN_DATE = "Date"
COLUMN_VEHICLE = "Fahrzeug"
COLUMN_CATEGORY = "Kategorie"
COLUMN_COST = "Ausgaben"
COLUMN_PRICE = "Preis"
COLUMN_QUANTITY = "Menge"
COLUMN_PREVIOUS_ODOMETER = "Letzter Kilometerstand"
COLUMN_ODOMETER = "Kilometerstand"
COLUMN_PARTIAL = "Teilfüllung"
COLUMN_COMMENT = "Kommentar"
REQUIRED_COLUMNS = {
    COLUMN_DATE,
    COLUMN_VEHICLE,
    COLUMN_CATEGORY,
    COLUMN_COST,
    COLUMN_PRICE,
    COLUMN_QUANTITY,
    COLUMN_PREVIOUS_ODOMETER,
    COLUMN_ODOMETER,
    COLUMN_PARTIAL,
    COLUMN_COMMENT,
}
CATEGORY_FUEL = "Kraftstoff"
PARTIAL_YES = "Ja"

_UNIT = re.compile(r"\s*\(.*\)$")
# Thousands separators are rejected instead of guessed.
_NUMBER = re.compile(r"\d+(,\d+)?")


def clean_header(header: Iterable[str]) -> list[str]:
    """Return the column names without units."""
    return [_UNIT.sub("", name.strip()) for name in header]


def is_supported(header: Iterable[str]) -> bool:
    """Return if a file with this header is a GasManager export."""
    return REQUIRED_COLUMNS.issubset(clean_header(header))


def read_rows(
    header: Iterable[str], rows: Iterable[tuple[int, list[str]]]
) -> ImportedFile:
    """Read the numbered rows of an export."""
    columns = clean_header(header)
    imported = ImportedFile()
    for line, values in rows:
        try:
            row = dict(zip(columns, map(str.strip, values), strict=True))
            _read_row(imported, row)
        except ValueError as err:
            raise InvalidRowError(line) from err
    for vehicle in imported.vehicles.values():
        vehicle.sort_entries()
    return imported


def _read_row(imported: ImportedFile, row: dict[str, str]) -> None:
    """Add one row to the result."""
    if (category := row[COLUMN_CATEGORY]) != CATEGORY_FUEL:
        imported.skipped[category] += 1
        return
    if not (name := row[COLUMN_VEHICLE]):
        raise ValueError("Vehicle is missing")
    entry = LogEntry(
        vehicle_id="",
        entry_type=EntryType.ENERGY,
        date=datetime.strptime(row[COLUMN_DATE], "%d.%m.%y").date(),
        cost=_parse_number(row[COLUMN_COST]),
        unit_price=_parse_number(row[COLUMN_PRICE]),
        quantity=_parse_number(row[COLUMN_QUANTITY]),
        odometer=_parse_number(row[COLUMN_ODOMETER]),
        is_full=row[COLUMN_PARTIAL] != PARTIAL_YES,
        comment=row[COLUMN_COMMENT] or None,
    )
    previous_odometer = _parse_number(row[COLUMN_PREVIOUS_ODOMETER])

    vehicle = imported.vehicles.setdefault(
        name,
        ImportedVehicle(
            data={
                CONF_NAME: name,
                CONF_IMPORT_NAME: name,
                CONF_INITIAL_ODOMETER: previous_odometer,
            }
        ),
    )
    vehicle.entries.append(entry)
    # The rows can be in any order, so the lowest reading is the start.
    vehicle.data[CONF_INITIAL_ODOMETER] = min(
        vehicle.data[CONF_INITIAL_ODOMETER], previous_odometer
    )


def _parse_number(value: str) -> float:
    """Parse a number with a decimal comma."""
    if not _NUMBER.fullmatch(value):
        raise ValueError(f"Not a number: {value}")
    return float(value.replace(",", "."))
