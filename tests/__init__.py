"""Tests of the GoModel integration."""

from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, patch

from homeassistant.config_entries import SOURCE_REAUTH

from custom_components.gomodel.const import DOMAIN

if TYPE_CHECKING:
    from contextlib import AbstractContextManager

    from homeassistant.components.media_source import PlayMedia
    from homeassistant.core import HomeAssistant
    from pytest_homeassistant.common import MockConfigEntry


async def setup_integration(hass: HomeAssistant, entry: MockConfigEntry) -> bool:
    """Set the entry up, adding it to Home Assistant first if it is new; say whether it loaded."""
    if hass.config_entries.async_get_entry(entry.entry_id) is None:
        entry.add_to_hass(hass)
    loaded = await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return loaded


def reauth_started(hass: HomeAssistant) -> bool:
    """Whether the integration asks for a new API key."""
    return any(
        flow["context"]["source"] == SOURCE_REAUTH
        for flow in hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    )


def resolving(*media: PlayMedia) -> AbstractContextManager[AsyncMock]:
    """Have the attachments of a task resolve to these files, in turn."""
    return patch(
        "homeassistant.components.media_source.async_resolve_media", side_effect=list(media)
    )
