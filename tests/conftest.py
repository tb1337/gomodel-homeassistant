"""Fixtures of the integration's tests: a fake GoModel instead of a GoModel."""

import base64
import json
from dataclasses import dataclass, field
from email.parser import BytesParser
from email.policy import HTTP
from typing import TYPE_CHECKING, Any, override
from unittest.mock import AsyncMock, patch

import httpx2
import probatio
import pytest
from homeassistant.config_entries import ConfigSubentryData
from homeassistant.const import CONF_MODEL, CONF_PROMPT
from homeassistant.helpers import llm
from homeassistant.setup import async_setup_component
from openai import AsyncOpenAI
from pytest_homeassistant.common import MockConfigEntry

from custom_components.gomodel.const import DOMAIN

from .const import (
    API_KEY,
    CHAT_MODEL,
    DECISION_MODEL,
    ENTRY_DATA,
    HOST,
    IMAGE_MODEL,
    MODELS,
    SPEECH_MODEL,
    TRANSCRIPTION_MODEL,
    VOICES,
)

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Callable, Iterator
    from pathlib import Path

    from homeassistant.core import HomeAssistant


TEST_API = "gomodel_test_api"
SPEECH = b"ID3 example audio"
IMAGE = b"\x89PNG\r\n\x1a\nexample"
IMAGE_B64 = base64.b64encode(IMAGE).decode()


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


class EchoTool(llm.Tool):
    """A tool that returns what it was given."""

    name = "echo"
    description = "Return the text."
    parameters = probatio.Schema({probatio.Required("text"): str})

    @override
    async def async_call(
        self, hass: HomeAssistant, tool_input: llm.ToolInput, llm_context: llm.LLMContext
    ) -> llm.ToolResult:
        return llm.ToolResult(data={"echo": tool_input.tool_args.get("text", "")})


class EchoAPI(llm.API):
    """An API with the echo tool."""

    @override
    async def async_get_api_instance(self, llm_context: llm.LLMContext) -> llm.APIInstance:
        return llm.APIInstance(
            api=self, api_prompt="Use the echo tool.", llm_context=llm_context, tools=[EchoTool()]
        )


