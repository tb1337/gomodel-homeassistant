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

# How many rounds of tool calls one answer may take.
MAX_TOOL_ITERATIONS: Final = 10

RECOMMENDED_CONVERSATION_OPTIONS: Final = {
    CONF_LLM_HASS_API: [llm.LLM_API_ASSIST],
    CONF_PROMPT: llm.DEFAULT_INSTRUCTIONS_PROMPT,
}
