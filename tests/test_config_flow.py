"""The config flow: address and key, checked against GoModel; a new key when it refuses one."""

from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import pytest
from homeassistant.config_entries import SOURCE_RECONFIGURE, SOURCE_USER
from homeassistant.const import (
    CONF_API_KEY,
    CONF_LLM_HASS_API,
    CONF_MODEL,
    CONF_NAME,
    CONF_PROMPT,
    CONF_URL,
)
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import llm
from homeassistant.helpers.selector import TextSelector
from pytest_homeassistant.common import MockConfigEntry

from custom_components.gomodel.config_flow import _host
from custom_components.gomodel.const import DOMAIN

from . import setup_integration
from .conftest import subentry_id
from .const import (
    API_KEY,
    CHAT_MODEL,
    DECISION_MODEL,
    ENTRY_DATA,
    HOST,
    IMAGE_MODEL,
    NEW_API_KEY,
    PLAIN_MODEL,
    ROUTER_MODEL,
    SPEECH_MODEL,
    TRANSCRIPTION_MODEL,
    URL,
)

if TYPE_CHECKING:
    from unittest.mock import AsyncMock

    from homeassistant.config_entries import SubentryFlowContext, SubentryFlowResult
    from homeassistant.core import HomeAssistant

    from .conftest import FakeGoModel


async def _start(hass: HomeAssistant) -> str:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["errors"] == {}
    return result["flow_id"]


@pytest.mark.parametrize(
    "entered",
    [
        URL,
        "http://gomodel.example.com:8080",
        " http://gomodel.example.com:8080/ ",
        "http://gomodel.example.com:8080/v1/",
    ],
)
@pytest.mark.usefixtures("mock_setup_entry")
async def test_user(hass: HomeAssistant, gomodel: FakeGoModel, entered: str) -> None:
    """The address ends in ``/v1``, the key goes as a bearer token, the host names the entry."""
    flow_id = await _start(hass)

    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_URL: entered, CONF_API_KEY: f" {API_KEY} "}
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == HOST
    assert result["data"] == ENTRY_DATA
    assert [str(request.url) for request in gomodel.requests] == [f"{URL}/models"]


@pytest.mark.parametrize(
    ("status", "error"),
    [
        (401, "invalid_auth"),
        (403, "invalid_auth"),
        (404, "cannot_connect"),
        (500, "cannot_connect"),
        (None, "cannot_connect"),
    ],
)
@pytest.mark.usefixtures("mock_setup_entry")
async def test_user_errors(
    hass: HomeAssistant, gomodel: FakeGoModel, status: int | None, error: str
) -> None:
    """A refusal or no answer shows its error at once, and the form takes the address again."""
    gomodel.status = status
    flow_id = await _start(hass)

    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_URL: URL, CONF_API_KEY: API_KEY}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": error}
    assert len(gomodel.requests) == 1

    gomodel.status = 200
    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_URL: URL, CONF_API_KEY: API_KEY}
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY


@pytest.mark.parametrize(
    ("url", "host"),
    [
        (URL, HOST),
        ("http://user:secret@gomodel.example.com:8080/v1", HOST),
        ("https://gomodel.example.com/v1", "gomodel.example.com"),
        ("http://[::1]:8080/v1", "[::1]:8080"),
    ],
)
def test_host(url: str, host: str) -> None:
    """An entry is named by host and port, never by credentials in its address."""
    assert _host(url) == host


@pytest.mark.usefixtures("gomodel", "mock_setup_entry")
async def test_user_unexpected_error(hass: HomeAssistant) -> None:
    """An error nobody expected shows as unknown."""
    flow_id = await _start(hass)

    with patch("custom_components.gomodel.config_flow.list_models", side_effect=ValueError):
        result = await hass.config_entries.flow.async_configure(
            flow_id, {CONF_URL: URL, CONF_API_KEY: API_KEY}
        )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "unknown"}


@pytest.mark.usefixtures("mock_setup_entry")
async def test_user_already_configured(
    hass: HomeAssistant, gomodel: FakeGoModel, config_entry: MockConfigEntry
) -> None:
    """The same address cannot be set up twice, and GoModel is not asked."""
    config_entry.add_to_hass(hass)
    flow_id = await _start(hass)

    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_URL: "http://gomodel.example.com:8080/", CONF_API_KEY: NEW_API_KEY}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert gomodel.requests == []


