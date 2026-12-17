"""Made-up values of the tests: a GoModel gateway, its key and its models."""

from typing import Any, Final

from homeassistant.const import CONF_API_KEY, CONF_URL

URL: Final = "http://gomodel.example.com:8080/v1"
HOST: Final = "gomodel.example.com:8080"
API_KEY: Final = "sk-example-key"
NEW_API_KEY: Final = "sk-example-new-key"

CHAT_MODEL: Final = "example-provider/example-chat"
EMBEDDING_MODEL: Final = "example-provider/example-embedding"
PLAIN_MODEL: Final = "example-local-model"
TRANSCRIPTION_MODEL: Final = "example-provider/example-transcribe"
SPEECH_MODEL: Final = "example-provider/example-speech"
IMAGE_MODEL: Final = "example-provider/example-image"
DECISION_MODEL: Final = "example-provider/example-decision"
# A decision model known by its name only.
ROUTER_MODEL: Final = "example-provider/example-router"

VOICES: Final = [{"id": "voice-a", "name": "Voice A"}, {"id": "voice-b"}]

# The models with GoModel's metadata; a model without metadata is offered to every subentry.
MODELS: Final[list[dict[str, Any]]] = [
    {"id": CHAT_MODEL, "metadata": {"display_name": "Example Chat", "modes": ["chat"]}},
    {"id": EMBEDDING_MODEL, "metadata": {"modes": ["embedding"]}},
    {"id": TRANSCRIPTION_MODEL, "metadata": {"modes": ["audio_transcription"]}},
    {"id": SPEECH_MODEL, "metadata": {"modes": ["audio_speech"]}},
    {"id": IMAGE_MODEL, "metadata": {"modes": ["image_generation"]}},
    {"id": DECISION_MODEL, "metadata": {"modes": ["decision"]}},
    {"id": ROUTER_MODEL, "metadata": {"display_name": "Example Kev Router", "modes": ["decision"]}},
    {"id": PLAIN_MODEL},
]

ENTRY_DATA: Final = {CONF_URL: URL, CONF_API_KEY: API_KEY}
