"""Fixtures for the tests."""

from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.refuel.const import DOMAIN

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(autouse=True)
def _enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Load the integration from this repository."""


@pytest.fixture
def gasmanager_file() -> bytes:
    """Return a made-up GasManager export."""
    return (FIXTURES / "gasmanager.csv").read_bytes()


@pytest.fixture
async def config_entry(hass: HomeAssistant) -> MockConfigEntry:
    """Return the config entry, set up and without vehicles."""
    entry = MockConfigEntry(domain=DOMAIN, title="Refuel")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


@pytest.fixture
def upload(tmp_path: Path) -> Generator[Callable[[bytes], str]]:
    """Return a function that provides a file as if it had been uploaded."""
    path = tmp_path / "upload.csv"

    @contextmanager
    def process_uploaded_file(hass: HomeAssistant, file_id: str) -> Generator[Path]:
        yield path

    def store(content: bytes) -> str:
        path.write_bytes(content)
        return "a" * 32

    with patch(
        "custom_components.refuel.config_flow.process_uploaded_file",
        process_uploaded_file,
    ):
        yield store
