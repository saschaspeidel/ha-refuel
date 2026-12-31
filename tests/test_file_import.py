"""Test the file formats."""

from dataclasses import replace
from datetime import date

import pytest

from custom_components.refuel.file_import import parse_file
from custom_components.refuel.importer import InvalidRowError, UnsupportedFileError
from custom_components.refuel.models import EnergyType, EntryType, LogEntry, Vehicle
from custom_components.refuel.refuel_csv import write_csv


def test_gasmanager(gasmanager_file: bytes) -> None:
    """Test reading a GasManager export."""
    result = parse_file(gasmanager_file)
    assert list(result.vehicles) == ["Demo Benziner", "Demo Stromer"]
    assert result.skipped == {"Service": 1}

    vehicle = result.vehicles["Demo Benziner"]
    assert vehicle.data["initial_odometer"] == 10000
    assert [entry.odometer for entry in vehicle.entries] == [10500, 10800, 11100, 11600]
    partial, full = vehicle.entries[1:3]
    assert not partial.is_full
    assert full.is_full
    assert full.comment == "Urlaub"
    assert (full.date, full.cost, full.quantity) == (date(2024, 3, 15), 32, 20)


def test_gasmanager_utf8(gasmanager_file: bytes) -> None:
    """Test a file that was saved again by an editor."""
    content = gasmanager_file.decode("cp1252").encode("utf-8-sig")
    entry, expected = (
        parse_file(data).vehicles["Demo Benziner"].entries[2]
        for data in (content, gasmanager_file)
    )
    assert replace(entry, entry_id="") == replace(expected, entry_id="")


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("01.03.24", "2024-03-01"),
        (";60;", ";1.060,5;"),
        (";60;", ";;"),
        ("Demo Benziner", ""),
        (";500;;", ";500"),
    ],
)
def test_gasmanager_invalid_row(gasmanager_file: bytes, old: str, new: str) -> None:
    """Test that the line of a broken row is reported."""
    content = gasmanager_file.decode("cp1252").replace(old, new, 1).encode()
    with pytest.raises(InvalidRowError) as err:
        parse_file(content)
    assert err.value.line == 2


@pytest.mark.parametrize("content", [b"", b"a;b\n1;2\n", b"\x81\x8d", b"PK\x03\x04\0"])
def test_unsupported_file(content: bytes) -> None:
    """Test files with another format."""
    with pytest.raises(UnsupportedFileError):
        parse_file(content)


VEHICLES = [
    Vehicle(
        vehicle_id="01ARZ3NDEKTSV4RRFFQ69G5FAV",
        name='Demo; "Stromer", grün',
        energy_type=EnergyType.ELECTRICITY,
        license_plate="X-Y 1",
        capacity=77.5,
        initial_odometer=1,
        import_name="Demo 1",
    ),
    Vehicle(
        vehicle_id="01ARZ3NDEKTSV4RRFFQ69G5FAW",
        name="Ohne Einträge",
        energy_type=EnergyType.CNG,
        archived=True,
    ),
]
ENTRIES = [
    LogEntry(
        vehicle_id=VEHICLES[0].vehicle_id,
        entry_type=EntryType.ENERGY,
        date=date(2024, 5, 1),
        cost=19.99,
        odometer=251.5,
        quantity=50.123,
        unit_price=0.399,
        level_after=80,
        is_home=True,
        comment="Zeile 1\nZeile 2; Ende",
    ),
    LogEntry(
        vehicle_id=VEHICLES[0].vehicle_id,
        entry_type=EntryType.ENERGY,
        date=date(2024, 5, 2),
        cost=0,
        odometer=300,
        quantity=5,
        is_full=True,
        is_home=False,
    ),
    LogEntry(
        vehicle_id=VEHICLES[0].vehicle_id,
        entry_type=EntryType.CAR_WASH,
        date=date(2024, 5, 3),
        cost=12.5,
    ),
]


@pytest.mark.parametrize(("language", "delimiter"), [("de", ";"), ("en-GB", ",")])
def test_own_format_is_lossless(language: str, delimiter: str) -> None:
    """Test that an export contains everything."""
    content = write_csv(VEHICLES, ENTRIES, language)
    assert content.startswith(f"vehicle{delimiter}license_plate")
    result = parse_file(content.encode("utf-8-sig"))

    assert list(result.vehicles) == [vehicle.vehicle_id for vehicle in VEHICLES]
    for vehicle, imported in zip(VEHICLES, result.vehicles.values(), strict=True):
        assert imported.data == {
            key: value
            for key, value in {
                "name": vehicle.name,
                "license_plate": vehicle.license_plate,
                "energy_type": vehicle.energy_type,
                "capacity": vehicle.capacity,
                "initial_odometer": vehicle.initial_odometer,
                "archived": vehicle.archived,
                "import_name": vehicle.import_name,
            }.items()
            if value is not None
        }

    def content_of(entry: LogEntry) -> dict[str, object]:
        """Return the entry without its IDs, which are assigned on import."""
        return entry.as_dict() | {"entry_id": None, "vehicle_id": None}

    entries = result.vehicles[VEHICLES[0].vehicle_id].entries
    assert [content_of(entry) for entry in entries] == [
        content_of(entry) for entry in ENTRIES
    ]
    assert result.vehicles[VEHICLES[1].vehicle_id].entries == []


def test_own_format_of_earlier_versions() -> None:
    """Test a file from before the place of a charge was stored."""
    rows = write_csv(VEHICLES[:1], ENTRIES[1:2], "en").splitlines()
    assert rows[0].endswith(",is_home")
    content = "\n".join(row.rpartition(",")[0] for row in rows)
    (vehicle,) = parse_file(content.encode()).vehicles.values()
    assert vehicle.entries[0].quantity == 5
    assert vehicle.entries[0].is_home is None


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("19.99", ""),
        ("19.99", "nan"),
        ("19.99", "-1"),
        (",80,", ",101,"),
        ("251.5", ""),
        ("electricity", "steam"),
        ("X-Y 1,energy", "X-Y 1,parking"),
        ('"Demo; ""Stromer"", grün"', ""),
    ],
)
def test_own_format_invalid_row(old: str, new: str) -> None:
    """Test that wrong values are rejected."""
    entry = LogEntry.from_dict(ENTRIES[0].as_dict() | {"comment": None})
    content = write_csv(VEHICLES[:1], [entry], "en")
    assert old in content
    with pytest.raises(InvalidRowError) as err:
        parse_file(content.replace(old, new, 1).encode())
    assert err.value.line == 2
