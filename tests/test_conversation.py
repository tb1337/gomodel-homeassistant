"""The conversation agent: chat completions, tool calls and failures."""

import json
import logging
from typing import TYPE_CHECKING, Any

import pytest
from homeassistant.components import conversation
from homeassistant.const import CONF_LLM_HASS_API, MATCH_ALL, STATE_UNAVAILABLE
from homeassistant.core import Context
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import intent, llm
from pytest_homeassistant.common import async_fire_time_changed

from custom_components.gomodel.const import (
    DOMAIN,
    MAX_TOOL_ITERATIONS,
    UPDATE_INTERVAL_DISCONNECTED,
)

from . import reauth_started, setup_integration
from .conftest import LOST, TEST_API, EchoAPI, EchoTool, chat_reply, subentry_id, tool_call
from .const import CHAT_MODEL, HOST

if TYPE_CHECKING:
    from freezegun.api import FrozenDateTimeFactory
    from homeassistant.core import HomeAssistant
    from pytest_homeassistant.common import MockConfigEntry

    from .conftest import FakeGoModel

AGENT = "conversation.example_provider_example_chat"


async def _converse(hass: HomeAssistant, text: str = "Hello") -> conversation.ConversationResult:
    return await conversation.async_converse(hass, text, None, Context(), agent_id=AGENT)


def _error(result: conversation.ConversationResult) -> str:
    """Return the error an answer ends with."""
    assert result.response.response_type is intent.IntentResponseType.ERROR
    speech: str = result.response.speech["plain"]["speech"]
    return speech


@pytest.fixture
def with_tools(hass: HomeAssistant, conversation_data: dict[str, Any]) -> None:
    """Give the agent the echo API."""
    llm.async_register_api(hass, EchoAPI(hass=hass, id=TEST_API, name="Echo"))
    conversation_data[CONF_LLM_HASS_API] = [TEST_API]


@pytest.mark.usefixtures("gomodel")
async def test_agent_and_device(
    hass: HomeAssistant,
    conversation_entry: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    device_registry: dr.DeviceRegistry,
) -> None:
    """The subentry is a service device named after its model, with one agent."""
    assert await setup_integration(hass, conversation_entry)

    entity = entity_registry.async_get(AGENT)
    assert entity is not None
    assert entity.unique_id == subentry_id(conversation_entry, "conversation")
    assert entity.config_subentry_id == entity.unique_id
    (device,) = dr.async_entries_for_config_entry(device_registry, conversation_entry.entry_id)
    assert device.identifiers == {(DOMAIN, entity.unique_id)}
    assert device.name == CHAT_MODEL
    assert device.model == CHAT_MODEL
    assert device.entry_type is dr.DeviceEntryType.SERVICE
    state = hass.states.get(AGENT)
    assert state is not None
    assert state.attributes["supported_features"] == 0
    assert conversation.async_get_conversation_languages(hass, AGENT) == MATCH_ALL


async def test_answer(
    hass: HomeAssistant, gomodel: FakeGoModel, conversation_entry: MockConfigEntry
) -> None:
    """The agent sends the prompt and the user's text, and says the model's answer."""
    assert await setup_integration(hass, conversation_entry)
    gomodel.chat_replies.append(chat_reply("Hi there."))

    result = await _converse(hass)

    assert result.response.response_type is intent.IntentResponseType.ACTION_DONE
    assert result.response.speech["plain"]["speech"] == "Hi there."
    (body,) = gomodel.bodies("/chat/completions")
    assert body["model"] == CHAT_MODEL
    assert body["user"] == result.conversation_id
    assert "tools" not in body
    assert [message["role"] for message in body["messages"]] == ["system", "user"]
    assert "You answer briefly." in body["messages"][0]["content"]
    assert body["messages"][1]["content"] == "Hello"


@pytest.mark.usefixtures("with_tools")
async def testtool_call(
    hass: HomeAssistant, gomodel: FakeGoModel, conversation_entry: MockConfigEntry
) -> None:
    """A tool the model calls runs, and its result goes back to the model."""
    assert await setup_integration(hass, conversation_entry)
    gomodel.chat_replies.extend(
        [chat_reply(tool_calls=[tool_call('{"text": "ping"}')]), chat_reply("It said ping.")]
    )

    result = await _converse(hass)

    assert result.response.speech["plain"]["speech"] == "It said ping."
    state = hass.states.get(AGENT)
    assert state is not None
    assert state.attributes["supported_features"] == conversation.ConversationEntityFeature.CONTROL
    first, second = gomodel.bodies("/chat/completions")
    assert first["tools"] == [
        {
            "type": "function",
            "function": {
                "name": "echo",
                "description": "Return the text.",
                "parameters": {
                    "type": "object",
                    "properties": {"text": {"type": "string"}},
                    "required": ["text"],
                    "additionalProperties": False,
                },
            },
        }
    ]
    assert second["messages"][-2]["tool_calls"][0]["function"] == {
        "name": "echo",
        "arguments": '{"text":"ping"}',
    }
    assert second["messages"][-1]["role"] == "tool"
    assert second["messages"][-1]["tool_call_id"] == "call-1"
    assert json.loads(second["messages"][-1]["content"]) == {
        "data": {"echo": "ping"},
        "error": False,
    }