async def test_reauth(
    hass: HomeAssistant, gomodel: FakeGoModel, config_entry: MockConfigEntry
) -> None:
    """A refused key starts the reauthentication; the new key is checked, kept and loaded."""
    assert await setup_integration(hass, config_entry)
    gomodel.key = NEW_API_KEY

    result = await config_entry.start_reauth_flow(hass)

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reauth_confirm"
    assert result["description_placeholders"] == {"name": HOST}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_KEY: API_KEY}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_KEY: f" {NEW_API_KEY} "}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert config_entry.data == {CONF_URL: URL, CONF_API_KEY: NEW_API_KEY}
    assert gomodel.requests[-1].headers["Authorization"] == f"Bearer {NEW_API_KEY}"


@pytest.mark.usefixtures("gomodel")
async def test_flow_starts_no_setup_twice(hass: HomeAssistant, mock_setup_entry: AsyncMock) -> None:
    """A created entry is set up once."""
    flow_id = await _start(hass)

    await hass.config_entries.flow.async_configure(flow_id, {CONF_URL: URL, CONF_API_KEY: API_KEY})
    await hass.async_block_till_done()

    assert len(mock_setup_entry.mock_calls) == 1


async def _start_conversation(
    hass: HomeAssistant, entry: MockConfigEntry, source: str = SOURCE_USER
) -> SubentryFlowResult:
    context: SubentryFlowContext = {"source": source}
    if source == SOURCE_RECONFIGURE:
        context["subentry_id"] = subentry_id(entry, "conversation")
    return await hass.config_entries.subentries.async_init(
        (entry.entry_id, "conversation"), context=context
    )


def _suggested(result: SubentryFlowResult) -> dict[str, Any]:
    assert result["data_schema"] is not None
    return {
        str(key): key.description["suggested_value"]
        for key in result["data_schema"].schema
        if key.description and "suggested_value" in key.description
    }


def _defaults(result: SubentryFlowResult) -> dict[str, Any]:
    assert result["data_schema"] is not None
    return {
        str(key): key.default()
        for key in result["data_schema"].schema
        if callable(getattr(key, "default", None))
    }


@pytest.mark.usefixtures("gomodel")
async def test_add_conversation(hass: HomeAssistant, config_entry: MockConfigEntry) -> None:
    """A new agent offers the chat models and those without a mode, with recommended options.

    It takes the name typed, which names its device and entity.
    """
    assert await setup_integration(hass, config_entry)

    result = await _start_conversation(hass, config_entry)

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "init"
    assert result["data_schema"] is not None
    selector = result["data_schema"].schema[CONF_MODEL]
    assert selector.config["options"] == [
        {"value": CHAT_MODEL, "label": f"Example Chat ({CHAT_MODEL})"},
        {"value": PLAIN_MODEL, "label": PLAIN_MODEL},
    ]
    assert _suggested(result) == {
        CONF_PROMPT: llm.DEFAULT_INSTRUCTIONS_PROMPT,
        CONF_LLM_HASS_API: [llm.LLM_API_ASSIST],
    }
    assert _defaults(result) == {CONF_NAME: "GoModel Conversation"}

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {
            CONF_NAME: " Kitchen Helper ",
            CONF_MODEL: CHAT_MODEL,
            CONF_PROMPT: "Be brief.",
            CONF_LLM_HASS_API: [],
        },
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    (subentry,) = config_entry.subentries.values()
    assert subentry.title == "Kitchen Helper"
    assert subentry.data == {CONF_MODEL: CHAT_MODEL, CONF_PROMPT: "Be brief."}
    assert hass.states.get("conversation.kitchen_helper") is not None


@pytest.mark.usefixtures("gomodel")
async def test_reconfigure_conversation(
    hass: HomeAssistant, conversation_entry: MockConfigEntry
) -> None:
    """A changed agent shows its options, and an API that is gone no longer comes picked."""
    conversation_entry.add_to_hass(hass)
    subentry = conversation_entry.subentries[subentry_id(conversation_entry, "conversation")]
    hass.config_entries.async_update_subentry(
        conversation_entry,
        subentry,
        data={**subentry.data, CONF_LLM_HASS_API: [llm.LLM_API_ASSIST, "gone"]},
    )
    assert await setup_integration(hass, conversation_entry)

    result = await _start_conversation(hass, conversation_entry, SOURCE_RECONFIGURE)

    assert _suggested(result) == {
        CONF_MODEL: CHAT_MODEL,
        CONF_PROMPT: "You answer briefly.",
        CONF_LLM_HASS_API: [llm.LLM_API_ASSIST],
    }
    assert result["data_schema"] is not None
    assert CONF_NAME not in result["data_schema"].schema

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {CONF_MODEL: PLAIN_MODEL, CONF_LLM_HASS_API: [llm.LLM_API_ASSIST]},
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    changed = conversation_entry.subentries[subentry.subentry_id]
    assert changed.title == subentry.title
    assert changed.data == {CONF_MODEL: PLAIN_MODEL, CONF_LLM_HASS_API: [llm.LLM_API_ASSIST]}


