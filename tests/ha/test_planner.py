"""Schedule edge cases: odd prices, the Energy dashboard's Tibber home, control errors."""

from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.core import HomeAssistant

from common import VALUES, setup


async def test_bad_price_rows_are_skipped(hass: HomeAssistant, api, tibber) -> None:
    tibber["prices"]["Home"].insert(0, {"start_time": "2026-12-07T00:00:00+00:00", "price": None})
    entry = await setup(hass)
    planner = entry.runtime_data.planner
    assert planner.home == "Home"
    assert planner.error is None


async def test_no_homes_keep_the_last_prices(hass: HomeAssistant, api, tibber) -> None:
    tibber["prices"] = {}
    entry = await setup(hass)
    planner = entry.runtime_data.planner
    assert planner.home is None
    assert planner.error == "no_prices"


async def test_home_of_the_energy_dashboard(hass: HomeAssistant, api, tibber) -> None:
    hass.states.async_set("sensor.price_other", "0.3", {"app_nickname": "Other"})
    sources = [
        {"type": "solar"},
        {"type": "grid", "flow_from": [{"entity_energy_price": "sensor.price_other"}]},
    ]
    with patch(
        "custom_components.hycube.planner.HyCubePlanner._energy_sources",
        AsyncMock(return_value=sources),
    ):
        entry = await setup(hass, options={"plan_hold": True})
    assert entry.runtime_data.planner.home == "Other"


async def test_no_state_of_charge_means_no_plan(hass: HomeAssistant, api, tibber) -> None:
    api.get_values.return_value = {k: v for k, v in VALUES.items() if k != "Battery_C"}
    entry = await setup(hass)
    assert entry.runtime_data.planner.error == "no_soc"


async def test_failing_calculation_does_not_break_polling(
    hass: HomeAssistant, api, tibber, caplog: pytest.LogCaptureFixture
) -> None:
    entry = await setup(hass)
    planner = entry.runtime_data.planner
    with patch.object(planner, "_calculate", side_effect=RuntimeError("boom")):
        await planner._scheduled_update(None)
    assert "schedule calculation failed" in caplog.text
    assert entry.runtime_data.last_update_success


async def test_plan_gone_undoes_only_its_own_mode(hass: HomeAssistant, api, tibber) -> None:
    entry = await setup(hass)
    coordinator = entry.runtime_data
    planner = coordinator.planner
    await planner.async_set_auto(True)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert coordinator.mode == "grid_charge"

    # Already in the wanted mode: nothing is sent again.
    api.send_command.reset_mock()
    await planner._apply()
    api.send_command.assert_not_called()

    # Without a plan the mode the plan set is undone.
    planner.plan = None
    await planner._apply()
    assert coordinator.mode == "standard"


async def test_control_errors_are_logged(
    hass: HomeAssistant, api, tibber, caplog: pytest.LogCaptureFixture
) -> None:
    from custom_components.hycube.api import HyCubeConnectionError

    entry = await setup(hass)
    planner = entry.runtime_data.planner
    api.send_command.side_effect = HyCubeConnectionError("down")
    await planner.async_set_auto(True)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert "could not set mode" in caplog.text
    assert entry.runtime_data.mode == "standard"


async def test_hold_is_blocked_once(hass: HomeAssistant, api, tibber) -> None:
    entry = await setup(hass)
    planner = entry.runtime_data.planner
    planner.block_hold()
    until = planner.hold_blocked_until
    planner.block_hold()
    assert planner.hold_blocked_until == until
