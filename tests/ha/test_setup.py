"""Setup, unload, migration, Energy dashboard entities, repairs, diagnostics."""

from unittest.mock import AsyncMock

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant.common import MockConfigEntry

from common import DOMAIN, SERIAL, VALUES, setup, state

FLOWS = (
    "battery_charge_grid",
    "battery_charge_solar",
    "battery_discharge_home",
    "battery_discharge_grid",
)


async def test_energy_dashboard_entities(hass: HomeAssistant, api, tibber) -> None:
    """Per-direction battery counters and powers, the capacity sensor (HA 2026.12)."""
    entry = await setup(hass)
    coordinator = entry.runtime_data
    for key in FLOWS:
        energy = state(hass, "sensor", f"energy_{key}")
        assert energy.attributes["device_class"] == "energy"
        assert energy.attributes["state_class"] == "total_increasing"
        assert energy.attributes["unit_of_measurement"] == "kWh"
        power = state(hass, "sensor", f"{key}_power")
        assert power.attributes["device_class"] == "power"
        assert power.attributes["state_class"] == "measurement"
        assert power.attributes["unit_of_measurement"] == "W"
        assert float(power.state) == 0

    capacity = state(hass, "sensor", "battery_usable_capacity")
    assert capacity.attributes["device_class"] == "energy_storage"
    assert capacity.attributes["unit_of_measurement"] == "kWh"
    assert float(capacity.state) == 10
    assert capacity.attributes["source"] == "configured"

    # Charging 2 kW while the PV gives 500 W: 1.5 kW come from the grid.
    api.get_values.return_value = dict(
        VALUES, Battery_P="2000", Grid_P="2000", solar_total_P="500", Home_P="500"
    )
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert float(state(hass, "sensor", "battery_charge_grid_power").state) == 1500
    assert float(state(hass, "sensor", "battery_charge_solar_power").state) == 500
    totals = coordinator.energy.totals
    assert totals["battery_charge_grid"] > 0
    assert totals["battery_charge_grid"] + totals["battery_charge_solar"] == pytest.approx(
        totals["battery_charge"]
    )

    # No battery reading: the direction powers are unknown, not 0.
    api.get_values.return_value = {k: v for k, v in VALUES.items() if k != "Battery_P"}
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert state(hass, "sensor", "battery_discharge_home_power").state == "unknown"


async def test_unload_and_reload(hass: HomeAssistant, api, tibber) -> None:
    entry = await setup(hass)
    assert entry.state is ConfigEntryState.LOADED
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.NOT_LOADED
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.state is ConfigEntryState.LOADED


