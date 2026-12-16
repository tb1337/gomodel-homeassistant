"""The speech-to-text entities of the GoModel integration, one per subentry."""

import io
import logging
import wave
from typing import TYPE_CHECKING, override

from homeassistant.components import stt
from homeassistant.exceptions import HomeAssistantError, TemplateError
from homeassistant.helpers.template import Template
from openai import Omit, omit

from .client import transcriptions
from .const import (
    CONF_CUSTOM_PROMPT_KEYWORDS,
    CONF_STT_KEYWORDS,
    CONF_STT_PROMPT,
    SPEECH_LANGUAGES,
)
from .entity import GoModelEntity

if TYPE_CHECKING:
    from collections.abc import AsyncIterable

    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

    from .coordinator import GoModelConfigEntry

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 0


async def async_setup_entry(
    _hass: HomeAssistant,
    entry: GoModelConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add a speech-to-text entity for each speech-to-text subentry."""
    for subentry in entry.get_subentries_of_type("stt"):
        async_add_entities(
            [GoModelSTTEntity(entry, subentry)], config_subentry_id=subentry.subentry_id
        )


class GoModelSTTEntity(GoModelEntity, stt.SpeechToTextEntity):
    """Speech to text with a transcription model of GoModel.

    GoModel names no audio formats of a model: the entity takes what Assist sends, 16 kHz mono
    PCM, as WAV.
    """

    _attr_name = None

    @property
    @override
    def supported_languages(self) -> list[str]:
        """Return the languages of OpenAI's speech models."""
        return SPEECH_LANGUAGES

    @property
    @override
    def supported_formats(self) -> list[stt.AudioFormats]:
        """Return WAV."""
        return [stt.AudioFormats.WAV]

    @property
    @override
    def supported_codecs(self) -> list[stt.AudioCodecs]:
        """Return PCM."""
        return [stt.AudioCodecs.PCM]

    @property
    @override
    def supported_bit_rates(self) -> list[stt.AudioBitRates]:
        """Return 16 bits."""
        return [stt.AudioBitRates.BITRATE_16]

    @property
    @override
    def supported_sample_rates(self) -> list[stt.AudioSampleRates]:
        """Return 16 kHz."""
        return [stt.AudioSampleRates.SAMPLERATE_16000]

    @property
    @override
    def supported_channels(self) -> list[stt.AudioChannels]:
        """Return mono."""
        return [stt.AudioChannels.CHANNEL_MONO]

    @override
    async def async_process_audio_stream(
        self, metadata: stt.SpeechMetadata, stream: AsyncIterable[bytes]
    ) -> stt.SpeechResult:
        """Send the audio as WAV to GoModel's transcriptions and return the text."""
        audio = bytearray()
        async for chunk in stream:
            audio.extend(chunk)
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as wav:
            wav.setnchannels(metadata.channel.value)
            wav.setsampwidth(metadata.bit_rate.value // 8)
            wav.setframerate(metadata.sample_rate.value)
            wav.writeframes(audio)
        try:
            prompt, keywords = self._prompt_and_keywords()
        except TemplateError as err:
            return _failed("Rendering the prompt or the keywords failed", err)
        try:
            result = await self._request(
                transcriptions(self.coordinator.client).create(
                    model=self.model,
                    file=("audio.wav", buffer.getvalue()),
                    language=metadata.language.split("-")[0],
                    prompt=prompt,
                    keywords=keywords,
                )
            )
        except HomeAssistantError as err:
            return _failed("Transcribing failed", err)
        if not result.text:
            return stt.SpeechResult(None, stt.SpeechResultState.ERROR)
        return stt.SpeechResult(result.text, stt.SpeechResultState.SUCCESS)

    def _prompt_and_keywords(self) -> tuple[str | Omit, list[str] | Omit]:
        """Render the subentry's prompt and keywords, if it has its own."""
        options = self.subentry.data
        if not options.get(CONF_CUSTOM_PROMPT_KEYWORDS):
            return omit, omit
        prompt: str | Omit = omit
        keywords: list[str] | Omit = omit
        if template := options.get(CONF_STT_PROMPT):
            prompt = Template(template, self.hass).async_render(parse_result=False) or omit
        if template := options.get(CONF_STT_KEYWORDS):
            rendered = Template(template, self.hass).async_render(parse_result=False)
            keywords = [word.strip() for word in rendered.split(",") if word.strip()] or omit
        return prompt, keywords


def _failed(message: str, err: Exception) -> stt.SpeechResult:
    """Log why a recording failed and return the failure, which Assist reports."""
    _LOGGER.error("%s: %s", message, err)
    return stt.SpeechResult(None, stt.SpeechResultState.ERROR)
