"""Provide the page of the integration in the sidebar and its dashboard card.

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
DATA_STATIC_URL: HassKey[str] = HassKey(f"{DOMAIN}_static_url")


async def async_setup_panel(hass: HomeAssistant) -> None:
    """Serve the files of the page and the card.

    The path contains a hash of the content. This way browsers can cache all files
    and still load the new ones after an update.
    """
    version = await hass.async_add_executor_job(_hash_files)
    url = f"/{DOMAIN}_static/{version}"
    await hass.http.async_register_static_paths(
        [StaticPathConfig(url, str(FRONTEND_PATH), cache_headers=True)]
    )
    hass.data[DATA_STATIC_URL] = url


async def async_register_panel(hass: HomeAssistant) -> None:
    """Add the page to the sidebar and offer the card, unless it is done already."""
    if frontend.async_panel_exists(hass, DOMAIN):
        return
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=DOMAIN,
        webcomponent_name="refuel-panel",
        sidebar_title="Refuel",
        sidebar_icon="mdi:gas-station",
        module_url=f"{hass.data[DATA_STATIC_URL]}/refuel-panel.js",
        handle_safe_area=True,
    )
    frontend.add_extra_js_url(hass, _get_card_url(hass))


@callback
def async_remove_panel(hass: HomeAssistant) -> None:
    """Remove the page from the sidebar and stop loading the card."""
    frontend.async_remove_panel(hass, DOMAIN, warn_if_unknown=False)
    # A disabled integration can be deleted without having been started.
    if DATA_STATIC_URL in hass.data:
        frontend.remove_extra_js_url(hass, _get_card_url(hass))


@callback
def _get_card_url(hass: HomeAssistant) -> str:
    """Return the address of the card, which every dashboard loads."""
    return f"{hass.data[DATA_STATIC_URL]}/refuel-card.js"


def _hash_files() -> str:
    """Return a hash of all files of the page and the card."""
    digest = sha256()
    for path in sorted(FRONTEND_PATH.glob("*.js")):
        digest.update(path.read_bytes())
    return digest.hexdigest()[:12]