async def _setup_failing(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=SERIAL,
        version=1,
        minor_version=3,
        data={"host": "192.0.2.1", "username": "u", "password": "p"},
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_device_not_reachable_at_start(hass: HomeAssistant, api) -> None:
    from custom_components.hycube.api import HyCubeConnectionError

    api.get_info.side_effect = HyCubeConnectionError("down")
    entry = await _setup_failing(hass)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_rejected_credentials_start_reauth(hass: HomeAssistant, api) -> None:
    from custom_components.hycube.api import HyCubeAuthError

    api.get_info.side_effect = HyCubeAuthError("no")
    entry = await _setup_failing(hass)
    assert entry.state is ConfigEntryState.SETUP_ERROR
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert [f["context"]["source"] for f in flows] == ["reauth"]


async def test_credentials_rejected_while_running(hass: HomeAssistant, api, tibber) -> None:
    from custom_components.hycube.api import HyCubeAuthError

    entry = await setup(hass)
    api.get_values.side_effect = HyCubeAuthError("no")
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert [f["context"]["source"] for f in flows] == ["reauth"]


async def test_entities_become_unavailable(hass: HomeAssistant, api, tibber) -> None:
    from custom_components.hycube.api import HyCubeConnectionError

    entry = await setup(hass)
    coordinator = entry.runtime_data
    coordinator._last_success = 0  # the last good poll is long ago
    api.get_values.side_effect = HyCubeConnectionError("down")
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert state(hass, "sensor", "battery_power").state == "unavailable"
    # Energy counters are held by Home Assistant and stay valid.
    assert state(hass, "sensor", "energy_battery_charge_grid").state != "unavailable"

    api.get_values.side_effect = None
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert state(hass, "sensor", "battery_power").state != "unavailable"


async def test_migration_from_1_1(hass: HomeAssistant, api, tibber) -> None:
    from custom_components.hycube.const import (
        CONF_CMD_STANDARD,
        CONF_SHIFT_COST,
        LEGACY_CMD_STANDARD,
        LEGACY_SHIFT_COST,
    )

    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=SERIAL,
        version=1,
        minor_version=1,
        data={"host": "192.0.2.1", "username": "u", "password": "p"},
        options={CONF_CMD_STANDARD: LEGACY_CMD_STANDARD, CONF_SHIFT_COST: LEGACY_SHIFT_COST},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.minor_version == 3
    assert CONF_CMD_STANDARD not in entry.options
    assert CONF_SHIFT_COST not in entry.options


async def test_future_version_is_not_migrated(hass: HomeAssistant, api) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=SERIAL, version=2, data={"host": "h", "username": "u", "password": "p"}
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.MIGRATION_ERROR


async def test_capacity_repair_issue(hass: HomeAssistant, api, tibber) -> None:
    entry = await setup(hass)
    coordinator = entry.runtime_data
    issue_id = f"capacity_mismatch_{entry.entry_id}"
    registry = ir.async_get(hass)

    coordinator.capacity.kwh = 7.5
    coordinator.capacity.samples = 5
    await coordinator.async_refresh()
    issue = registry.async_get_issue(DOMAIN, issue_id)
    assert issue is not None
    assert issue.translation_placeholders == {"measured": "7.5", "configured": "10.0"}
    # The Energy dashboard gets the measured capacity.
    await hass.async_block_till_done()
    capacity = state(hass, "sensor", "battery_usable_capacity")
    assert float(capacity.state) == 7.5
    assert capacity.attributes["source"] == "measured"

    coordinator.capacity.kwh = 9.6  # within 15 %
    await coordinator.async_refresh()
    assert registry.async_get_issue(DOMAIN, issue_id) is None


async def test_tibber_home_repair_issue(hass: HomeAssistant, api, tibber) -> None:
    # Tibber knows "Home" and "Other", none is chosen.
    entry = await setup(hass, options={"plan_hold": True})
    issue_id = f"tibber_home_{entry.entry_id}"
    registry = ir.async_get(hass)
    issue = registry.async_get_issue(DOMAIN, issue_id)
    assert issue is not None
    assert issue.translation_placeholders == {"home": "Home", "homes": "Home, Other"}

    hass.config_entries.async_update_entry(entry, options={"tibber_home": "Home"})
    await hass.async_block_till_done(wait_background_tasks=True)
    assert registry.async_get_issue(DOMAIN, issue_id) is None


@pytest.mark.parametrize(
    ("options", "command_error", "key"),
    [
        ({"control_enabled": False}, None, "control_disabled"),
        ({"cmd_hold": ""}, None, "no_command"),
        ({}, "HyCubeConnectionError", "command_failed"),
    ],
)
async def test_errors_are_translated(
    hass: HomeAssistant, api, tibber, options: dict, command_error: str | None, key: str
) -> None:
    from custom_components.hycube import api as api_module

    entry = await setup(hass, options={"tibber_home": "Home", **options})
    if command_error:
        api.send_command.side_effect = getattr(api_module, command_error)("down")
    entity_id = state(hass, "select", "battery_mode").entity_id
    with pytest.raises(HomeAssistantError) as err:
        await hass.services.async_call(
            "select", "select_option", {"entity_id": entity_id, "option": "hold"}, blocking=True
        )
    assert err.value.translation_domain == DOMAIN
    assert err.value.translation_key == key
    assert entry.runtime_data.mode == "standard"


async def test_unknown_mode_and_soc(hass: HomeAssistant, api, tibber) -> None:
    entry = await setup(hass)
    coordinator = entry.runtime_data
    with pytest.raises(HomeAssistantError) as err:
        await coordinator.async_set_mode("turbo")
    assert err.value.translation_key == "unknown_mode"

    coordinator._latest_values = {}
    with pytest.raises(HomeAssistantError) as err:
        await coordinator.async_set_mode("hold")
    assert err.value.translation_key == "soc_unknown"


async def test_diagnostics_are_redacted(hass: HomeAssistant, api, tibber) -> None:
    from custom_components.hycube.diagnostics import async_get_config_entry_diagnostics

    api.get_info = AsyncMock(return_value={"HYCUBE_SERIAL": SERIAL, "HyWeb_Version": "2.065"})
    entry = await setup(hass)
    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert diag["entry"] == {"host": "**REDACTED**", "username": "**REDACTED**", "password": "**REDACTED**"}
    assert diag["options"]["tibber_home"] == "**REDACTED**"
    assert diag["info"]["HYCUBE_SERIAL"] == "**REDACTED**"
    assert "battery_charge_grid" in diag["energy_totals_wh"]
    assert diag["schedule"]["prices_available"] is True
