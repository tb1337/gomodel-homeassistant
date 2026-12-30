"""The client of GoModel: what it does before its first request."""

import threading
from typing import TYPE_CHECKING
from unittest.mock import patch

import pytest
from openai import AsyncOpenAI

from custom_components.gomodel.client import create_client

from .const import ENTRY_DATA

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant


@pytest.mark.usefixtures("gomodel")
async def test_platform_is_read_in_the_executor(hass: HomeAssistant) -> None:
    """The client reads the platform for its headers outside the event loop."""
    threads: list[threading.Thread] = []

    def platform_headers(_client: AsyncOpenAI) -> dict[str, str]:
        threads.append(threading.current_thread())
        return {}

    with patch.object(AsyncOpenAI, "platform_headers", autospec=True, side_effect=platform_headers):
        await create_client(hass, ENTRY_DATA)

    assert threads
    assert threading.main_thread() not in threads