@pytest.mark.usefixtures("with_tools")
async def test_tool_without_description(
    hass: HomeAssistant,
    gomodel: FakeGoModel,
    conversation_entry: MockConfigEntry,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A tool without a description is offered without one."""
    monkeypatch.setattr(EchoTool, "description", None)
    assert await setup_integration(hass, conversation_entry)
    gomodel.chat_replies.append(chat_reply("Hi there."))

    await _converse(hass)

    (body,) = gomodel.bodies("/chat/completions")
    (tool,) = body["tools"]
    assert tool["function"].keys() == {"name", "parameters"}


@pytest.mark.usefixtures("with_tools")
async def test_tool_rounds_end(
    hass: HomeAssistant,
    gomodel: FakeGoModel,
    conversation_entry: MockConfigEntry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A model that keeps calling tools is stopped after the last round."""
    assert await setup_integration(hass, conversation_entry)
    gomodel.chat_replies.extend(
        chat_reply(tool_calls=[tool_call('{"text": "again"}', f"call-{round_}")])
        for round_ in range(MAX_TOOL_ITERATIONS)
    )

    await _converse(hass)

    assert len(gomodel.bodies("/chat/completions")) == MAX_TOOL_ITERATIONS
    assert "Stopped after 10 rounds of tool calls" in caplog.text


@pytest.mark.usefixtures("with_tools")
async def test_tool_arguments_no_json(
    hass: HomeAssistant, gomodel: FakeGoModel, conversation_entry: MockConfigEntry
) -> None:
    """Arguments of a tool call that are no JSON end the answer with an error."""
    assert await setup_integration(hass, conversation_entry)
    gomodel.chat_replies.append(chat_reply(tool_calls=[tool_call("{not json")]))

    result = await _converse(hass)

    assert _error(result) == "The model called a tool with arguments that are no JSON"


async def test_unknown_api(
    hass: HomeAssistant,
    gomodel: FakeGoModel,
    conversation_entry: MockConfigEntry,
    conversation_data: dict[str, Any],
) -> None:
    """An API that is gone ends the answer with an error before GoModel is asked."""
    conversation_data[CONF_LLM_HASS_API] = ["gone"]
    assert await setup_integration(hass, conversation_entry)

    result = await _converse(hass)

    assert _error(result) == "Error preparing LLM API"
    assert gomodel.bodies("/chat/completions") == []


async def test_no_choices(
    hass: HomeAssistant, gomodel: FakeGoModel, conversation_entry: MockConfigEntry
) -> None:
    """An answer without choices is an error."""
    assert await setup_integration(hass, conversation_entry)
    gomodel.chat_replies.append({**chat_reply(), "choices": []})

    result = await _converse(hass)

    assert _error(result) == "GoModel returned no answer"


async def test_refused_request(
    hass: HomeAssistant, gomodel: FakeGoModel, conversation_entry: MockConfigEntry
) -> None:
    """A request GoModel refuses is an error; the agent stays available."""
    assert await setup_integration(hass, conversation_entry)
    gomodel.failures["/chat/completions"] = 400

    result = await _converse(hass)

    assert _error(result).startswith("GoModel could not answer: Error code: 400")
    state = hass.states.get(AGENT)
    assert state is not None
    assert state.state != STATE_UNAVAILABLE


async def test_unreachable_until_back(
    hass: HomeAssistant,
    gomodel: FakeGoModel,
    conversation_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A GoModel that does not answer makes the agent unavailable until it answers again.

    The client tries an entity's request again before it gives up.
    """
    assert await setup_integration(hass, conversation_entry)
    gomodel.failures["/chat/completions"] = None

    result = await _converse(hass)
    await hass.async_block_till_done()

    assert _error(result) == "Failed to connect to GoModel"
    assert len(gomodel.sent("/chat/completions")) > 1
    state = hass.states.get(AGENT)
    assert state is not None
    assert state.state == STATE_UNAVAILABLE

    freezer.tick(UPDATE_INTERVAL_DISCONNECTED)
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)

    state = hass.states.get(AGENT)
    assert state is not None
    assert state.state != STATE_UNAVAILABLE


async def test_outage_logged_once(
    hass: HomeAssistant,
    gomodel: FakeGoModel,
    conversation_entry: MockConfigEntry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """An outage a request finds is logged once, and so is the request GoModel answers again."""
    caplog.set_level(logging.INFO, logger="custom_components.gomodel")
    assert await setup_integration(hass, conversation_entry)
    gomodel.failures["/chat/completions"] = None

    await _converse(hass)
    await _converse(hass)

    assert caplog.text.count(f"{HOST} does not answer: Connection error.") == 1
    assert "answers again" not in caplog.text

    del gomodel.failures["/chat/completions"]
    gomodel.chat_replies.extend([chat_reply("Hi there."), chat_reply("Hi there.")])

    await _converse(hass)
    await _converse(hass)

    assert caplog.text.count(f"{HOST} answers again") == 1
    assert caplog.text.count("does not answer") == 1


async def test_refused_key(
    hass: HomeAssistant, gomodel: FakeGoModel, conversation_entry: MockConfigEntry
) -> None:
    """A key GoModel refuses on a request starts the reauthentication."""
    assert await setup_integration(hass, conversation_entry)
    gomodel.key = "sk-example-other"

    result = await _converse(hass)
    await hass.async_block_till_done()

    assert _error(result) == "GoModel does not accept the API key"
    assert reauth_started(hass)


def _chunk(delta: dict[str, Any] | None = None, finish_reason: str | None = None) -> dict[str, Any]:
    choices = (
        [] if delta is None else [{"index": 0, "delta": delta, "finish_reason": finish_reason}]
    )
    return {
        "id": "chatcmpl-example",
        "object": "chat.completion.chunk",
        "created": 0,
        "model": CHAT_MODEL,
        "choices": choices,
    }


async def test_streamed(
    hass: HomeAssistant, gomodel: FakeGoModel, conversation_entry: MockConfigEntry
) -> None:
    """The answer is asked for as a stream and put together from its pieces; usage is skipped."""
    assert await setup_integration(hass, conversation_entry)
    gomodel.chat_replies.append(
        [
            _chunk({"role": "assistant", "content": "Hi "}),
            _chunk({"content": "there."}),
            _chunk({}, "stop"),
            _chunk(),
        ]
    )

    result = await _converse(hass)

    assert result.response.speech["plain"]["speech"] == "Hi there."
    assert gomodel.bodies("/chat/completions")[0]["stream"] is True


@pytest.mark.usefixtures("with_tools")
async def test_tool_calls_without_finish(
    hass: HomeAssistant, gomodel: FakeGoModel, conversation_entry: MockConfigEntry
) -> None:
    """Tool calls of a stream that ends without a reason still run, in their order."""
    assert await setup_integration(hass, conversation_entry)
    gomodel.chat_replies.extend(
        [
            [
                _chunk(
                    {
                        "role": "assistant",
                        "tool_calls": [
                            {"index": 1, "id": "call-2", "function": {"name": "echo"}},
                            {"index": 0, "id": "call-1", "function": {"name": "echo"}},
                        ],
                    }
                ),
                _chunk({"tool_calls": [{"index": 0, "function": {"arguments": '{"text": "a"}'}}]}),
            ],
            chat_reply("Done."),
        ]
    )

    result = await _converse(hass)

    assert result.response.speech["plain"]["speech"] == "Done."
    second = gomodel.bodies("/chat/completions")[1]
    assert [call["id"] for call in second["messages"][-3]["tool_calls"]] == ["call-1", "call-2"]
    assert second["messages"][-3]["tool_calls"][1]["function"]["arguments"] == "{}"


async def test_no_chunks(
    hass: HomeAssistant, gomodel: FakeGoModel, conversation_entry: MockConfigEntry
) -> None:
    """A stream without any choice is no answer."""
    assert await setup_integration(hass, conversation_entry)
    gomodel.chat_replies.append([_chunk()])

    result = await _converse(hass)

    assert _error(result) == "GoModel returned no answer"


async def test_lost_midway(
    hass: HomeAssistant, gomodel: FakeGoModel, conversation_entry: MockConfigEntry
) -> None:
    """A stream that breaks off is an error, and the agent is unavailable until GoModel answers."""
    assert await setup_integration(hass, conversation_entry)
    gomodel.chat_replies.append([_chunk({"role": "assistant", "content": "Hi"}), LOST])

    result = await _converse(hass)
    await hass.async_block_till_done()

    assert _error(result) == "Failed to connect to GoModel"
    state = hass.states.get(AGENT)
    assert state is not None
    assert state.state == STATE_UNAVAILABLE
