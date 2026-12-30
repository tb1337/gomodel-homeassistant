"""Setting an entry up and unloading it, and the coordinator that keeps asking GoModel."""

from typing import TYPE_CHECKING

import pytest
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from openai import AsyncOpenAI

from custom_components.gomodel.const import (
    DOMAIN,
    UPDATE_INTERVAL_CONNECTED,
    UPDATE_INTERVAL_DISCONNECTED,
)

from . import setup_integration
from .const import API_KEY, URL

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from pytest_homeassistant.common import MockConfigEntry

    from .conftest import FakeGoModel


def _reauth_started(hass: HomeAssistant) -> bool:
    return any(
        flow["handler"] == DOMAIN and flow["context"]["source"] == SOURCE_REAUTH
        for flow in hass.config_entries.flow.async_progress()
    )


async def test_setup_and_unload(
    hass: HomeAssistant, gomodel: FakeGoModel, config_entry: MockConfigEntry
) -> None:
    """The entry loads once GoModel answers, keeps its client, and unloads."""
    assert await setup_integration(hass, config_entry)

    assert config_entry.state is ConfigEntryState.LOADED
    coordinator = config_entry.runtime_data
    assert isinstance(coordinator.client, AsyncOpenAI)
    assert str(coordinator.client.base_url) == f"{URL}/"
    assert coordinator.update_interval == UPDATE_INTERVAL_CONNECTED
    assert gomodel.requests[0].headers["Authorization"] == f"Bearer {API_KEY}"

    assert await hass.config_entries.async_unload(config_entry.entry_id)
    unloaded = hass.config_entries.async_get_entry(config_entry.entry_id)
    assert unloaded is not None
    assert unloaded.state is ConfigEntryState.NOT_LOADED


@pytest.mark.parametrize("status", [401, 403])
async def test_setup_refused_key(
    hass: HomeAssistant, gomodel: FakeGoModel, config_entry: MockConfigEntry, status: int
) -> None:
    """A refused key stops the setup and starts the reauthentication."""
    gomodel.status = status

    assert not await setup_integration(hass, config_entry)

    assert config_entry.state is ConfigEntryState.SETUP_ERROR
    assert config_entry.reason == "GoModel does not accept the API key"
    assert _reauth_started(hass)


@pytest.mark.parametrize("status", [500, None])
async def test_setup_not_ready(
    hass: HomeAssistant, gomodel: FakeGoModel, config_entry: MockConfigEntry, status: int | None
) -> None:
    """A GoModel that fails or does not answer is asked once, and tried again later."""
    gomodel.status = status

    assert not await setup_integration(hass, config_entry)

    assert config_entry.state is ConfigEntryState.SETUP_RETRY
    assert config_entry.reason == "Failed to connect to GoModel"
    assert not _reauth_started(hass)
    assert len(gomodel.requests) == 1


async def test_coordinator_asks_more_often_while_gomodel_is_down(
    hass: HomeAssistant, gomodel: FakeGoModel, config_entry: MockConfigEntry
) -> None:
    """Hourly while GoModel answers, every minute while it does not, hourly again once back."""
    assert await setup_integration(hass, config_entry)
    coordinator = config_entry.runtime_data

    gomodel.status = None
    await coordinator.async_refresh()

    assert not coordinator.last_update_success
    assert coordinator.update_interval == UPDATE_INTERVAL_DISCONNECTED

    gomodel.status = 200
    await coordinator.async_refresh()

    assert coordinator.last_update_success
    assert coordinator.update_interval == UPDATE_INTERVAL_CONNECTED


async def test_coordinator_starts_reauth(
    hass: HomeAssistant, gomodel: FakeGoModel, config_entry: MockConfigEntry
) -> None:
    """A key GoModel refuses later starts the reauthentication."""
    assert await setup_integration(hass, config_entry)

    gomodel.status = 401
    await config_entry.runtime_data.async_refresh()
    await hass.async_block_till_done()

    assert not config_entry.runtime_data.last_update_success
    assert _reauth_started(hass)
