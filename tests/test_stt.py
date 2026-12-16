"""Speech to text: the recording goes to GoModel's transcriptions as WAV."""

import io
import wave
from typing import TYPE_CHECKING

import pytest
from homeassistant.components import stt
from homeassistant.const import STATE_UNAVAILABLE

from . import setup_integration
from .const import TRANSCRIPTION_MODEL

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from homeassistant.core import HomeAssistant
    from pytest_homeassistant.common import MockConfigEntry

    from .conftest import FakeGoModel

ENTITY = "stt.example_provider_example_transcribe"
METADATA = stt.SpeechMetadata(
    language="de-DE",
    format=stt.AudioFormats.WAV,
    codec=stt.AudioCodecs.PCM,
    bit_rate=stt.AudioBitRates.BITRATE_16,
    sample_rate=stt.AudioSampleRates.SAMPLERATE_16000,
    channel=stt.AudioChannels.CHANNEL_MONO,
)
AUDIO = b"\x00\x01" * 800


async def _stream() -> AsyncIterator[bytes]:
    yield AUDIO[:800]
    yield AUDIO[800:]


async def _transcribe(hass: HomeAssistant) -> stt.SpeechResult:
    entity = stt.async_get_speech_to_text_entity(hass, ENTITY)
    assert entity is not None
    return await entity.async_process_audio_stream(METADATA, _stream())


async def test_entity(
    hass: HomeAssistant, gomodel: FakeGoModel, stt_entry: MockConfigEntry
) -> None:
    """The entity takes 16 kHz mono PCM as WAV, in the languages of OpenAI's speech models."""
    assert gomodel
    assert await setup_integration(hass, stt_entry)

    entity = stt.async_get_speech_to_text_entity(hass, ENTITY)

    assert entity is not None
    assert "de-DE" in entity.supported_languages
    assert entity.supported_formats == [stt.AudioFormats.WAV]
    assert entity.supported_codecs == [stt.AudioCodecs.PCM]
    assert entity.supported_bit_rates == [stt.AudioBitRates.BITRATE_16]
    assert entity.supported_sample_rates == [stt.AudioSampleRates.SAMPLERATE_16000]
    assert entity.supported_channels == [stt.AudioChannels.CHANNEL_MONO]


async def test_transcribe(
    hass: HomeAssistant, gomodel: FakeGoModel, stt_entry: MockConfigEntry
) -> None:
    """The recording goes as WAV with the model and the language; the text comes back."""
    assert await setup_integration(hass, stt_entry)

    result = await _transcribe(hass)

    assert result == stt.SpeechResult("Turn on the light.", stt.SpeechResultState.SUCCESS)
    (form,) = gomodel.forms("/audio/transcriptions")
    assert form["model"] == [TRANSCRIPTION_MODEL.encode()]
    assert form["language"] == [b"de"]
    assert "prompt" not in form
    assert not any(name.startswith("keywords") for name in form)
    with wave.open(io.BytesIO(form["file"][0])) as wav:
        assert (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) == (1, 2, 16000)
        assert wav.readframes(wav.getnframes()) == AUDIO


@pytest.mark.parametrize(
    "stt_data",
    [
        {
            "model": TRANSCRIPTION_MODEL,
            "custom_prompt_keywords": True,
            "prompt": "Names: {{ 'Anna' }}",
            "keywords": "{{ 'Anna' }}, Bob , ,",
        }
    ],
)
async def test_prompt_and_keywords(
    hass: HomeAssistant, gomodel: FakeGoModel, stt_entry: MockConfigEntry
) -> None:
    """The subentry's prompt and keywords go rendered with the recording."""
    assert await setup_integration(hass, stt_entry)

    await _transcribe(hass)

    (form,) = gomodel.forms("/audio/transcriptions")
    assert form["prompt"] == [b"Names: Anna"]
    keywords = [
        value for name, values in form.items() if name.startswith("keywords") for value in values
    ]
    assert keywords == [b"Anna", b"Bob"]


@pytest.mark.parametrize(
    "stt_data",
    [
        {"model": TRANSCRIPTION_MODEL, "custom_prompt_keywords": True},
        {
            "model": TRANSCRIPTION_MODEL,
            "custom_prompt_keywords": False,
            "prompt": "Ignored",
            "keywords": "Ignored",
        },
    ],
)
async def test_no_prompt_or_keywords(
    hass: HomeAssistant, gomodel: FakeGoModel, stt_entry: MockConfigEntry
) -> None:
    """Without own prompt and keywords, or with the toggle off, none are sent."""
    assert await setup_integration(hass, stt_entry)

    await _transcribe(hass)

    (form,) = gomodel.forms("/audio/transcriptions")
    assert "prompt" not in form
    assert not any(name.startswith("keywords") for name in form)


@pytest.mark.parametrize(
    "stt_data",
    [{"model": TRANSCRIPTION_MODEL, "custom_prompt_keywords": True, "prompt": "{{ nope( }}"}],
)
async def test_template_error(
    hass: HomeAssistant,
    gomodel: FakeGoModel,
    stt_entry: MockConfigEntry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A prompt that does not render fails before GoModel is asked."""
    assert await setup_integration(hass, stt_entry)

    result = await _transcribe(hass)

    assert result.result is stt.SpeechResultState.ERROR
    assert gomodel.forms("/audio/transcriptions") == []
    assert "Rendering the prompt or the keywords failed" in caplog.text


@pytest.mark.parametrize("status", [400, None])
async def test_failure(
    hass: HomeAssistant,
    gomodel: FakeGoModel,
    stt_entry: MockConfigEntry,
    caplog: pytest.LogCaptureFixture,
    status: int | None,
) -> None:
    """A refused request or no answer fails the recording; no answer makes it unavailable."""
    assert await setup_integration(hass, stt_entry)
    gomodel.failures["/audio/transcriptions"] = status

    result = await _transcribe(hass)
    await hass.async_block_till_done()

    assert result.result is stt.SpeechResultState.ERROR
    assert "Transcribing failed" in caplog.text
    state = hass.states.get(ENTITY)
    assert state is not None
    assert (state.state == STATE_UNAVAILABLE) is (status is None)


async def test_empty_text(
    hass: HomeAssistant, gomodel: FakeGoModel, stt_entry: MockConfigEntry
) -> None:
    """An empty transcript is no result."""
    assert await setup_integration(hass, stt_entry)
    gomodel.transcript = ""

    result = await _transcribe(hass)

    assert result.result is stt.SpeechResultState.ERROR
