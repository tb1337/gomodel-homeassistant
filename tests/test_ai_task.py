"""AI tasks that generate data: text, a structure, and attachments."""

import json
from typing import TYPE_CHECKING, Any, NamedTuple

import probatio
import pytest
from homeassistant.components import ai_task, media_source
from homeassistant.exceptions import HomeAssistantError

from custom_components.gomodel.const import MAX_TOOL_ITERATIONS

from . import resolving, setup_integration
from .conftest import TEST_API, EchoAPI, chat_reply, tool_call
from .const import CHAT_MODEL

if TYPE_CHECKING:
    from pathlib import Path

    from homeassistant.core import HomeAssistant
    from pytest_homeassistant.common import MockConfigEntry

    from .conftest import FakeGoModel

ENTITY = "ai_task.example_provider_example_chat"


class Refused(NamedTuple):
    """An attachment the entity refuses, and the key of its error."""

    name: str
    mime_type: str
    content: bytes | None
    key: str


async def _generate(hass: HomeAssistant, **task: Any) -> ai_task.GenDataTaskResult:
    task = {"instructions": "Describe it.", **task}
    return await ai_task.async_generate_data(
        hass, task_name="Weather report", entity_id=ENTITY, **task
    )


@pytest.mark.usefixtures("gomodel")
async def test_entity(hass: HomeAssistant, ai_task_entry: MockConfigEntry) -> None:
    """The entity generates data and takes attachments."""
    assert await setup_integration(hass, ai_task_entry)

    state = hass.states.get(ENTITY)

    assert state is not None
    assert state.attributes["supported_features"] == (
        ai_task.AITaskEntityFeature.GENERATE_DATA | ai_task.AITaskEntityFeature.SUPPORT_ATTACHMENTS
    )


async def test_text(
    hass: HomeAssistant, gomodel: FakeGoModel, ai_task_entry: MockConfigEntry
) -> None:
    """A task without a structure gets the model's text."""
    assert await setup_integration(hass, ai_task_entry)
    gomodel.chat_replies.append(chat_reply("Sunny."))

    result = await _generate(hass)

    assert result.data == "Sunny."
    (body,) = gomodel.bodies("/chat/completions")
    assert body["model"] == CHAT_MODEL
    assert "response_format" not in body
    assert body["messages"][-1] == {"role": "user", "content": "Describe it."}


async def test_structure(
    hass: HomeAssistant, gomodel: FakeGoModel, ai_task_entry: MockConfigEntry
) -> None:
    """A task with a structure asks for strict JSON of it and gets the parsed answer."""
    assert await setup_integration(hass, ai_task_entry)
    gomodel.chat_replies.append(chat_reply(json.dumps({"summary": "Sunny", "rain": None})))

    result = await _generate(
        hass,
        structure=probatio.Schema(
            {probatio.Required("summary"): str, probatio.Optional("rain"): bool}
        ),
    )

    assert result.data == {"summary": "Sunny", "rain": None}
    (body,) = gomodel.bodies("/chat/completions")
    assert body["response_format"]["type"] == "json_schema"
    assert body["response_format"]["json_schema"]["name"] == "weather_report"
    assert body["response_format"]["json_schema"]["strict"] is True
    assert body["response_format"]["json_schema"]["schema"]["required"] == ["summary", "rain"]


async def test_structure_no_json(
    hass: HomeAssistant, gomodel: FakeGoModel, ai_task_entry: MockConfigEntry
) -> None:
    """An answer to a structure that is no JSON fails."""
    assert await setup_integration(hass, ai_task_entry)
    gomodel.chat_replies.append(chat_reply("Sunny, I think."))

    with pytest.raises(HomeAssistantError) as raised:
        await _generate(hass, structure=probatio.Schema({probatio.Required("summary"): str}))

    assert raised.value.translation_key == "answer_no_json"


async def test_attachments(
    hass: HomeAssistant, gomodel: FakeGoModel, ai_task_entry: MockConfigEntry, tmp_path: Path
) -> None:
    """Images go as image URLs and PDFs as files, behind the instructions."""
    assert await setup_integration(hass, ai_task_entry)
    gomodel.chat_replies.append(chat_reply("A parcel at the door."))
    snapshot = tmp_path / "snapshot.jpg"
    snapshot.write_bytes(b"jpeg")
    letter = tmp_path / "letter.pdf"
    letter.write_bytes(b"pdf")

    with resolving(
        media_source.PlayMedia(url="/snapshot.jpg", mime_type="image/jpeg", path=snapshot),
        media_source.PlayMedia(url="/letter.pdf", mime_type="application/pdf", path=letter),
    ):
        result = await _generate(
            hass,
            attachments=[
                {"media_content_id": "media-source://media_source/local/snapshot.jpg"},
                {"media_content_id": "media-source://media_source/local/letter.pdf"},
            ],
        )

    assert result.data == "A parcel at the door."
    (body,) = gomodel.bodies("/chat/completions")
    assert body["messages"][-1] == {
        "role": "user",
        "content": [
            {"type": "text", "text": "Describe it."},
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,anBlZw=="}},
            {
                "type": "file",
                "file": {"filename": "letter.pdf", "file_data": "data:application/pdf;base64,cGRm"},
            },
        ],
    }