def tool_call(arguments: str, call_id: str = "call-1") -> dict[str, Any]:
    """Return a call of the echo tool as a model sends it."""
    return {
        "id": call_id,
        "type": "function",
        "function": {"name": "echo", "arguments": arguments},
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
    # Whole answers, streamed in chunks, or the list of chunks to stream (``LOST`` breaks it).
    chat_replies: list[dict[str, Any] | list[dict[str, Any] | None]] = field(default_factory=list)
    transcript: str = "Turn on the light."
    decision_reply: dict[str, Any] = field(default_factory=dict)
    image_reply: dict[str, Any] = field(
        default_factory=lambda: {
            "created": 0,
            "data": [{"b64_json": IMAGE_B64, "revised_prompt": "A red example cube."}],
            "output_format": "png",
            "size": "1024x768",
        }
    )
    # None stands for a model whose provider lists no voices.
    voices: list[dict[str, Any]] | None = field(default_factory=lambda: list(VOICES))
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
        routes: dict[str, Callable[[], httpx2.Response]] = {
            "/models": self._models,
            "/chat/completions": lambda: _streamed(self.chat_replies.pop(0)),
            "/audio/transcriptions": lambda: httpx2.Response(200, json={"text": self.transcript}),
            "/audio/voices": self._voices,
            "/images/generations": lambda: httpx2.Response(200, json=self.image_reply),
            "/images/edits": lambda: httpx2.Response(200, json=self.image_reply),
            "/decisions": lambda: self._decisions(request),
            "/audio/speech": lambda: httpx2.Response(
                200, content=SPEECH, headers={"Content-Type": "audio/mpeg"}
            ),
        }
        answer = routes.get(path)
        return answer() if answer else _error(404)

    def _models(self) -> httpx2.Response:
        models = [{"object": "model", "created": 0, "owned_by": "x", **m} for m in MODELS]
        return httpx2.Response(200, json={"object": "list", "data": models})

    def _decisions(self, request: httpx2.Request) -> httpx2.Response:
        if "model" not in json.loads(request.content):
            return _error(400)
        return httpx2.Response(200, json=self.decision_reply)

    def _voices(self) -> httpx2.Response:
        if self.voices is None:
            return _error(400)
        return httpx2.Response(200, json={"voices": self.voices})

    def sent(self, path: str) -> list[httpx2.Request]:
        """Return the requests sent to ``path``."""
        return [
            request for request in self.requests if request.url.path.removeprefix("/v1") == path
        ]

    def bodies(self, path: str) -> list[dict[str, Any]]:
        """Return the JSON bodies sent to ``path``."""
        return [json.loads(request.content) for request in self.sent(path)]

    def forms(self, path: str) -> list[dict[str, list[bytes]]]:
        """Return the fields of the multipart bodies sent to ``path``, each a list of values."""
        forms: list[dict[str, list[bytes]]] = []
        for request in self.sent(path):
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


LOST = None


class _Events(httpx2.AsyncByteStream):
    """Server-sent events of chunks; ``LOST`` among them breaks the connection there."""

    def __init__(self, chunks: list[dict[str, Any] | None]) -> None:
        self.chunks = chunks

    @override
    async def __aiter__(self) -> AsyncIterator[bytes]:
        for chunk in self.chunks:
            if chunk is LOST:
                msg = "connection lost"
                raise httpx2.ReadError(msg)
            yield f"data: {json.dumps(chunk)}\n\n".encode()
        yield b"data: [DONE]\n\n"


def _streamed(reply: dict[str, Any] | list[dict[str, Any] | None]) -> httpx2.Response:
    """Stream a reply as server-sent events: a whole answer in chunks, or the chunks given."""
    chunks: list[dict[str, Any] | None] = reply if isinstance(reply, list) else list(_chunks(reply))
    return httpx2.Response(
        200, headers={"Content-Type": "text/event-stream"}, stream=_Events(chunks)
    )


def _chunks(reply: dict[str, Any]) -> list[dict[str, Any]]:
    """Split an answer of chat completions into chunks as a provider streams them.

    The text comes in two pieces, each tool call in a piece with its name and one with its
    arguments, the reason to finish last.
    """
    head = {key: reply[key] for key in ("id", "created", "model")}
    chunks: list[dict[str, Any]] = []

    def chunk(delta: dict[str, Any], finish_reason: str | None = None) -> None:
        choice = {"index": 0, "delta": delta, "finish_reason": finish_reason}
        chunks.append({**head, "object": "chat.completion.chunk", "choices": [choice]})

    for choice in reply["choices"]:
        message = choice["message"]
        chunk({"role": "assistant"})
        if text := message.get("content"):
            half = len(text) // 2
            chunk({"content": text[:half]})
            chunk({"content": text[half:]})
        for index, call in enumerate(message.get("tool_calls") or []):
            function = call["function"]
            chunk(
                {
                    "tool_calls": [
                        {
                            "index": index,
                            "id": call["id"],
                            "type": "function",
                            "function": {"name": function["name"], "arguments": ""},
                        }
                    ]
                }
            )
            chunk(
                {"tool_calls": [{"index": index, "function": {"arguments": function["arguments"]}}]}
            )
        chunk({}, choice["finish_reason"])
    return chunks


def _error(status: int) -> httpx2.Response:
    return httpx2.Response(status, json={"error": {"message": f"example error {status}"}})


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Let Home Assistant load the integration from custom_components."""


@pytest.fixture(autouse=True)
async def setup_homeassistant(hass: HomeAssistant, tmp_path: Path) -> None:
    """Set up Home Assistant's core, which conversation needs, with media in the test's directory.

    AI tasks save generated images to the first media directory.
    """
    hass.config.media_dirs = {"local": str(tmp_path / "media")}
    assert await async_setup_component(hass, "homeassistant", {})


@pytest.fixture(autouse=True)
def tts_cache(tmp_path: Path) -> Iterator[None]:
    """Keep the cache of text to speech in the test's own directory."""
    with patch("homeassistant.components.tts._init_tts_cache_dir", return_value=str(tmp_path)):
        yield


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
def ai_task_entry() -> MockConfigEntry:
    """Return a config entry with one subentry of AI task data."""
    return entry_with("ai_task_data", {CONF_MODEL: CHAT_MODEL}, CHAT_MODEL)


@pytest.fixture
def evaluate_entry() -> MockConfigEntry:
    """Return a config entry with one subentry of AI task evaluation."""
    return entry_with("ai_task_evaluate", {CONF_MODEL: DECISION_MODEL}, DECISION_MODEL)


@pytest.fixture
def image_entry() -> MockConfigEntry:
    """Return a config entry with one subentry of image generation."""
    return entry_with("ai_task_image", {CONF_MODEL: IMAGE_MODEL}, IMAGE_MODEL)


@pytest.fixture
def tts_data() -> dict[str, Any]:
    """Return the data of the text-to-speech subentry."""
    return {CONF_MODEL: SPEECH_MODEL, "voice": "voice-a"}


@pytest.fixture
def tts_entry(tts_data: dict[str, Any]) -> MockConfigEntry:
    """Return a config entry with one text-to-speech subentry."""
    return entry_with("tts", tts_data, SPEECH_MODEL)


@pytest.fixture
def conversation_entry(conversation_data: dict[str, Any]) -> MockConfigEntry:
    """Return a config entry with one conversation subentry."""
    return entry_with("conversation", conversation_data, CHAT_MODEL)
