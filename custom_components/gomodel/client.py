"""GoModel's OpenAI-compatible API, spoken through the openai client.

The resources come straight from their modules: the client would import them lazily, inside the
event loop.
"""

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from homeassistant.const import CONF_API_KEY, CONF_URL
from homeassistant.helpers.httpx_client import get_async_client
from openai import (
    AsyncOpenAI,
    AuthenticationError,
    BadRequestError,
    NotFoundError,
    OpenAIError,
    PermissionDeniedError,
    UnprocessableEntityError,
)
from openai.resources.audio.speech import AsyncSpeech
from openai.resources.audio.transcriptions import AsyncTranscriptions
from openai.resources.chat.completions import AsyncCompletions
from openai.resources.decisions import AsyncDecisions
from openai.resources.images import AsyncImages
from openai.resources.models import AsyncModels

from .const import TIMEOUT

if TYPE_CHECKING:
    from collections.abc import Mapping

    from homeassistant.core import HomeAssistant
    from openai.types import Model


@dataclass(frozen=True)
class GoModelModel:
    """A model GoModel offers: its id, the name to show and its modes (``chat``, …)."""

    id: str
    name: str
    modes: frozenset[str]


@dataclass(frozen=True)
class GoModelVoice:
    """A voice of a text-to-speech model: its id and the name to show."""

    id: str
    name: str


async def create_client(hass: HomeAssistant, data: Mapping[str, Any]) -> AsyncOpenAI:
    """Return a client of the GoModel in ``data`` on Home Assistant's shared httpx client."""
    client = AsyncOpenAI(
        base_url=data[CONF_URL], api_key=data[CONF_API_KEY], http_client=get_async_client(hass)
    )
    # The client reads the platform for its headers once, which blocks.
    await hass.async_add_executor_job(client.platform_headers)
    return client


def without_retries(client: AsyncOpenAI) -> AsyncOpenAI:
    """Return ``client`` asking once: the coordinator and the flows do not wait for retries."""
    return client.with_options(max_retries=0)


async def list_models(client: AsyncOpenAI) -> list[GoModelModel]:
    """Return the models GoModel offers the key (``GET /v1/models``)."""
    return [_model(model) async for model in AsyncModels(client).list(timeout=TIMEOUT)]


def chat_completions(client: AsyncOpenAI) -> AsyncCompletions:
    """Return the chat completions of ``client`` (``POST /v1/chat/completions``)."""
    return AsyncCompletions(client)


async def list_voices(client: AsyncOpenAI, model: str) -> list[GoModelVoice]:
    """Return the voices of a text-to-speech model (``GET /v1/audio/voices?model=``).

    GoModel answers 400 for a model whose provider lists no voices. An answer of another shape
    lists none.
    """
    answer = await client.get(
        "/audio/voices", cast_to=object, options={"params": {"model": model}, "timeout": TIMEOUT}
    )
    listed = answer.get("voices") if isinstance(answer, dict) else None
    voices: list[GoModelVoice] = []
    for voice in listed if isinstance(listed, list) else []:
        voice_id = voice.get("id") if isinstance(voice, dict) else None
        if not isinstance(voice_id, str) or not voice_id:
            continue
        name = voice.get("name")
        voices.append(
            GoModelVoice(id=voice_id, name=name if isinstance(name, str) and name else voice_id)
        )
    return voices


async def decisions_available(client: AsyncOpenAI) -> bool:
    """Whether GoModel answers decisions at all.

    It does only with an openai, jev, openrouter or azure provider. The request names no model,
    so GoModel refuses it before any provider is asked.
    """
    try:
        await client.post("/decisions", body={}, cast_to=object, options={"timeout": TIMEOUT})
    except NotFoundError:
        return False
    except BadRequestError, UnprocessableEntityError:
        pass
    return True


def decisions(client: AsyncOpenAI) -> AsyncDecisions:
    """Return the decisions of ``client`` (``POST /v1/decisions``)."""
    return AsyncDecisions(client)


def images(client: AsyncOpenAI) -> AsyncImages:
    """Return the images of ``client`` (``POST /v1/images/generations``)."""
    return AsyncImages(client)


def speech(client: AsyncOpenAI) -> AsyncSpeech:
    """Return the speech of ``client`` (``POST /v1/audio/speech``)."""
    return AsyncSpeech(client)


def transcriptions(client: AsyncOpenAI) -> AsyncTranscriptions:
    """Return the transcriptions of ``client`` (``POST /v1/audio/transcriptions``)."""
    return AsyncTranscriptions(client)


def connect_error(err: OpenAIError) -> str:
    """Name why a request failed: the key of the flows' error."""
    if isinstance(err, AuthenticationError | PermissionDeniedError):
        return "invalid_auth"
    return "cannot_connect"


def _model(model: Model) -> GoModelModel:
    """Read a model of the list with the metadata GoModel adds to OpenAI's fields."""
    metadata = (model.model_extra or {}).get("metadata")
    if not isinstance(metadata, dict):
        metadata = {}
    name = metadata.get("display_name")
    modes = metadata.get("modes")
    return GoModelModel(
        id=model.id,
        name=name if isinstance(name, str) and name else model.id,
        modes=frozenset(mode for mode in modes if isinstance(mode, str))
        if isinstance(modes, list)
        else frozenset(),
    )
