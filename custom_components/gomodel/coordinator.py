"""The coordinator of the GoModel integration: whether GoModel answers and takes the key."""

import logging
from typing import TYPE_CHECKING, override

from homeassistant.config_entries import ConfigEntry
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from openai import AuthenticationError, OpenAIError, PermissionDeniedError

from .client import list_models
from .const import DOMAIN, UPDATE_INTERVAL_CONNECTED, UPDATE_INTERVAL_DISCONNECTED

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from openai import AsyncOpenAI

_LOGGER = logging.getLogger(__name__)

type GoModelConfigEntry = ConfigEntry[GoModelCoordinator]


class GoModelCoordinator(DataUpdateCoordinator[None]):
    """Own the client and ask GoModel for its models, more often while it does not answer."""

    config_entry: GoModelConfigEntry

    def __init__(
        self, hass: HomeAssistant, config_entry: GoModelConfigEntry, client: AsyncOpenAI
    ) -> None:
        """Keep the client the platforms will use."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name=config_entry.title,
            update_interval=UPDATE_INTERVAL_CONNECTED,
            always_update=False,
        )
        self.client = client

    @override
    async def _async_update_data(self) -> None:
        """Ask for the models; a refused key starts the reauthentication."""
        self.update_interval = UPDATE_INTERVAL_DISCONNECTED
        try:
            await list_models(self.client)
        except (AuthenticationError, PermissionDeniedError) as err:
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="invalid_auth"
            ) from err
        except OpenAIError as err:
            raise UpdateFailed(translation_domain=DOMAIN, translation_key="cannot_connect") from err
        self.update_interval = UPDATE_INTERVAL_CONNECTED