@pytest.mark.parametrize(
    ("status", "reason"), [(401, "invalid_auth"), (500, "cannot_connect"), (None, "cannot_connect")]
)
async def test_conversation_models_fail(
    hass: HomeAssistant,
    gomodel: FakeGoModel,
    config_entry: MockConfigEntry,
    status: int | None,
    reason: str,
) -> None:
    """Models GoModel does not list end the flow with the reason, after one request."""
    assert await setup_integration(hass, config_entry)
    gomodel.failures["/models"] = status
    gomodel.requests.clear()

    result = await _start_conversation(hass, config_entry)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == reason
    assert len(gomodel.requests) == 1


@pytest.mark.parametrize(
    "kind", ["ai_task_data", "ai_task_evaluate", "ai_task_image", "stt", "tts"]
)
async def test_models_fail(
    hass: HomeAssistant, gomodel: FakeGoModel, config_entry: MockConfigEntry, kind: str
) -> None:
    """Every other kind of subentry ends its flow the same way, after one request."""
    assert await setup_integration(hass, config_entry)
    gomodel.failures["/models"] = None
    gomodel.requests.clear()

    result = await hass.config_entries.subentries.async_init(
        (config_entry.entry_id, kind), context={"source": SOURCE_USER}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "cannot_connect"
    assert len(gomodel.requests) == 1


@pytest.mark.usefixtures("gomodel")
async def test_conversation_models_unexpected_error(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """An error nobody expected while fetching the models ends the flow as unknown."""
    assert await setup_integration(hass, config_entry)

    with patch("custom_components.gomodel.config_flow.list_models", side_effect=ValueError):
        result = await _start_conversation(hass, config_entry)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "unknown"


@pytest.mark.usefixtures("gomodel")
async def test_conversation_entry_not_loaded(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """An entry that is not loaded takes no new agent."""
    config_entry.add_to_hass(hass)

    result = await _start_conversation(hass, config_entry)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "entry_not_loaded"


@pytest.mark.usefixtures("gomodel")
async def test_reauth_same_key_reloads(hass: HomeAssistant, config_entry: MockConfigEntry) -> None:
    """The same key again reloads the entry, which no update listener does then."""
    assert await setup_integration(hass, config_entry)
    result = await config_entry.start_reauth_flow(hass)

    with patch.object(hass.config_entries, "async_schedule_reload") as reload:
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_API_KEY: API_KEY}
        )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    reload.assert_called_once_with(config_entry.entry_id)


@pytest.mark.usefixtures("gomodel")
async def test_add_stt(hass: HomeAssistant, config_entry: MockConfigEntry) -> None:
    """Speech to text offers the transcription models; empty prompt and keywords are dropped."""
    assert await setup_integration(hass, config_entry)

    result = await hass.config_entries.subentries.async_init(
        (config_entry.entry_id, "stt"), context={"source": SOURCE_USER}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["data_schema"] is not None
    assert [
        option["value"] for option in result["data_schema"].schema[CONF_MODEL].config["options"]
    ] == [
        TRANSCRIPTION_MODEL,
        PLAIN_MODEL,
    ]

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {
            CONF_MODEL: TRANSCRIPTION_MODEL,
            "custom_prompt_keywords": True,
            "prompt": "",
            "keywords": "",
        },
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    (subentry,) = config_entry.get_subentries_of_type("stt")
    assert subentry.title == "GoModel STT"
    assert subentry.data == {CONF_MODEL: TRANSCRIPTION_MODEL, "custom_prompt_keywords": True}
    assert hass.states.get("stt.gomodel_stt") is not None


@pytest.mark.usefixtures("gomodel")
async def test_add_stt_with_prompt(hass: HomeAssistant, config_entry: MockConfigEntry) -> None:
    """A prompt and keywords somebody typed are kept."""
    assert await setup_integration(hass, config_entry)
    result = await hass.config_entries.subentries.async_init(
        (config_entry.entry_id, "stt"), context={"source": SOURCE_USER}
    )
    options = {
        CONF_MODEL: TRANSCRIPTION_MODEL,
        "custom_prompt_keywords": True,
        "prompt": "Names: Anna",
        "keywords": "Anna, Ben",
    }

    result = await hass.config_entries.subentries.async_configure(result["flow_id"], options)

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == options


@pytest.mark.parametrize(
    "stt_data",
    [{CONF_MODEL: TRANSCRIPTION_MODEL, "custom_prompt_keywords": True, "prompt": "Names: Anna"}],
)
@pytest.mark.usefixtures("gomodel")
async def test_reconfigure_stt(hass: HomeAssistant, stt_entry: MockConfigEntry) -> None:
    """A changed speech-to-text entity shows its options; hidden prompt and keywords are gone."""
    assert await setup_integration(hass, stt_entry)

    result = await hass.config_entries.subentries.async_init(
        (stt_entry.entry_id, "stt"),
        context={"source": SOURCE_RECONFIGURE, "subentry_id": subentry_id(stt_entry, "stt")},
    )

    assert _suggested(result) == {
        CONF_MODEL: TRANSCRIPTION_MODEL,
        "custom_prompt_keywords": True,
        "prompt": "Names: Anna",
    }

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {CONF_MODEL: PLAIN_MODEL, "custom_prompt_keywords": False, "prompt": "Names: Anna"},
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    (subentry,) = stt_entry.get_subentries_of_type("stt")
    # Home Assistant drops the fields the toggle hides.
    assert subentry.data == {CONF_MODEL: PLAIN_MODEL, "custom_prompt_keywords": False}


async def _start_tts(
    hass: HomeAssistant, entry: MockConfigEntry, source: str = SOURCE_USER
) -> SubentryFlowResult:
    context: SubentryFlowContext = {"source": source}
    if source == SOURCE_RECONFIGURE:
        context["subentry_id"] = subentry_id(entry, "tts")
    return await hass.config_entries.subentries.async_init((entry.entry_id, "tts"), context=context)


async def test_add_tts(
    hass: HomeAssistant, gomodel: FakeGoModel, config_entry: MockConfigEntry
) -> None:
    """Text to speech asks for a speech model, then for one of its voices."""
    assert await setup_integration(hass, config_entry)

    result = await _start_tts(hass, config_entry)

    assert result["step_id"] == "init"
    assert result["data_schema"] is not None
    assert [
        option["value"] for option in result["data_schema"].schema[CONF_MODEL].config["options"]
    ] == [
        SPEECH_MODEL,
        PLAIN_MODEL,
    ]

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {CONF_NAME: "Announcer", CONF_MODEL: SPEECH_MODEL}
    )

    assert result["step_id"] == "voice"
    assert result["description_placeholders"] == {"model": SPEECH_MODEL}
    assert result["data_schema"] is not None
    config = result["data_schema"].schema["voice"].config
    assert config["options"] == [
        {"value": "voice-a", "label": "Voice A (voice-a)"},
        {"value": "voice-b", "label": "voice-b"},
    ]
    assert config["custom_value"]
    assert gomodel.requests[-1].url.params["model"] == SPEECH_MODEL

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"voice": " voice-b "}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    (subentry,) = config_entry.get_subentries_of_type("tts")
    assert subentry.title == "Announcer"
    assert subentry.data == {CONF_MODEL: SPEECH_MODEL, "voice": "voice-b"}
    assert hass.states.get("tts.announcer") is not None


