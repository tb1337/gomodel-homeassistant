"""Constants of the GoModel integration."""

from datetime import timedelta
from typing import Final

from homeassistant.const import CONF_LLM_HASS_API, CONF_PROMPT
from homeassistant.helpers import llm

DOMAIN: Final = "gomodel"

# How often the coordinator asks whether GoModel answers: hourly while it does, every minute
# while it does not.
UPDATE_INTERVAL_CONNECTED: Final = timedelta(hours=1)
UPDATE_INTERVAL_DISCONNECTED: Final = timedelta(minutes=1)

# The seconds a request for the models may take.
TIMEOUT: Final = 10.0

# The modes of GoModel's model metadata a subentry offers; a model without modes is offered to
# every subentry.
CHAT_MODES: Final = frozenset({"chat", "responses"})
TRANSCRIPTION_MODES: Final = frozenset({"audio_transcription"})
SPEECH_MODES: Final = frozenset({"audio_speech"})
IMAGE_MODES: Final = frozenset({"image_generation"})

# What names a decision model, as GoModel knows no mode for them: TypeSafe's Jev and Kev,
# OpenAI's gpt-6-luna, Microsoft-Decision-1.
DECISION_MODEL_HINTS: Final = ("jev", "kev", "luna", "decision")

# How many rounds of tool calls one answer may take.
MAX_TOOL_ITERATIONS: Final = 10

# The options of a speech-to-text subentry: its own prompt and keywords, both templates.
CONF_CUSTOM_PROMPT_KEYWORDS: Final = "custom_prompt_keywords"
CONF_STT_PROMPT: Final = "prompt"
CONF_STT_KEYWORDS: Final = "keywords"

# The voice of a text-to-speech subentry.
CONF_VOICE: Final = "voice"

# The languages of OpenAI's speech models; GoModel names no languages of a model.
SPEECH_LANGUAGES: Final = [
    "af-ZA",
    "ar-SA",
    "hy-AM",
    "az-AZ",
    "be-BY",
    "bs-BA",
    "bg-BG",
    "ca-ES",
    "zh-CN",
    "hr-HR",
    "cs-CZ",
    "da-DK",
    "nl-NL",
    "en-US",
    "et-EE",
    "fi-FI",
    "fr-FR",
    "gl-ES",
    "de-DE",
    "el-GR",
    "he-IL",
    "hi-IN",
    "hu-HU",
    "is-IS",
    "id-ID",
    "it-IT",
    "ja-JP",
    "kn-IN",
    "kk-KZ",
    "ko-KR",
    "lv-LV",
    "lt-LT",
    "mk-MK",
    "ms-MY",
    "mr-IN",
    "mi-NZ",
    "ne-NP",
    "no-NO",
    "fa-IR",
    "pl-PL",
    "pt-PT",
    "ro-RO",
    "ru-RU",
    "sr-RS",
    "sk-SK",
    "sl-SI",
    "es-ES",
    "sw-KE",
    "sv-SE",
    "fil-PH",
    "ta-IN",
    "th-TH",
    "tr-TR",
    "uk-UA",
    "ur-PK",
    "vi-VN",
    "cy-GB",
]

RECOMMENDED_CONVERSATION_OPTIONS: Final = {
    CONF_LLM_HASS_API: [llm.LLM_API_ASSIST],
    CONF_PROMPT: llm.DEFAULT_INSTRUCTIONS_PROMPT,
}
