"""The GoModel integration: the GoModel AI gateway in Home Assistant."""

from typing import TYPE_CHECKING

from homeassistant.const import Platform

from .client import create_client
from .coordinator import GoModelConfigEntry, GoModelCoordinator

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

PLATFORMS: list[Platform] = [
    Platform.AI_TASK,
    Platform.CONVERSATION,
    Platform.STT,
    Platform.TTS,
]


async def async_setup_entry(hass: HomeAssistant, entry: GoModelConfigEntry) -> None:
    """Connect to GoModel, check that it takes the key, and set up the subentries' entities."""
    coordinator = GoModelCoordinator(hass, entry, await create_client(hass, entry.data))
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))


async def _async_update_listener(hass: HomeAssistant, entry: GoModelConfigEntry) -> None:
    """Reload the entry when it or one of its subentries changes."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: GoModelConfigEntry) -> None:
    """Unload the entry's platforms."""
    await hass.config_entries.async_unload_platforms_or_raise(entry, PLATFORMS)
