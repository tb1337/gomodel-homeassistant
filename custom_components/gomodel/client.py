"""GoModel's OpenAI-compatible API, spoken through the openai client."""

from typing import TYPE_CHECKING, Any

from homeassistant.const import CONF_API_KEY, CONF_URL
from homeassistant.helpers.httpx_client import get_async_client
from openai import AsyncOpenAI, AuthenticationError, OpenAIError, PermissionDeniedError

# The resource straight from its module: the client would import it lazily, inside the event loop.
from openai.resources.models import AsyncModels

from .const import TIMEOUT

if TYPE_CHECKING:
    from collections.abc import Mapping

    from homeassistant.core import HomeAssistant


def create_client(hass: HomeAssistant, data: Mapping[str, Any]) -> AsyncOpenAI:
    """Return a client of the GoModel in ``data`` on Home Assistant's shared httpx client."""
    return AsyncOpenAI(
        base_url=data[CONF_URL], api_key=data[CONF_API_KEY], http_client=get_async_client(hass)
    )


async def list_models(client: AsyncOpenAI) -> list[str]:
    """Return the ids of the models GoModel offers the key (``GET /v1/models``)."""
    return [model.id async for model in AsyncModels(client).list(timeout=TIMEOUT)]


def connect_error(err: OpenAIError) -> str:
    """Name why a request failed: the key of the flows' error."""
    if isinstance(err, AuthenticationError | PermissionDeniedError):
        return "invalid_auth"
    return "cannot_connect"
