"""The GoModel integration: the GoModel AI gateway in Home Assistant."""

from typing import TYPE_CHECKING

from .client import create_client
from .coordinator import GoModelConfigEntry, GoModelCoordinator

if TYPE_CHECKING:
    from homeassistant.const import Platform
    from homeassistant.core import HomeAssistant

PLATFORMS: list[Platform] = []


async def async_setup_entry(hass: HomeAssistant, entry: GoModelConfigEntry) -> None:
    """Connect to GoModel and check that it takes the key."""
    coordinator = GoModelCoordinator(hass, entry, create_client(hass, entry.data))
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)


async def async_unload_entry(hass: HomeAssistant, entry: GoModelConfigEntry) -> None:
    """Unload the entry's platforms."""
    await hass.config_entries.async_unload_platforms_or_raise(entry, PLATFORMS)