async def test_tts_voice_typed(
    hass: HomeAssistant, gomodel: FakeGoModel, config_entry: MockConfigEntry
) -> None:
    """A model whose provider lists no voices takes a typed voice."""
    assert await setup_integration(hass, config_entry)
    gomodel.voices = None
    result = await _start_tts(hass, config_entry)

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {CONF_MODEL: PLAIN_MODEL}
    )

    assert result["step_id"] == "voice"
    assert result["data_schema"] is not None
    assert isinstance(result["data_schema"].schema["voice"], TextSelector)


async def test_tts_voice_required(
    hass: HomeAssistant, gomodel: FakeGoModel, config_entry: MockConfigEntry
) -> None:
    """A voice of blanks is asked for again, without asking GoModel for the voices again."""
    assert await setup_integration(hass, config_entry)
    result = await _start_tts(hass, config_entry)
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {CONF_MODEL: SPEECH_MODEL}
    )

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"voice": "  "}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "voice"
    assert result["errors"] == {"voice": "voice_required"}
    assert result["data_schema"] is not None
    assert len(result["data_schema"].schema["voice"].config["options"]) == 2
    assert len(gomodel.sent("/audio/voices")) == 1

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"voice": "voice-a"}
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {CONF_MODEL: SPEECH_MODEL, "voice": "voice-a"}


