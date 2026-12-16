"""The config flow of the GoModel integration."""

import logging
from typing import TYPE_CHECKING, Any, override
from urllib.parse import urlsplit

import probatio
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_API_KEY, CONF_URL
from homeassistant.helpers.selector import TextSelector, TextSelectorConfig, TextSelectorType
from openai import OpenAIError

from .client import connect_error, create_client, list_models
from .const import DOMAIN

if TYPE_CHECKING:
    from collections.abc import Mapping

_LOGGER = logging.getLogger(__name__)

_KEY = {
    probatio.Required(probatio.Secret(CONF_API_KEY)): TextSelector(
        TextSelectorConfig(type=TextSelectorType.PASSWORD)
    )
}

USER_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_URL): TextSelector(TextSelectorConfig(type=TextSelectorType.URL)),
        **_KEY,
    }
)
KEY_SCHEMA = probatio.Schema(_KEY)

PLACEHOLDERS = {"example_url": "http://gomodel.example.com:8080"}


class GoModelConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up one GoModel gateway with an API key."""

    VERSION = 1

    @override
    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the address and the key, and check them against GoModel."""
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input[CONF_URL] = _normalized(user_input[CONF_URL])
            user_input[CONF_API_KEY] = user_input[CONF_API_KEY].strip()
            self._async_abort_entries_match({CONF_URL: user_input[CONF_URL]})
            if not (errors := await self._check(user_input)):
                return self.async_create_entry(title=_host(user_input[CONF_URL]), data=user_input)
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(USER_SCHEMA, user_input),
            errors=errors,
            description_placeholders=PLACEHOLDERS,
        )

    async def async_step_reauth(self, _entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """Ask for a new key once GoModel refuses the entry's."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Check the new key against the entry's GoModel and keep it."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input[CONF_API_KEY] = user_input[CONF_API_KEY].strip()
            if not (errors := await self._check({**entry.data, **user_input})):
                return self.async_update_reload_and_abort(entry, data_updates=user_input)
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=KEY_SCHEMA,
            errors=errors,
            description_placeholders={"name": entry.title},
        )

    async def _check(self, data: Mapping[str, Any]) -> dict[str, str]:
        """Ask GoModel at ``data`` for its models and return the error to show, if any."""
        try:
            await list_models(create_client(self.hass, data))
        except OpenAIError as err:
            return {"base": connect_error(err)}
        except Exception:
            _LOGGER.exception("Unexpected error while connecting")
            return {"base": "unknown"}
        return {}


def _host(url: str) -> str:
    """Name an entry by the host of its address."""
    return urlsplit(url).netloc


def _normalized(url: str) -> str:
    """Return an address as the client takes it: no blanks, ending in GoModel's ``/v1``."""
    url = url.strip().rstrip("/")
    return url if url.endswith("/v1") else f"{url}/v1"
