"""The text-to-speech entities of the GoModel integration, one per subentry."""

import logging
from typing import TYPE_CHECKING, Any, override

from homeassistant.components.tts import ATTR_VOICE, TextToSpeechEntity, TtsAudioType, Voice
from homeassistant.const import CONF_MODEL
from openai import OpenAIError

from .client import list_voices, speech
from .const import CONF_VOICE, SPEECH_LANGUAGES
from .entity import GoModelEntity

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigSubentry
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
    """Add a text-to-speech entity for each text-to-speech subentry."""
    for subentry in entry.get_subentries_of_type("tts"):
        async_add_entities(
            [GoModelTTSEntity(entry, subentry)], config_subentry_id=subentry.subentry_id
        )


class GoModelTTSEntity(GoModelEntity, TextToSpeechEntity):
    """Text to speech with a speech model of GoModel, in the subentry's voice or another one."""

    # The manager of text to speech needs a name of the entity's own.
    _attr_has_entity_name = False
    _attr_supported_languages = SPEECH_LANGUAGES
    # GoModel's speech takes no language; the text says which.
    _attr_default_language = "en-US"
    _attr_supported_options = [ATTR_VOICE]

    def __init__(self, entry: GoModelConfigEntry, subentry: ConfigSubentry) -> None:
        """Name the entity after the subentry and take its voice as the default."""
        super().__init__(entry, subentry)
        self._attr_name = subentry.title
        # The cache of text to speech keys on the options, so another model makes another key.
        self._attr_default_options = {
            CONF_MODEL: self.model,
            ATTR_VOICE: subentry.data[CONF_VOICE],
        }
        self._voices: list[Voice] | None = None

    @override
    async def async_added_to_hass(self) -> None:
        """Fetch the voices of the model, which Assist offers to pick."""
        await super().async_added_to_hass()
        try:
            voices = await list_voices(self.coordinator.client, self.model)
        except OpenAIError as err:
            _LOGGER.debug("GoModel lists no voices of %s: %s", self.model, err)
            return
        self._voices = [Voice(voice_id=voice.id, name=voice.name) for voice in voices] or None

    @override
    def async_get_supported_voices(self, language: str) -> list[Voice] | None:
        """Return the voices of the model, whatever the language."""
        return self._voices

    @override
    async def async_get_tts_audio(
        self, message: str, language: str, options: dict[str, Any]
    ) -> TtsAudioType:
        """Speak the message with GoModel's speech, as MP3."""
        response = await self._request(
            speech(self.coordinator.client).create(
                model=options[CONF_MODEL],
                voice=options[ATTR_VOICE],
                input=message,
                response_format="mp3",
            )
        )
        return "mp3", response.content