@pytest.mark.parametrize(("status", "reason"), [(401, "invalid_auth"), (None, "cannot_connect")])
async def test_tts_voices_fail(
    hass: HomeAssistant,
    gomodel: FakeGoModel,
    config_entry: MockConfigEntry,
    status: int | None,
    reason: str,
) -> None:
    """Voices GoModel does not list for another reason end the flow, after one request."""
    assert await setup_integration(hass, config_entry)
    result = await _start_tts(hass, config_entry)
    gomodel.failures["/audio/voices"] = status

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {CONF_MODEL: SPEECH_MODEL}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == reason
    assert len(gomodel.sent("/audio/voices")) == 1


@pytest.mark.parametrize(
    ("model", "voice"), [(SPEECH_MODEL, {"voice": "voice-a"}), (PLAIN_MODEL, {})]
)
@pytest.mark.usefixtures("gomodel")
async def test_reconfigure_tts(
    hass: HomeAssistant,
    tts_entry: MockConfigEntry,
    model: str,
    voice: dict[str, str],
) -> None:
    """A changed entity suggests its voice while the model stays."""
    assert await setup_integration(hass, tts_entry)
    result = await _start_tts(hass, tts_entry, SOURCE_RECONFIGURE)

    assert _suggested(result) == {CONF_MODEL: SPEECH_MODEL}

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {CONF_MODEL: model}
    )

    assert _suggested(result) == voice

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"voice": "voice-b"}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    (subentry,) = tts_entry.get_subentries_of_type("tts")
    assert subentry.title == SPEECH_MODEL
    assert subentry.data == {CONF_MODEL: model, "voice": "voice-b"}


@pytest.mark.usefixtures("gomodel")
async def test_add_ai_task(hass: HomeAssistant, config_entry: MockConfigEntry) -> None:
    """An AI task offers the chat models and those without a mode."""
    assert await setup_integration(hass, config_entry)

    result = await hass.config_entries.subentries.async_init(
        (config_entry.entry_id, "ai_task_data"), context={"source": SOURCE_USER}
    )

    assert result["data_schema"] is not None
    assert [
        option["value"] for option in result["data_schema"].schema[CONF_MODEL].config["options"]
    ] == [
        CHAT_MODEL,
        PLAIN_MODEL,
    ]

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {CONF_MODEL: CHAT_MODEL}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    (subentry,) = config_entry.get_subentries_of_type("ai_task_data")
    assert subentry.title == "GoModel AI Task"
    assert subentry.data == {CONF_MODEL: CHAT_MODEL}
    assert hass.states.get("ai_task.gomodel_ai_task") is not None


@pytest.mark.usefixtures("gomodel")
async def test_reconfigure_ai_task(hass: HomeAssistant, ai_task_entry: MockConfigEntry) -> None:
    """A changed AI task shows its model and keeps the new one, and its name."""
    assert await setup_integration(hass, ai_task_entry)

    result = await hass.config_entries.subentries.async_init(
        (ai_task_entry.entry_id, "ai_task_data"),
        context={
            "source": SOURCE_RECONFIGURE,
            "subentry_id": subentry_id(ai_task_entry, "ai_task_data"),
        },
    )

    assert _suggested(result) == {CONF_MODEL: CHAT_MODEL}

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {CONF_MODEL: PLAIN_MODEL}
    )

    assert result["reason"] == "reconfigure_successful"
    (subentry,) = ai_task_entry.get_subentries_of_type("ai_task_data")
    assert subentry.title == CHAT_MODEL
    assert subentry.data == {CONF_MODEL: PLAIN_MODEL}


@pytest.mark.usefixtures("gomodel")
async def test_add_image(hass: HomeAssistant, config_entry: MockConfigEntry) -> None:
    """Image generation offers the image models and those without a mode."""
    assert await setup_integration(hass, config_entry)

    result = await hass.config_entries.subentries.async_init(
        (config_entry.entry_id, "ai_task_image"), context={"source": SOURCE_USER}
    )

    assert result["data_schema"] is not None
    assert [
        option["value"] for option in result["data_schema"].schema[CONF_MODEL].config["options"]
    ] == [IMAGE_MODEL, PLAIN_MODEL]

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {CONF_MODEL: IMAGE_MODEL}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert hass.states.get("ai_task.gomodel_image") is not None


