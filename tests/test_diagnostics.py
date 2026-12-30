"""The diagnostics: the entry and its subentries without secrets, and GoModel's state."""

from typing import TYPE_CHECKING, Any

import pytest

from custom_components.gomodel.diagnostics import async_get_config_entry_diagnostics

from . import setup_integration
from .const import TRANSCRIPTION_MODEL

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from pytest_homeassistant.common import MockConfigEntry


@pytest.mark.parametrize(
    "stt_data",
    [
        {
            "model": TRANSCRIPTION_MODEL,
            "custom_prompt_keywords": True,
            "prompt": "Names: Anna",
            "keywords": "Anna, Bob",
        }
    ],
)
@pytest.mark.usefixtures("gomodel")
async def test_diagnostics(
    hass: HomeAssistant, stt_entry: MockConfigEntry, stt_data: dict[str, Any]
) -> None:
    """Key, address, prompts and keywords are redacted; the rest is there."""
    assert await setup_integration(hass, stt_entry)

    diagnostics = await async_get_config_entry_diagnostics(hass, stt_entry)

    assert diagnostics == {
        "data": {"url": "**REDACTED**", "api_key": "**REDACTED**"},
        "subentries": [
            {
                "type": "stt",
                "title": TRANSCRIPTION_MODEL,
                "data": {
                    **stt_data,
                    "prompt": "**REDACTED**",
                    "keywords": "**REDACTED**",
                },
            }
        ],
        "gomodel": {"answering": True, "update_interval": "1:00:00"},
    }
