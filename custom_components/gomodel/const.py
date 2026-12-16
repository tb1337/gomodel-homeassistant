"""Constants of the GoModel integration."""

from datetime import timedelta
from typing import Final

DOMAIN: Final = "gomodel"

# How often the coordinator asks whether GoModel answers: hourly while it does, every minute
# while it does not.
UPDATE_INTERVAL_CONNECTED: Final = timedelta(hours=1)
UPDATE_INTERVAL_DISCONNECTED: Final = timedelta(minutes=1)

# The seconds a request for the models may take.
TIMEOUT: Final = 10.0