async def test_add_evaluate(
    hass: HomeAssistant, gomodel: FakeGoModel, config_entry: MockConfigEntry
) -> None:
    """An evaluation offers the models named as decision models, and takes a typed one."""
    assert await setup_integration(hass, config_entry)

    result = await hass.config_entries.subentries.async_init(
        (config_entry.entry_id, "ai_task_evaluate"), context={"source": SOURCE_USER}
    )

    assert result["data_schema"] is not None
    config = result["data_schema"].schema[CONF_MODEL].config
    assert [option["value"] for option in config["options"]] == [DECISION_MODEL, ROUTER_MODEL]
    assert config["custom_value"]
    assert gomodel.bodies("/decisions") == [{}]

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {CONF_NAME: " ", CONF_MODEL: "example-provider/typed"}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "GoModel Evaluation"
    assert result["data"] == {CONF_MODEL: "example-provider/typed"}


@pytest.mark.parametrize(
    ("status", "reason"),
    [(404, "no_decisions"), (401, "invalid_auth"), (None, "cannot_connect")],
)
async def test_evaluate_without_decisions(
    hass: HomeAssistant,
    gomodel: FakeGoModel,
    config_entry: MockConfigEntry,
    status: int | None,
    reason: str,
) -> None:
    """An evaluation stops where GoModel has no provider of decisions, or cannot be asked."""
    assert await setup_integration(hass, config_entry)
    gomodel.failures["/decisions"] = status

    result = await hass.config_entries.subentries.async_init(
        (config_entry.entry_id, "ai_task_evaluate"), context={"source": SOURCE_USER}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == reason
    assert len(gomodel.sent("/decisions")) == 1


async def test_reconfigure(
    hass: HomeAssistant, gomodel: FakeGoModel, config_entry: MockConfigEntry
) -> None:
    """A new address is checked with the entry's key, kept and loaded."""
    assert await setup_integration(hass, config_entry)

    result = await config_entry.start_reconfigure_flow(hass)

    assert result["step_id"] == "reconfigure"
    assert result["description_placeholders"] == {
        "example_url": "http://gomodel.example.com:8080",
        "name": HOST,
    }

    gomodel.status = None
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_URL: "http://gomodel.example.org/"}
    )

    assert result["errors"] == {"base": "cannot_connect"}

    gomodel.status = 200
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_URL: "http://gomodel.example.org/"}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert config_entry.data == {CONF_URL: "http://gomodel.example.org/v1", CONF_API_KEY: API_KEY}
    assert config_entry.title == "gomodel.example.org"
    assert str(config_entry.runtime_data.client.base_url) == "http://gomodel.example.org/v1/"


@pytest.mark.usefixtures("gomodel")
async def test_reconfigure_keeps_a_name(hass: HomeAssistant) -> None:
    """An entry somebody renamed keeps its name with a new address."""
    entry = MockConfigEntry(domain=DOMAIN, title="Gateway", data=ENTRY_DATA)
    assert await setup_integration(hass, entry)
    result = await entry.start_reconfigure_flow(hass)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_URL: "http://gomodel.example.org"}
    )
    await hass.async_block_till_done()

    assert result["reason"] == "reconfigure_successful"
    assert entry.data[CONF_URL] == "http://gomodel.example.org/v1"
    assert entry.title == "Gateway"


@pytest.mark.usefixtures("gomodel")
async def test_reconfigure_same_address(hass: HomeAssistant, config_entry: MockConfigEntry) -> None:
    """The same address again is no conflict with the entry itself, and reloads it."""
    assert await setup_integration(hass, config_entry)
    result = await config_entry.start_reconfigure_flow(hass)

    with patch.object(hass.config_entries, "async_schedule_reload") as reload:
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_URL: URL})

    assert result["reason"] == "reconfigure_successful"
    reload.assert_called_once_with(config_entry.entry_id)


@pytest.mark.usefixtures("gomodel")
async def test_reconfigure_to_another_entry(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """The address of another entry is refused."""
    other = MockConfigEntry(
        domain=DOMAIN, data={CONF_URL: "http://other.example.com/v1", CONF_API_KEY: API_KEY}
    )
    other.add_to_hass(hass)
    assert await setup_integration(hass, config_entry)
    result = await config_entry.start_reconfigure_flow(hass)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_URL: "http://other.example.com"}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
