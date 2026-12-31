"""Provide the page of the integration in the sidebar.

Author: Sascha Speidel
Created: 2026-12-31
"""

from hashlib import sha256
from pathlib import Path

from homeassistant.components import frontend, panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant, callback
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN

FRONTEND_PATH = Path(__file__).parent / "frontend"
DATA_MODULE_URL: HassKey[str] = HassKey(f"{DOMAIN}_module_url")


async def async_setup_panel(hass: HomeAssistant) -> None:
    """Serve the files of the page.

    The path contains a hash of the content. This way browsers can cache all files
    and still load the new ones after an update.
    """
    version = await hass.async_add_executor_job(_hash_files)
    url = f"/{DOMAIN}_static/{version}"
    await hass.http.async_register_static_paths(
        [StaticPathConfig(url, str(FRONTEND_PATH), cache_headers=True)]
    )
    hass.data[DATA_MODULE_URL] = f"{url}/refuel-panel.js"


async def async_register_panel(hass: HomeAssistant) -> None:
    """Add the page to the sidebar, unless it is there already."""
    if frontend.async_panel_exists(hass, DOMAIN):
        return
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=DOMAIN,
        webcomponent_name="refuel-panel",
        sidebar_title="Refuel",
        sidebar_icon="mdi:gas-station",
        module_url=hass.data[DATA_MODULE_URL],
        handle_safe_area=True,
    )


@callback
def async_remove_panel(hass: HomeAssistant) -> None:
    """Remove the page from the sidebar."""
    frontend.async_remove_panel(hass, DOMAIN, warn_if_unknown=False)


def _hash_files() -> str:
    """Return a hash of all files of the page."""
    digest = sha256()
    for path in sorted(FRONTEND_PATH.glob("*.js")):
        digest.update(path.read_bytes())
    return digest.hexdigest()[:12]
