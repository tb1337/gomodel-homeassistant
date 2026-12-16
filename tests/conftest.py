"""Fixtures of the integration's tests: a fake GoModel instead of a GoModel."""

from dataclasses import dataclass, field
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, patch

import httpx2
import pytest
from homeassistant.setup import async_setup_component
from openai import AsyncOpenAI
from pytest_homeassistant.common import MockConfigEntry

from custom_components.gomodel.const import DOMAIN

from .const import API_KEY, ENTRY_DATA, HOST, MODELS

if TYPE_CHECKING:
    from collections.abc import Iterator

    from homeassistant.core import HomeAssistant


@dataclass
class FakeGoModel:
    """Stand for GoModel: answer ``GET /v1/models`` and keep every request."""

    # None stands for a GoModel that cannot be reached.
    status: int | None = 200
    key: str = API_KEY
    requests: list[httpx2.Request] = field(default_factory=list)

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        """Answer as GoModel would, or fail as an unreachable host does."""
        self.requests.append(request)
        if self.status is None:
            msg = "unreachable"
            raise httpx2.ConnectError(msg, request=request)
        if request.headers.get("Authorization") != f"Bearer {self.key}":
            return httpx2.Response(401, json={"error": {"message": "invalid API key"}})
        if self.status != 200:
            return httpx2.Response(self.status, json={"error": {"message": "refused"}})
        models = [{"id": m, "object": "model", "created": 0, "owned_by": "x"} for m in MODELS]
        return httpx2.Response(200, json={"object": "list", "data": models})


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Let Home Assistant load the integration from custom_components."""


@pytest.fixture(autouse=True)
async def setup_homeassistant(hass: HomeAssistant) -> None:
    """Set up what the integration's dependency conversation needs: Home Assistant's core."""
    assert await async_setup_component(hass, "homeassistant", {})


@pytest.fixture(autouse=True)
def no_retry_wait() -> Iterator[None]:
    """Let the openai client try again without waiting."""
    with patch.object(AsyncOpenAI, "_calculate_retry_timeout", return_value=0):
        yield


@pytest.fixture
def gomodel() -> Iterator[FakeGoModel]:
    """Give the integration a client whose requests the fake GoModel answers."""
    fake = FakeGoModel()
    client = httpx2.AsyncClient(transport=httpx2.MockTransport(fake.handle))
    with patch("custom_components.gomodel.client.get_async_client", return_value=client):
        yield fake


@pytest.fixture
def mock_setup_entry() -> Iterator[AsyncMock]:
    """Keep the config flow's tests from setting the entry up."""
    with patch("custom_components.gomodel.async_setup_entry", return_value=None) as setup_entry:
        yield setup_entry


@pytest.fixture
def config_entry() -> MockConfigEntry:
    """Return a config entry of the GoModel in the fixtures."""
    return MockConfigEntry(domain=DOMAIN, title=HOST, data=ENTRY_DATA)
