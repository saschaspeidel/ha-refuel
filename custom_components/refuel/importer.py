"""Common parts of the supported import formats.

Author: Sascha Speidel
Created: 2026-12-31
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from .models import LogEntry


class UnsupportedFileError(Exception):
    """The file has none of the supported formats."""


class InvalidRowError(Exception):
    """A row of the file cannot be read."""

    def __init__(self, line: int) -> None:
        """Initialize the error."""
        super().__init__(f"Invalid data in line {line}")
        self.line = line


@dataclass(slots=True)
class ImportedVehicle:
    """A vehicle in a file, not assigned to a vehicle of the integration yet."""

    # Known part of the config subentry data. The energy type can be missing.
    data: dict[str, Any]
    # ID that the vehicle had when it was exported by this integration.
    vehicle_id: str | None = None
    # The vehicle ID of the entries is empty until the vehicle is assigned.
    entries: list[LogEntry] = field(default_factory=list)

    def sort_entries(self) -> None:
        """Sort the entries by date, and by odometer within a day."""
        self.entries.sort(key=lambda entry: (entry.date, entry.odometer or 0))


@dataclass(slots=True)
class ImportedFile:
    """Content of a file."""

    # Vehicles by a key that is unique in the file.
    vehicles: dict[str, ImportedVehicle] = field(default_factory=dict)
    # Number of rows by category that is not supported.
    skipped: Counter[str] = field(default_factory=Counter)
