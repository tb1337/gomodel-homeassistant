"""Fixtures of the integration's tests: a fake GoModel instead of a GoModel."""

import json
from dataclasses import dataclass, field
from email.parser import BytesParser
from email.policy import HTTP
from typing import TYPE_CHECKING, Any
from unittest.mock import AsyncMock, patch

import httpx2
import pytest
from homeassistant.config_entries import ConfigSubentryData
from homeassistant.const import CONF_MODEL, CONF_PROMPT
from homeassistant.setup import async_setup_component
from openai import AsyncOpenAI
from pytest_homeassistant.common import MockConfigEntry

from custom_components.gomodel.const import DOMAIN

from .const import API_KEY, CHAT_MODEL, ENTRY_DATA, HOST, MODELS, TRANSCRIPTION_MODEL

if TYPE_CHECKING:
    from collections.abc import Iterator

    from homeassistant.core import HomeAssistant


def subentry_id(entry: MockConfigEntry, kind: str) -> str:
    """Return the id of the entry's only subentry of ``kind``."""
    (subentry,) = entry.get_subentries_of_type(kind)
    return subentry.subentry_id


def chat_reply(content: str | None = None, **message: Any) -> dict[str, Any]:
    """Return GoModel's answer of chat completions with one message."""
    return {
        "id": "chatcmpl-example",
        "object": "chat.completion",
        "created": 0,
        "model": CHAT_MODEL,
        "choices": [
            {
                "index": 0,
                "finish_reason": "tool_calls" if message.get("tool_calls") else "stop",
                "message": {"role": "assistant", "content": content, **message},
            }
        ],
    }


@dataclass
class FakeGoModel:
    """Stand for GoModel: answer its endpoints and keep every request.

    ``status`` answers every request; ``None`` stands for a GoModel that cannot be reached.
    ``failures`` answers the requests of one path with a status, or ``None`` for no answer.
    """

    status: int | None = 200
    key: str = API_KEY
    failures: dict[str, int | None] = field(default_factory=dict)
    chat_replies: list[dict[str, Any]] = field(default_factory=list)
    transcript: str = "Turn on the light."
    requests: list[httpx2.Request] = field(default_factory=list)

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        """Answer as GoModel would, or fail as an unreachable host does."""
        self.requests.append(request)
        path = request.url.path.removeprefix("/v1")
        status = self.failures.get(path, self.status)
        if status is None:
            msg = "unreachable"
            raise httpx2.ConnectError(msg, request=request)
        if request.headers.get("Authorization") != f"Bearer {self.key}":
            return _error(401)
        if status != 200:
            return _error(status)
        if path == "/models":
            models = [{"object": "model", "created": 0, "owned_by": "x", **m} for m in MODELS]
            return httpx2.Response(200, json={"object": "list", "data": models})
        if path == "/chat/completions":
            return httpx2.Response(200, json=self.chat_replies.pop(0))
        if path == "/audio/transcriptions":
            return httpx2.Response(200, json={"text": self.transcript})
        return _error(404)

    def bodies(self, path: str) -> list[dict[str, Any]]:
        """Return the JSON bodies sent to ``path``."""
        return [
            json.loads(request.content)
            for request in self.requests
            if request.url.path.removeprefix("/v1") == path
        ]

    def forms(self, path: str) -> list[dict[str, list[bytes]]]:
        """Return the fields of the multipart bodies sent to ``path``, each a list of values."""
        forms: list[dict[str, list[bytes]]] = []
        for request in self.requests:
            if request.url.path.removeprefix("/v1") != path:
                continue
            head = f"Content-Type: {request.headers['Content-Type']}\r\n\r\n".encode()
            message = BytesParser(policy=HTTP).parsebytes(head + request.content)
            fields: dict[str, list[bytes]] = {}
            for part in message.iter_parts():
                payload = part.get_payload(decode=True)
                assert isinstance(payload, bytes)
                fields.setdefault(
                    str(part.get_param("name", header="content-disposition")), []
                ).append(payload)
            forms.append(fields)
        return forms


def _error(status: int) -> httpx2.Response:
    return httpx2.Response(status, json={"error": {"message": f"example error {status}"}})


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Let Home Assistant load the integration from custom_components."""


@pytest.fixture(autouse=True)
async def setup_homeassistant(hass: HomeAssistant) -> None:
    """Set up what the integration's dependency conversation needs: Home Assistant's core."""
    assert await async_setup_component(hass, "homeassistant", {})


@pytest.fixture(autouse=True)
def no_retry_wait() -> Iterator[None]:
    """Let the openai client try again without waiting."""
    with patch.object(AsyncOpenAI, "_calculate_retry_timeout", return_value=0):
        yield


@pytest.fixture
def gomodel() -> Iterator[FakeGoModel]:
    """Give the integration a client whose requests the fake GoModel answers."""
    fake = FakeGoModel()
    client = httpx2.AsyncClient(transport=httpx2.MockTransport(fake.handle))
    with patch("custom_components.gomodel.client.get_async_client", return_value=client):
        yield fake


@pytest.fixture
def mock_setup_entry() -> Iterator[AsyncMock]:
    """Keep the config flow's tests from setting the entry up."""
    with patch("custom_components.gomodel.async_setup_entry", return_value=None) as setup_entry:
        yield setup_entry


@pytest.fixture
def config_entry() -> MockConfigEntry:
    """Return a config entry of the GoModel in the fixtures, without subentries."""
    return MockConfigEntry(domain=DOMAIN, title=HOST, data=ENTRY_DATA)


@pytest.fixture
def conversation_data() -> dict[str, Any]:
    """Return the data of the conversation subentry: no AI tools."""
    return {CONF_MODEL: CHAT_MODEL, CONF_PROMPT: "You answer briefly."}


def entry_with(kind: str, data: dict[str, Any], title: str) -> MockConfigEntry:
    """Return a config entry with one subentry of ``kind``."""
    return MockConfigEntry(
        domain=DOMAIN,
        title=HOST,
        data=ENTRY_DATA,
        subentries_data=[
            ConfigSubentryData(data=data, subentry_type=kind, title=title, unique_id=None)
        ],
    )


@pytest.fixture
def stt_data() -> dict[str, Any]:
    """Return the data of the speech-to-text subentry: no prompt, no keywords."""
    return {CONF_MODEL: TRANSCRIPTION_MODEL, "custom_prompt_keywords": False}


@pytest.fixture
def stt_entry(stt_data: dict[str, Any]) -> MockConfigEntry:
    """Return a config entry with one speech-to-text subentry."""
    return entry_with("stt", stt_data, TRANSCRIPTION_MODEL)


@pytest.fixture
def conversation_entry(conversation_data: dict[str, Any]) -> MockConfigEntry:
    """Return a config entry with one conversation subentry."""
    return entry_with("conversation", conversation_data, CHAT_MODEL)
