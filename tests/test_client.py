"""The client of GoModel: what it does before its first request, and with an odd answer."""

import threading
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import httpx2
import pytest
from openai import AsyncOpenAI

from custom_components.gomodel.client import GoModelVoice, create_client, list_voices

from .const import API_KEY, ENTRY_DATA, SPEECH_MODEL, URL

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant


@pytest.mark.usefixtures("gomodel")
async def test_platform_is_read_in_the_executor(hass: HomeAssistant) -> None:
    """The client reads the platform for its headers outside the event loop."""
    threads: list[threading.Thread] = []

    def platform_headers(_client: AsyncOpenAI) -> dict[str, str]:
        threads.append(threading.current_thread())
        return {}

    with patch.object(AsyncOpenAI, "platform_headers", autospec=True, side_effect=platform_headers):
        await create_client(hass, ENTRY_DATA)

    assert threads
    assert threading.main_thread() not in threads


@pytest.mark.parametrize(
    ("answer", "voices"),
    [
        ([{"id": "voice-a"}], []),
        ("voice-a", []),
        ({}, []),
        ({"voices": "voice-a"}, []),
        ({"voices": ["voice-a", {"id": 1}, {"id": "voice-b", "name": 2}]}, ["voice-b"]),
    ],
)
async def test_voices_of_another_shape(answer: Any, voices: list[str]) -> None:
    """An answer that is no object with a list of voices lists none; a voice needs its id."""
    transport = httpx2.MockTransport(lambda _: httpx2.Response(200, json=answer))
    client = AsyncOpenAI(
        base_url=URL, api_key=API_KEY, http_client=httpx2.AsyncClient(transport=transport)
    )

    listed = await list_voices(client, SPEECH_MODEL)

    assert listed == [GoModelVoice(id=voice, name=voice) for voice in voices]
