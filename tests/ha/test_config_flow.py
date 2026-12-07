"""Config flow: setup, errors, duplicates, reauth and reconfigure."""

from collections.abc import Iterator
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant.common import MockConfigEntry

from common import DOMAIN, SERIAL

USER_INPUT = {"host": "192.0.2.1", "username": "hycube", "password": "secret"}


@pytest.fixture
def flow_api() -> Iterator[AsyncMock]:
    """The device as the config flow sees it; setting the entry up is skipped."""
    with (
        patch("custom_components.hycube.config_flow.HyCubeApi") as cls,
        patch("custom_components.hycube.async_setup_entry", return_value=True),
    ):
        cls.return_value.get_info = AsyncMock(return_value={"HYCUBE_SERIAL": SERIAL})
        yield cls.return_value.get_info


def _entry(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=SERIAL, version=1, minor_version=3, data=dict(USER_INPUT)
    )
    entry.add_to_hass(hass)
    return entry


async def test_user_flow(hass: HomeAssistant, flow_api: AsyncMock) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {}

    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == f"HyCube {SERIAL}"
    assert result["data"] == USER_INPUT
    assert result["result"].unique_id == SERIAL


async def test_user_flow_without_serial_uses_the_host(
    hass: HomeAssistant, flow_api: AsyncMock
) -> None:
    flow_api.return_value = {}
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == USER_INPUT["host"]


@pytest.mark.parametrize(
    ("error", "reason"),
    [("HyCubeAuthError", "invalid_auth"), ("HyCubeConnectionError", "cannot_connect")],
)
async def test_user_flow_recovers_from_errors(
    hass: HomeAssistant, flow_api: AsyncMock, error: str, reason: str
) -> None:
    from custom_components.hycube import api

    flow_api.side_effect = getattr(api, error)("boom")
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": reason}

    flow_api.side_effect = None
    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_same_device_twice_is_refused(hass: HomeAssistant, flow_api: AsyncMock) -> None:
    entry = _entry(hass)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**USER_INPUT, "host": "192.0.2.9"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    # The known device moved: its address is updated.
    assert entry.data["host"] == "192.0.2.9"


async def test_reauth(hass: HomeAssistant, flow_api: AsyncMock) -> None:
    from custom_components.hycube.api import HyCubeAuthError

    entry = _entry(hass)
    result = await entry.start_reauth_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reauth_confirm"

    flow_api.side_effect = HyCubeAuthError("no")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"username": "hycube", "password": "wrong"}
    )
    assert result["errors"] == {"base": "invalid_auth"}

    flow_api.side_effect = None
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"username": "hycube", "password": "new"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data["password"] == "new"
    assert entry.data["host"] == USER_INPUT["host"]


async def test_reconfigure(hass: HomeAssistant, flow_api: AsyncMock) -> None:
    from custom_components.hycube.api import HyCubeConnectionError

    entry = _entry(hass)
    result = await entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure"

    flow_api.side_effect = HyCubeConnectionError("down")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**USER_INPUT, "host": "192.0.2.7"}
    )
    assert result["errors"] == {"base": "cannot_connect"}

    flow_api.side_effect = None
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**USER_INPUT, "host": "192.0.2.7"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data["host"] == "192.0.2.7"


async def test_reconfigure_to_another_device_is_refused(
    hass: HomeAssistant, flow_api: AsyncMock
) -> None:
    entry = _entry(hass)
    flow_api.return_value = {"HYCUBE_SERIAL": "OTHER"}
    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**USER_INPUT, "host": "192.0.2.7"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "unique_id_mismatch"
    assert entry.data["host"] == USER_INPUT["host"]
