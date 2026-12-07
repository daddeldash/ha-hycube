"""Polling edge cases: gaps, busy device, status flags, hold release."""

import time
from datetime import timedelta

import pytest
from homeassistant.core import HomeAssistant

from common import DOMAIN, SERIAL, STATUS, VALUES, day_stats, setup, state


async def test_gap_is_filled_from_the_day_statistics(hass: HomeAssistant, api, tibber) -> None:
    entry = await setup(hass)
    coordinator = entry.runtime_data
    api.get_day_stats.return_value = day_stats(600, solar=0)
    # Last sample half an hour ago: the device statistics fill the hole.
    t0, powers = coordinator.energy.last
    coordinator.energy.last = (t0 - 1800, powers)
    before = dict(coordinator.energy.totals)
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    backfill = coordinator.last_backfill
    assert backfill["gap_seconds"] >= 1800
    assert backfill["buckets"] > 0
    assert coordinator.energy.totals["home"] - before["home"] == pytest.approx(300, rel=0.2)
    assert state(hass, "sensor", "last_backfill").state != "unknown"


async def test_gap_backfill_is_retried_then_given_up(hass: HomeAssistant, api, tibber) -> None:
    from custom_components.hycube.api import HyCubeConnectionError

    entry = await setup(hass)
    coordinator = entry.runtime_data
    api.get_day_stats.side_effect = HyCubeConnectionError("busy")
    t0, powers = coordinator.energy.last
    coordinator.energy.last = (t0 - 600, powers)
    for _ in range(2):  # kept open for another try
        await coordinator.async_refresh()
        assert coordinator.energy.last[0] == t0 - 600
    await coordinator.async_refresh()  # third failure: give up, bridge with live power
    assert coordinator.energy.last[0] > t0
    assert coordinator.last_backfill["buckets"] == 0


async def test_busy_device_backs_off_and_keeps_values(hass: HomeAssistant, api, tibber) -> None:
    from custom_components.hycube.api import HyCubeBusyError

    entry = await setup(hass)
    coordinator = entry.runtime_data
    api.get_values.side_effect = HyCubeBusyError("too many connections")
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert coordinator.data.stale is True
    assert coordinator.update_interval >= timedelta(seconds=30)
    assert state(hass, "sensor", "battery_power").state != "unavailable"


async def test_status_flags_follow_the_device(hass: HomeAssistant, api, tibber) -> None:
    from custom_components.hycube.api import HyCubeConnectionError

    entry = await setup(hass)
    coordinator = entry.runtime_data
    coordinator._last_status = 0
    status = dict(STATUS, manualChargingActivation="1", manualChargingSoc="70")
    api.get_data_row.side_effect = lambda: dict(status)
    await coordinator.async_refresh()
    assert coordinator.mode == "grid_charge"
    assert coordinator.target_soc == 70

    # Finished on the device itself.
    status["manualChargingActivation"] = "0"
    coordinator._last_status = 0
    coordinator._mode_set_at = 0
    await coordinator.async_refresh()
    assert coordinator.mode == "standard"

    # A failing status read keeps the values and retries soon.
    api.get_data_row.side_effect = HyCubeConnectionError("down")
    coordinator._last_status = 0
    await coordinator.async_refresh()
    assert coordinator.last_update_success
    assert time.time() - coordinator._last_status < coordinator._status_interval


async def test_target_soc_is_resent_while_charging(hass: HomeAssistant, api, tibber) -> None:
    entry = await setup(hass)
    coordinator = entry.runtime_data
    await coordinator.async_set_mode("grid_charge")
    entity_id = state(hass, "number", "grid_charge_target_soc").entity_id
    await hass.services.async_call(
        "number", "set_value", {"entity_id": entity_id, "value": 90}, blocking=True
    )
    assert api.send_command.call_args_list[-1].args[0].endswith("value=90")
    assert state(hass, "number", "grid_charge_target_soc").state == "90"


async def test_hold_follows_pv_and_release_is_watched(
    hass: HomeAssistant, api, tibber, caplog: pytest.LogCaptureFixture
) -> None:
    entry = await setup(hass)
    coordinator = entry.runtime_data
    await coordinator.async_set_mode("hold")
    assert coordinator.hold_active == 60

    # PV lifts the SoC: the limit is moved up.
    coordinator._mode_set_at = 0
    api.get_values.return_value = dict(VALUES, Battery_C="60", solar_total_P="2000")
    await coordinator.async_refresh()
    await hass.async_block_till_done(wait_background_tasks=True)
    assert coordinator.hold_active == 40
    assert api.send_command.call_args_list[-1].args[0].endswith("x_active=40&x_passive=5")

    # Left "hold", but the home keeps drawing from the grid.
    await coordinator.async_set_mode("standard")
    api.get_values.return_value = dict(VALUES, Battery_C="60", Grid_P="800")
    await coordinator.async_refresh()
    assert coordinator._release_idle_since is not None
    coordinator._release_idle_since -= 3600  # an hour later
    await coordinator.async_refresh()
    assert "does not discharge" in caplog.text
    assert coordinator._release_until == 0

    # The re-sent hold command can fail without breaking the poll.
    from custom_components.hycube.api import HyCubeConnectionError

    api.send_command.side_effect = HyCubeConnectionError("down")
    coordinator.mode = "hold"
    await coordinator._resend_hold()
    assert "hold update failed" in caplog.text


async def test_broken_store_falls_back(hass: HomeAssistant, hass_storage, api, tibber) -> None:
    hass_storage[f"{DOMAIN}.stored"] = {}
    from pytest_homeassistant.common import MockConfigEntry

    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=SERIAL,
        version=1,
        minor_version=3,
        data={"host": "192.0.2.1", "username": "u", "password": "p"},
        options={"tibber_home": "Home"},
    )
    hass_storage[f"{DOMAIN}.{entry.entry_id}"] = {
        "version": 1,
        "key": f"{DOMAIN}.{entry.entry_id}",
        "data": {"mode": "turbo", "counter_efficiency": {"efficiency": "x"}},
    }
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    coordinator = entry.runtime_data
    assert coordinator.mode == "standard"
    assert coordinator.counter_efficiency is None


async def test_history_load_stops_on_errors(hass: HomeAssistant, api, tibber) -> None:
    from custom_components.hycube.api import HyCubeConnectionError

    entry = await setup(hass)
    coordinator = entry.runtime_data
    days = coordinator.archive.count()
    api.get_day_stats.side_effect = HyCubeConnectionError("down")
    await coordinator._scheduled_profile_rebuild(None)
    assert coordinator.archive.count() == days