async def test_attachment_without_instructions(
    hass: HomeAssistant, gomodel: FakeGoModel, ai_task_entry: MockConfigEntry, tmp_path: Path
) -> None:
    """An attachment without instructions goes alone, behind the system prompt."""
    assert await setup_integration(hass, ai_task_entry)
    gomodel.chat_replies.append(chat_reply("A parcel at the door."))
    snapshot = tmp_path / "snapshot.jpg"
    snapshot.write_bytes(b"jpeg")
    media = media_source.PlayMedia(url="/snapshot.jpg", mime_type="image/jpeg", path=snapshot)

    with resolving(media):
        await _generate(
            hass,
            instructions="",
            attachments=[{"media_content_id": "media-source://x/snapshot.jpg"}],
        )

    (body,) = gomodel.bodies("/chat/completions")
    assert [message["role"] for message in body["messages"]] == ["system", "user"]
    assert body["messages"][-1]["content"] == [
        {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,anBlZw=="}}
    ]


async def test_nothing_to_send(
    hass: HomeAssistant, gomodel: FakeGoModel, ai_task_entry: MockConfigEntry
) -> None:
    """A task without instructions and attachments sends the system prompt alone."""
    assert await setup_integration(hass, ai_task_entry)
    gomodel.chat_replies.append(chat_reply("Nothing to describe."))

    await _generate(hass, instructions="")

    (body,) = gomodel.bodies("/chat/completions")
    assert [message["role"] for message in body["messages"]] == ["system"]


async def test_tool_rounds_end_without_answer(
    hass: HomeAssistant, gomodel: FakeGoModel, ai_task_entry: MockConfigEntry
) -> None:
    """A task whose model keeps calling tools until the last round has no answer."""
    assert await setup_integration(hass, ai_task_entry)
    gomodel.chat_replies.extend(
        chat_reply(tool_calls=[tool_call('{"text": "again"}', f"call-{round_}")])
        for round_ in range(MAX_TOOL_ITERATIONS)
    )

    with pytest.raises(HomeAssistantError) as raised:
        await _generate(hass, llm_api=EchoAPI(hass=hass, id=TEST_API, name="Echo"))

    assert raised.value.translation_key == "no_answer"
    assert len(gomodel.bodies("/chat/completions")) == MAX_TOOL_ITERATIONS


@pytest.mark.parametrize("named", ["image/jpg", "IMAGE/JPEG; charset=binary", ""])
async def test_attachment_type(
    hass: HomeAssistant,
    gomodel: FakeGoModel,
    ai_task_entry: MockConfigEntry,
    tmp_path: Path,
    named: str,
) -> None:
    """A type goes in lower case without parameters, JPEG as JPEG; none is read off the name."""
    assert await setup_integration(hass, ai_task_entry)
    gomodel.chat_replies.append(chat_reply("A parcel at the door."))
    snapshot = tmp_path / "snapshot.jpg"
    snapshot.write_bytes(b"jpeg")
    media = media_source.PlayMedia(url="/snapshot.jpg", mime_type=named, path=snapshot)

    with resolving(media):
        await _generate(hass, attachments=[{"media_content_id": "media-source://x/snapshot.jpg"}])

    (body,) = gomodel.bodies("/chat/completions")
    assert body["messages"][-1]["content"][-1] == {
        "type": "image_url",
        "image_url": {"url": "data:image/jpeg;base64,anBlZw=="},
    }


@pytest.mark.parametrize(
    "refused",
    [
        Refused("notes.txt", "text/plain", b"text", "unsupported_file_type"),
        Refused("gone.txt", "text/plain", None, "unsupported_file_type"),
        Refused("gone.jpg", "image/jpeg", None, "file_not_found"),
    ],
)
async def test_attachment_refused(
    hass: HomeAssistant,
    gomodel: FakeGoModel,
    ai_task_entry: MockConfigEntry,
    tmp_path: Path,
    refused: Refused,
) -> None:
    """A file that is no image or PDF, there or not, or an image that is gone fails unsent."""
    assert await setup_integration(hass, ai_task_entry)
    path = tmp_path / refused.name
    if refused.content is not None:
        path.write_bytes(refused.content)
    media = media_source.PlayMedia(url=f"/{refused.name}", mime_type=refused.mime_type, path=path)

    with (
        resolving(media),
        pytest.raises(HomeAssistantError) as raised,
    ):
        await _generate(
            hass, attachments=[{"media_content_id": f"media-source://x/{refused.name}"}]
        )

    assert raised.value.translation_key == refused.key
    assert gomodel.bodies("/chat/completions") == []
