"""Text to speech: GoModel's speech as MP3, in the subentry's voice or one Assist picks."""

from typing import TYPE_CHECKING

import pytest
from homeassistant.components import tts
from homeassistant.components.tts.const import DATA_COMPONENT
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.exceptions import HomeAssistantError

from . import setup_integration
from .conftest import SPEECH
from .const import SPEECH_MODEL

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from pytest_homeassistant.common import MockConfigEntry

    from .conftest import FakeGoModel

ENTITY = "tts.example_provider_example_speech"


def _entity(hass: HomeAssistant) -> tts.TextToSpeechEntity:
    entity = hass.data[DATA_COMPONENT].get_entity(ENTITY)
    assert isinstance(entity, tts.TextToSpeechEntity)
    return entity


async def test_entity(
    hass: HomeAssistant, gomodel: FakeGoModel, tts_entry: MockConfigEntry
) -> None:
    """The entity is named after its model, offers the model's voices and defaults to its own."""
    assert gomodel
    assert await setup_integration(hass, tts_entry)

    entity = _entity(hass)

    assert entity.name == SPEECH_MODEL
    assert "de-DE" in entity.supported_languages
    assert entity.default_options == {"model": SPEECH_MODEL, "voice": "voice-a"}
    assert entity.async_get_supported_voices("de-DE") == [
        tts.Voice(voice_id="voice-a", name="Voice A"),
        tts.Voice(voice_id="voice-b", name="voice-b"),
    ]


@pytest.mark.parametrize("voices", [None, [], [{"name": "No id"}, {"id": ""}]])
async def test_no_voices(
    hass: HomeAssistant,
    gomodel: FakeGoModel,
    tts_entry: MockConfigEntry,
    voices: list[dict[str, str]] | None,
) -> None:
    """A model whose provider lists no voices, or none with an id, offers none to pick."""
    gomodel.voices = voices
    assert await setup_integration(hass, tts_entry)

    assert _entity(hass).async_get_supported_voices("de-DE") is None


@pytest.mark.parametrize("voice", ["voice-a", "voice-b"])
async def test_speak(
    hass: HomeAssistant, gomodel: FakeGoModel, tts_entry: MockConfigEntry, voice: str
) -> None:
    """The message goes to GoModel's speech with the model and the voice; MP3 comes back."""
    assert await setup_integration(hass, tts_entry)
    entity = _entity(hass)

    audio = await entity.async_get_tts_audio(
        "Hello", "de-DE", {**(entity.default_options or {}), "voice": voice}
    )

    assert audio == ("mp3", SPEECH)
    assert gomodel.bodies("/audio/speech") == [
        {"model": SPEECH_MODEL, "voice": voice, "input": "Hello", "response_format": "mp3"}
    ]


@pytest.mark.parametrize("status", [400, None])
async def test_failure(
    hass: HomeAssistant, gomodel: FakeGoModel, tts_entry: MockConfigEntry, status: int | None
) -> None:
    """A refused request or no answer fails; no answer makes the entity unavailable."""
    assert await setup_integration(hass, tts_entry)
    gomodel.failures["/audio/speech"] = status
    entity = _entity(hass)

    with pytest.raises(HomeAssistantError):
        await entity.async_get_tts_audio("Hello", "de-DE", dict(entity.default_options or {}))
    await hass.async_block_till_done()

    state = hass.states.get(ENTITY)
    assert state is not None
    assert (state.state == STATE_UNAVAILABLE) is (status is None)
