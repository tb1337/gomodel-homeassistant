"""The config flow: address and key, checked against GoModel; a new key when it refuses one."""

from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import pytest
from homeassistant.config_entries import SOURCE_RECONFIGURE, SOURCE_USER
from homeassistant.const import CONF_API_KEY, CONF_LLM_HASS_API, CONF_MODEL, CONF_PROMPT, CONF_URL
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import llm

from custom_components.gomodel.const import DOMAIN

from . import setup_integration
from .conftest import subentry_id
from .const import (
    API_KEY,
    CHAT_MODEL,
    ENTRY_DATA,
    HOST,
    NEW_API_KEY,
    PLAIN_MODEL,
    TRANSCRIPTION_MODEL,
    URL,
)

if TYPE_CHECKING:
    from unittest.mock import AsyncMock

    from homeassistant.config_entries import SubentryFlowContext, SubentryFlowResult
    from homeassistant.core import HomeAssistant
    from pytest_homeassistant.common import MockConfigEntry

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
    """A refusal or no answer shows its error, and the form takes the address again."""
    gomodel.status = status
    flow_id = await _start(hass)

    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_URL: URL, CONF_API_KEY: API_KEY}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": error}

    gomodel.status = 200
    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_URL: URL, CONF_API_KEY: API_KEY}
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY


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


async def test_add_conversation(
    hass: HomeAssistant, gomodel: FakeGoModel, config_entry: MockConfigEntry
) -> None:
    """A new agent offers the chat models and those without a mode, with recommended options."""
    assert gomodel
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

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {CONF_MODEL: CHAT_MODEL, CONF_PROMPT: "Be brief.", CONF_LLM_HASS_API: []},
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    (subentry,) = config_entry.subentries.values()
    assert subentry.title == CHAT_MODEL
    assert subentry.data == {CONF_MODEL: CHAT_MODEL, CONF_PROMPT: "Be brief."}
    assert hass.states.get("conversation.example_provider_example_chat") is not None


async def test_reconfigure_conversation(
    hass: HomeAssistant, gomodel: FakeGoModel, conversation_entry: MockConfigEntry
) -> None:
    """A changed agent shows its options, and an API that is gone no longer comes picked."""
    assert gomodel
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

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {CONF_MODEL: PLAIN_MODEL, CONF_LLM_HASS_API: [llm.LLM_API_ASSIST]},
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    changed = conversation_entry.subentries[subentry.subentry_id]
    assert changed.title == PLAIN_MODEL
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
    """Models GoModel does not list end the flow with the reason."""
    assert await setup_integration(hass, config_entry)
    gomodel.failures["/models"] = status

    result = await _start_conversation(hass, config_entry)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == reason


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


async def test_reauth_same_key_reloads(
    hass: HomeAssistant, gomodel: FakeGoModel, config_entry: MockConfigEntry
) -> None:
    """The same key again reloads the entry, which no update listener does then."""
    assert gomodel
    assert await setup_integration(hass, config_entry)
    result = await config_entry.start_reauth_flow(hass)

    with patch.object(hass.config_entries, "async_schedule_reload") as reload:
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_API_KEY: API_KEY}
        )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    reload.assert_called_once_with(config_entry.entry_id)


async def test_add_stt(
    hass: HomeAssistant, gomodel: FakeGoModel, config_entry: MockConfigEntry
) -> None:
    """Speech to text offers the transcription models; empty prompt and keywords are dropped."""
    assert gomodel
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
    assert subentry.title == TRANSCRIPTION_MODEL
    assert subentry.data == {CONF_MODEL: TRANSCRIPTION_MODEL, "custom_prompt_keywords": True}
    assert hass.states.get("stt.example_provider_example_transcribe") is not None


@pytest.mark.parametrize(
    "stt_data",
    [{CONF_MODEL: TRANSCRIPTION_MODEL, "custom_prompt_keywords": True, "prompt": "Names: Anna"}],
)
async def test_reconfigure_stt(
    hass: HomeAssistant, gomodel: FakeGoModel, stt_entry: MockConfigEntry
) -> None:
    """A changed speech-to-text entity shows its options; hidden prompt and keywords are gone."""
    assert gomodel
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
