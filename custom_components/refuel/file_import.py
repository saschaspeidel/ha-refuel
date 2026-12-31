"""Recognise the format of an uploaded file and read it.

Author: Sascha Speidel
Created: 2026-12-31
"""

from __future__ import annotations

import csv
import io

from . import gasmanager, refuel_csv
from .importer import ImportedFile, UnsupportedFileError


def parse_file(content: bytes) -> ImportedFile:
    """Read a CSV file in any of the supported formats."""
    text = _decode(content)
    first_line = text.partition("\n")[0]
    delimiter = ";" if ";" in first_line else ","
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
    try:
        header = next(reader, [])
        rows = ((reader.line_num, values) for values in reader if any(values))
        if refuel_csv.is_supported(header):
            return refuel_csv.read_rows(header, rows, delimiter)
        if gasmanager.is_supported(header):
            return gasmanager.read_rows(header, rows)
    except csv.Error as err:
        raise UnsupportedFileError from err
    raise UnsupportedFileError


def _decode(content: bytes) -> str:
    """Decode the file. GasManager writes Windows-1252, most others UTF-8."""
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise UnsupportedFileError
