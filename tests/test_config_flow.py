"""The config flow: address and key, checked against GoModel; a new key when it refuses one."""

from typing import TYPE_CHECKING
from unittest.mock import patch

import pytest
from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import CONF_API_KEY, CONF_URL
from homeassistant.data_entry_flow import FlowResultType

from custom_components.gomodel.const import DOMAIN

from . import setup_integration
from .const import API_KEY, ENTRY_DATA, HOST, NEW_API_KEY, URL

if TYPE_CHECKING:
    from unittest.mock import AsyncMock

    from homeassistant.core import HomeAssistant
    from pytest_homeassistant.common import MockConfigEntry

    from .conftest import FakeGoModel


async def _start(hass: HomeAssistant) -> str:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["errors"] == {}
    return result["flow_id"]


@pytest.mark.parametrize(
    "entered",
    [
        URL,
        "http://gomodel.example.com:8080",
        " http://gomodel.example.com:8080/ ",
        "http://gomodel.example.com:8080/v1/",
    ],
)
@pytest.mark.usefixtures("mock_setup_entry")
async def test_user(hass: HomeAssistant, gomodel: FakeGoModel, entered: str) -> None:
    """The address ends in ``/v1``, the key goes as a bearer token, the host names the entry."""
    flow_id = await _start(hass)

    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_URL: entered, CONF_API_KEY: f" {API_KEY} "}
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == HOST
    assert result["data"] == ENTRY_DATA
    assert [str(request.url) for request in gomodel.requests] == [f"{URL}/models"]


@pytest.mark.parametrize(
    ("status", "error"),
    [
        (401, "invalid_auth"),
        (403, "invalid_auth"),
        (404, "cannot_connect"),
        (500, "cannot_connect"),
        (None, "cannot_connect"),
    ],
)
@pytest.mark.usefixtures("mock_setup_entry")
async def test_user_errors(
    hass: HomeAssistant, gomodel: FakeGoModel, status: int | None, error: str
) -> None:
    """A refusal or no answer shows its error, and the form takes the address again."""
    gomodel.status = status
    flow_id = await _start(hass)

    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_URL: URL, CONF_API_KEY: API_KEY}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": error}

    gomodel.status = 200
    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_URL: URL, CONF_API_KEY: API_KEY}
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY


@pytest.mark.usefixtures("gomodel", "mock_setup_entry")
async def test_user_unexpected_error(hass: HomeAssistant) -> None:
    """An error nobody expected shows as unknown."""
    flow_id = await _start(hass)

    with patch("custom_components.gomodel.config_flow.list_models", side_effect=ValueError):
        result = await hass.config_entries.flow.async_configure(
            flow_id, {CONF_URL: URL, CONF_API_KEY: API_KEY}
        )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "unknown"}


@pytest.mark.usefixtures("mock_setup_entry")
async def test_user_already_configured(
    hass: HomeAssistant, gomodel: FakeGoModel, config_entry: MockConfigEntry
) -> None:
    """The same address cannot be set up twice, and GoModel is not asked."""
    config_entry.add_to_hass(hass)
    flow_id = await _start(hass)

    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_URL: "http://gomodel.example.com:8080/", CONF_API_KEY: NEW_API_KEY}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert gomodel.requests == []


async def test_reauth(
    hass: HomeAssistant, gomodel: FakeGoModel, config_entry: MockConfigEntry
) -> None:
    """A refused key starts the reauthentication; the new key is checked, kept and loaded."""
    assert await setup_integration(hass, config_entry)
    gomodel.key = NEW_API_KEY

    result = await config_entry.start_reauth_flow(hass)

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reauth_confirm"
    assert result["description_placeholders"] == {"name": HOST}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_KEY: API_KEY}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_KEY: f" {NEW_API_KEY} "}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert config_entry.data == {CONF_URL: URL, CONF_API_KEY: NEW_API_KEY}
    assert gomodel.requests[-1].headers["Authorization"] == f"Bearer {NEW_API_KEY}"


@pytest.mark.usefixtures("gomodel")
async def test_flow_starts_no_setup_twice(hass: HomeAssistant, mock_setup_entry: AsyncMock) -> None:
    """A created entry is set up once."""
    flow_id = await _start(hass)

    await hass.config_entries.flow.async_configure(flow_id, {CONF_URL: URL, CONF_API_KEY: API_KEY})
    await hass.async_block_till_done()

    assert len(mock_setup_entry.mock_calls) == 1
