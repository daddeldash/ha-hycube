"""The HTTP client against a mocked HyWeb interface."""

import asyncio
import base64
import json
import time
from collections.abc import Iterator
from datetime import date
from unittest.mock import patch

import aiohttp
import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from pytest_homeassistant.test_util.aiohttp import (
    AiohttpClientMocker,
    AiohttpClientMockResponse,
)

BASE = "http://192.0.2.1"
TOKEN = base64.b64encode(json.dumps({"exp": time.time() + 3600}).encode()).decode()


@pytest.fixture(autouse=True)
def _fast() -> Iterator[None]:
    from custom_components.hycube import api

    api._TOKENS.clear()
    with patch.object(api, "REQUEST_SPACING", 0):
        yield
    api._TOKENS.clear()


def _client(hass: HomeAssistant, password: str = "p"):
    from custom_components.hycube.api import HyCubeApi

    return HyCubeApi(async_get_clientsession(hass), "192.0.2.1/", "u", password)


async def test_token_is_fetched_once_and_shared(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(f"{BASE}/auth/", text=f'"{TOKEN}"')
    aioclient_mock.get(f"{BASE}/info/", json={"HYCUBE_SERIAL": "SN"})
    aioclient_mock.get(f"{BASE}/get_values/", json={"Battery_C": "50"})
    aioclient_mock.get(f"{BASE}/data_row/", json={"EPS_enable_r": "1"})

    client = _client(hass)
    assert client.host == BASE
    assert await client.get_info() == {"HYCUBE_SERIAL": "SN"}
    assert await client.get_values() == {"Battery_C": "50"}
    # A second client (reload, config flow) reuses the token.
    assert await _client(hass).get_data_row() == {"EPS_enable_r": "1"}
    auth_calls = [c for c in aioclient_mock.mock_calls if str(c[1]).endswith("/auth/")]
    assert len(auth_calls) == 1
    assert aioclient_mock.mock_calls[1][3]["Authorization"] == TOKEN


async def test_rejected_credentials(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    from custom_components.hycube.api import HyCubeAuthError

    aioclient_mock.get(f"{BASE}/auth/", text="Unauthorized")
    with pytest.raises(HyCubeAuthError):
        await _client(hass).get_info()


@pytest.mark.parametrize("answer", [{"status": 401}, {"text": "unauthorized"}])
async def test_rejected_token_is_renewed_once(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, answer: dict
) -> None:
    from custom_components.hycube.api import HyCubeAuthError

    aioclient_mock.get(f"{BASE}/auth/", text=TOKEN)
    aioclient_mock.get(f"{BASE}/info/", **answer)
    with pytest.raises(HyCubeAuthError):
        await _client(hass).get_info()
    assert sum(str(c[1]).endswith("/auth/") for c in aioclient_mock.mock_calls) == 2


@pytest.mark.parametrize(
    ("answer", "error"),
    [
        ({"text": "Too many connections"}, "HyCubeBusyError"),
        ({"status": 500}, "HyCubeConnectionError"),
        ({"text": "<html>"}, "HyCubeConnectionError"),
        ({"exc": asyncio.TimeoutError()}, "HyCubeConnectionError"),
        ({"exc": aiohttp.ClientOSError()}, "HyCubeConnectionError"),
    ],
)
async def test_device_errors(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, answer: dict, error: str
) -> None:
    from custom_components.hycube import api

    aioclient_mock.get(f"{BASE}/auth/", text=TOKEN)
    aioclient_mock.get(f"{BASE}/get_values/", **answer)
    with pytest.raises(getattr(api, error)):
        await _client(hass).get_values()


async def test_closed_keep_alive_socket_is_retried(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    calls = 0

    async def flaky(method, url, data):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise aiohttp.ServerDisconnectedError()
        return AiohttpClientMockResponse(method, url, json={"ok": 1})

    aioclient_mock.get(f"{BASE}/auth/", text=TOKEN)
    aioclient_mock.get(f"{BASE}/get_values/", side_effect=flaky)
    assert await _client(hass).get_values() == {"ok": 1}
    assert calls == 2


async def test_day_stats(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.get(f"{BASE}/auth/", text=TOKEN)
    aioclient_mock.get(f"{BASE}/db_today/", json=[])
    assert await _client(hass).get_day_stats(date(2026, 12, 1)) == {}
    assert aioclient_mock.mock_calls[-1][1].query["day"] == "2026-12-01"


async def test_commands(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    from custom_components.hycube.api import HyCubeError

    aioclient_mock.get(f"{BASE}/auth/", text=TOKEN)
    aioclient_mock.get(f"{BASE}/smartCharging/ManualChargingActivation/", text="ok")
    client = _client(hass)
    assert await client.send_command("/smartCharging/ManualChargingActivation/?value=") == "ok"
    assert aioclient_mock.mock_calls[-1][1].query["value"] == ""
    for bad in ("http://evil.example/x", "relative/path", "//evil.example/x"):
        with pytest.raises(HyCubeError):
            await client.send_command(bad)


async def test_token_without_expiry_lives_ten_minutes(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(f"{BASE}/auth/", text="not-a-token")
    aioclient_mock.get(f"{BASE}/info/", json={})
    client = _client(hass)
    await client.get_info()
    assert 500 < client._token_exp - time.time() <= 600
