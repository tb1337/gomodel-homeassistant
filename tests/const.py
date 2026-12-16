"""Made-up values of the tests: a GoModel gateway, its key and its models."""

from typing import Final

from homeassistant.const import CONF_API_KEY, CONF_URL

URL: Final = "http://gomodel.example.com:8080/v1"
HOST: Final = "gomodel.example.com:8080"
API_KEY: Final = "sk-example-key"
NEW_API_KEY: Final = "sk-example-new-key"

MODELS: Final = ("example-provider/example-chat", "example-provider/example-embedding")

ENTRY_DATA: Final = {CONF_URL: URL, CONF_API_KEY: API_KEY}
