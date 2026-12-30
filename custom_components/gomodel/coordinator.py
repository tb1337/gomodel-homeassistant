"""The coordinator of the GoModel integration: whether GoModel answers and takes the key."""

import logging
from typing import TYPE_CHECKING, override

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from openai import AuthenticationError, OpenAIError, PermissionDeniedError

from .client import list_models, without_retries
from .const import DOMAIN, UPDATE_INTERVAL_CONNECTED, UPDATE_INTERVAL_DISCONNECTED

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from openai import AsyncOpenAI

_LOGGER = logging.getLogger(__name__)

type GoModelConfigEntry = ConfigEntry[GoModelCoordinator]


class GoModelCoordinator(DataUpdateCoordinator[None]):
    """Own the client and ask GoModel for its models, more often while it does not answer.

    It asks once each time: it tries again by itself.
    """

    config_entry: GoModelConfigEntry

    def __init__(
        self, hass: HomeAssistant, config_entry: GoModelConfigEntry, client: AsyncOpenAI
    ) -> None:
        """Keep the client the platforms use."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name=config_entry.title,
            update_interval=UPDATE_INTERVAL_CONNECTED,
            always_update=False,
        )
        self.client = client
        self._once = without_retries(client)

    @override
    async def _async_update_data(self) -> None:
        """Ask for the models; a refused key starts the reauthentication."""
        self.update_interval = UPDATE_INTERVAL_DISCONNECTED
        try:
            await list_models(self._once)
        except (AuthenticationError, PermissionDeniedError) as err:
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="invalid_auth"
            ) from err
        except OpenAIError as err:
            raise UpdateFailed(translation_domain=DOMAIN, translation_key="cannot_connect") from err
        self.update_interval = UPDATE_INTERVAL_CONNECTED

    @callback
    @override
    def async_set_updated_data(self, data: None) -> None:
        """Mark GoModel as answering after a request of an entity, and ask hourly again."""
        if not self.last_update_success:
            self.logger.info("%s answers again", self.name)
        self.update_interval = UPDATE_INTERVAL_CONNECTED
        super().async_set_updated_data(data)

    @callback
    def mark_connection_error(self, err: Exception) -> None:
        """Mark GoModel as not answering after a request of an entity, and ask again soon."""
        self.update_interval = UPDATE_INTERVAL_DISCONNECTED
        if self.last_update_success:
            self.logger.info("%s does not answer: %s", self.name, err)
            self.last_update_success = False
            self.async_update_listeners()
            if self._listeners and not self.hass.is_stopping:
                self._schedule_refresh()
