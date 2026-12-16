"""The diagnostics of the GoModel integration: the entry, its subentries and GoModel's state."""

from typing import TYPE_CHECKING, Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_API_KEY, CONF_PROMPT, CONF_URL

from .const import CONF_STT_KEYWORDS

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .coordinator import GoModelConfigEntry

# The key, the address, and what a user writes in prompts and keywords.
TO_REDACT = {CONF_API_KEY, CONF_URL, CONF_PROMPT, CONF_STT_KEYWORDS}


async def async_get_config_entry_diagnostics(
    _hass: HomeAssistant, entry: GoModelConfigEntry
) -> dict[str, Any]:
    """Return the entry and its subentries without secrets, and whether GoModel answers."""
    coordinator = entry.runtime_data
    return {
        "data": async_redact_data(entry.data, TO_REDACT),
        "subentries": [
            {
                "type": subentry.subentry_type,
                "title": subentry.title,
                "data": async_redact_data(subentry.data, TO_REDACT),
            }
            for subentry in entry.subentries.values()
        ],
        "gomodel": {
            "answering": coordinator.last_update_success,
            "update_interval": str(coordinator.update_interval),
        },
    }
