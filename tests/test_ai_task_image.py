"""AI tasks that generate images through GoModel's image generation."""

from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import pytest
from homeassistant.components import ai_task, media_source
from homeassistant.exceptions import HomeAssistantError

from custom_components.gomodel.ai_task import _mime_type, _size

from . import setup_integration
from .conftest import IMAGE
from .const import IMAGE_MODEL

if TYPE_CHECKING:
    from pathlib import Path

    from homeassistant.core import HomeAssistant
    from pytest_homeassistant.common import MockConfigEntry

    from .conftest import FakeGoModel

ENTITY = "ai_task.example_provider_example_image"


async def _generate(hass: HomeAssistant) -> dict[str, Any]:
    result = await ai_task.async_generate_image(
        hass, task_name="Cube", entity_id=ENTITY, instructions="A red cube."
    )
    assert result is not None
    return result


async def test_entity(
    hass: HomeAssistant, gomodel: FakeGoModel, image_entry: MockConfigEntry
) -> None:
    """The entity generates images, also from attachments."""
    assert gomodel
    assert await setup_integration(hass, image_entry)

    state = hass.states.get(ENTITY)

    assert state is not None
    assert state.attributes["supported_features"] == (
        ai_task.AITaskEntityFeature.GENERATE_IMAGE | ai_task.AITaskEntityFeature.SUPPORT_ATTACHMENTS
    )


async def test_image(
    hass: HomeAssistant, gomodel: FakeGoModel, image_entry: MockConfigEntry
) -> None:
    """The instructions go as the prompt; the image comes back with its format and size."""
    assert await setup_integration(hass, image_entry)

    result = await _generate(hass)

    assert gomodel.bodies("/images/generations") == [
        {"model": IMAGE_MODEL, "prompt": "A red cube.", "n": 1}
    ]
    assert result["mime_type"] == "image/png"
    assert (result["width"], result["height"]) == (1024, 768)
    assert result["model"] == IMAGE_MODEL
    assert result["revised_prompt"] == "A red example cube."


@pytest.mark.parametrize(
    "data",
    [[], [{"url": "https://images.example.com/cube.png"}], [{"b64_json": "not base64!"}]],
)
async def test_no_image(
    hass: HomeAssistant,
    gomodel: FakeGoModel,
    image_entry: MockConfigEntry,
    data: list[dict[str, str]],
) -> None:
    """An answer without an image in base64 fails."""
    assert await setup_integration(hass, image_entry)
    gomodel.image_reply["data"] = data

    with pytest.raises(HomeAssistantError) as raised:
        await _generate(hass)

    assert raised.value.translation_key == "no_image"


async def test_refused(
    hass: HomeAssistant, gomodel: FakeGoModel, image_entry: MockConfigEntry
) -> None:
    """A prompt GoModel refuses fails with its message."""
    assert await setup_integration(hass, image_entry)
    gomodel.failures["/images/generations"] = 400

    with pytest.raises(HomeAssistantError) as raised:
        await _generate(hass)

    assert raised.value.translation_key == "request_failed"


@pytest.mark.parametrize(
    ("data", "output_format", "mime_type"),
    [
        (IMAGE, "jpeg", "image/jpeg"),
        (IMAGE, None, "image/png"),
        (b"\xff\xd8\xff\xe0", None, "image/jpeg"),
        (b"GIF89a", None, "image/gif"),
        (b"RIFF\x00\x00\x00\x00WEBPVP8 ", None, "image/webp"),
        (b"unknown", None, "image/png"),
    ],
)
def test_mime_type(data: bytes, output_format: str | None, mime_type: str) -> None:
    """The format GoModel names wins; else the first bytes tell, else PNG."""
    assert _mime_type(data, output_format) == mime_type


@pytest.mark.parametrize(
    ("size", "expected"),
    [("1024x768", (1024, 768)), ("auto", (None, None)), (None, (None, None))],
)
def test_size(size: str | None, expected: tuple[int | None, int | None]) -> None:
    """A size reads as width and height, anything else as none."""
    assert _size(size) == expected


def _media(tmp_path: Path, name: str, mime_type: str) -> media_source.PlayMedia:
    path = tmp_path / name
    path.write_bytes(name.encode())
    return media_source.PlayMedia(url=f"/{name}", mime_type=mime_type, path=path)


async def _edit(hass: HomeAssistant, *names: str) -> dict[str, Any]:
    result = await ai_task.async_generate_image(
        hass,
        task_name="Cube",
        entity_id=ENTITY,
        instructions="Make it blue.",
        attachments=[{"media_content_id": f"media-source://x/{name}"} for name in names],
    )
    assert result is not None
    return result


async def test_edit(
    hass: HomeAssistant, gomodel: FakeGoModel, image_entry: MockConfigEntry, tmp_path: Path
) -> None:
    """An attached image goes to the edits with the instructions; the result is the same."""
    assert await setup_integration(hass, image_entry)

    with patch(
        "homeassistant.components.media_source.async_resolve_media",
        return_value=_media(tmp_path, "cube.jpg", "image/jpg"),
    ):
        result = await _edit(hass, "cube.jpg")

    assert result["mime_type"] == "image/png"
    assert gomodel.bodies("/images/generations") == []
    (form,) = gomodel.forms("/images/edits")
    assert form["model"] == [IMAGE_MODEL.encode()]
    assert form["prompt"] == [b"Make it blue."]
    assert form["n"] == [b"1"]
    assert form["image"] == [b"cube.jpg"]


async def test_edit_several(
    hass: HomeAssistant, gomodel: FakeGoModel, image_entry: MockConfigEntry, tmp_path: Path
) -> None:
    """Several attached images go together."""
    assert await setup_integration(hass, image_entry)

    with patch(
        "homeassistant.components.media_source.async_resolve_media",
        side_effect=[
            _media(tmp_path, "cube.png", "image/png"),
            _media(tmp_path, "ball.webp", "image/webp"),
        ],
    ):
        await _edit(hass, "cube.png", "ball.webp")

    (form,) = gomodel.forms("/images/edits")
    images = [
        value for name, values in form.items() if name.startswith("image") for value in values
    ]
    assert images == [b"cube.png", b"ball.webp"]


async def test_edit_refused(
    hass: HomeAssistant, gomodel: FakeGoModel, image_entry: MockConfigEntry, tmp_path: Path
) -> None:
    """An attachment an image model cannot edit fails before GoModel is asked."""
    assert await setup_integration(hass, image_entry)

    with (
        patch(
            "homeassistant.components.media_source.async_resolve_media",
            return_value=_media(tmp_path, "cube.gif", "image/gif"),
        ),
        pytest.raises(HomeAssistantError) as raised,
    ):
        await _edit(hass, "cube.gif")

    assert raised.value.translation_key == "unsupported_file_type"
    assert gomodel.forms("/images/edits") == []
