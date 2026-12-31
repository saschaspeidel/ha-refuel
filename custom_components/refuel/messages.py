"""Send messages to people.

Author: Sascha Speidel
Created: 2026-12-31
"""

from __future__ import annotations

from collections.abc import Collection

from homeassistant.components.notify import (
    DOMAIN as NOTIFY_DOMAIN,
    SERVICE_SEND_MESSAGE,
    NotifyEntityFeature,
)
from homeassistant.const import ATTR_ENTITY_ID, ATTR_SUPPORTED_FEATURES, CONF_WEBHOOK_ID
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.translation import async_get_translations

from .const import DOMAIN, LOGGER

MOBILE_APP_DOMAIN = "mobile_app"
CONF_USER_ID = "user_id"


@callback
def async_find_phones(hass: HomeAssistant, users: Collection[str]) -> dict[str, str]:
    """Return the notify actions of the apps of the users, with the device name."""
    entries = [
        entry
        for entry in hass.config_entries.async_loaded_entries(MOBILE_APP_DOMAIN)
        if entry.data[CONF_USER_ID] in users
    ]
    if not entries:
        return {}
    # That integration imports many others, so it is only used if it is running.
    from homeassistant.components.mobile_app.util import get_notify_service  # noqa: PLC0415

    return {
        service: entry.title
        for entry in entries
        # Apps that are not allowed to send messages have no action.
        if (service := get_notify_service(hass, entry.data[CONF_WEBHOOK_ID]))
    }


async def async_create_text(hass: HomeAssistant, key: str, **values: object) -> str:
    """Return a text in the language of Home Assistant."""
    translations = await async_get_translations(
        hass, hass.config.language, "common", {DOMAIN}
    )
    return translations[f"component.{DOMAIN}.common.{key}"].format(**values)


async def async_send_to_phones(  # noqa: PLR0917
    hass: HomeAssistant,
    users: Collection[str],
    title: str,
    message: str,
    path: str,
    tag: str,
) -> bool:
    """Send a message to all phones of the users and return if one was reached.

    A tap opens the path. The message replaces an earlier one with the same tag.
    """
    is_sent = False
    for service, phone in async_find_phones(hass, users).items():
        try:
            await hass.services.async_call(
                NOTIFY_DOMAIN,
                service,
                {
                    "title": title,
                    "message": message,
                    # The first one is for iOS, the second one for Android.
                    "data": {"url": path, "clickAction": path, "tag": tag},
                },
                blocking=True,
            )
        except HomeAssistantError as err:
            LOGGER.warning("Could not send a message to %s: %s", phone, err)
        else:
            is_sent = True
    return is_sent


async def async_send_to_entity(
    hass: HomeAssistant, entity_id: str, title: str, message: str
) -> None:
    """Send a message with a notify entity, for example by email."""
    state = hass.states.get(entity_id)
    features = state.attributes.get(ATTR_SUPPORTED_FEATURES, 0) if state else 0
    data = {ATTR_ENTITY_ID: entity_id, "message": message}
    if features & NotifyEntityFeature.TITLE:
        data["title"] = title
    else:
        # It would be dropped, and nobody knew which vehicle is meant.
        data["message"] = f"{title}: {message}"
    try:
        await hass.services.async_call(
            NOTIFY_DOMAIN, SERVICE_SEND_MESSAGE, data, blocking=True
        )
    except HomeAssistantError as err:
        LOGGER.warning("Could not send a message with %s: %s", entity_id, err)
