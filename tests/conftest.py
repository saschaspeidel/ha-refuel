"""Fixtures for the tests."""

from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path
import sys
from types import ModuleType
from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    MockModule,
    MockUser,
    async_mock_service,
    mock_integration,
)

from custom_components.refuel.const import DOMAIN
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall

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


@pytest.fixture
def phones(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> dict[str, list[ServiceCall]]:
    """Return the messages by user. Only Anna and Ben have an app that gets them.

    The real integration of the app needs a dozen packages that Refuel does not use,
    so there is only what Refuel needs of it.
    """
    mock_integration(hass, MockModule("mobile_app"))
    module = ModuleType("util")
    module.get_notify_service = lambda _, webhook_id: (
        None if webhook_id == "carl" else f"mobile_app_{webhook_id}"
    )
    monkeypatch.setitem(sys.modules, "homeassistant.components.mobile_app.util", module)
    for user in ("anna", "ben", "carl"):
        MockUser(id=user, name=user.title()).add_to_hass(hass)
        entry = MockConfigEntry(
            domain="mobile_app", title=user, data={"user_id": user, "webhook_id": user}
        )
        entry.add_to_hass(hass)
        entry.mock_state(hass, ConfigEntryState.LOADED)
    return {
        user: async_mock_service(hass, "notify", f"mobile_app_{user}")
        for user in ("anna", "ben")
    }
