"""The entities pass Home Assistant's own Energy dashboard validation.

Needs Home Assistant 2026.12 or later (batteries measured per direction).
"""

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant.components.recorder.common import (
    async_wait_recording_done,
    do_adhoc_statistics,
)

from common import DOMAIN, SERIAL, VALUES, setup

energy_const = pytest.importorskip("homeassistant.components.energy.const")
if not hasattr(energy_const, "BATTERY_DIRECTIONS"):
    pytest.skip("Energy dashboard without per-direction batteries", allow_module_level=True)


def _id(hass: HomeAssistant, key: str) -> str:
    entity_id = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, f"{SERIAL}_{key}")
    assert entity_id, key
    return entity_id


async def test_battery_per_direction_passes_validation(
    hass: HomeAssistant, api, tibber
) -> None:
    from homeassistant.components.energy.data import async_get_manager
    from homeassistant.components.energy.validate import async_validate

    # Charging from grid and PV, so every counter has moved.
    api.get_values.return_value = dict(
        VALUES, Battery_P="2000", Grid_P="1700", solar_total_P="800", Home_P="500"
    )
    entry = await setup(hass)
    await entry.runtime_data.async_refresh()
    assert await async_setup_component(hass, "energy", {})
    await hass.async_block_till_done()

    manager = await async_get_manager(hass)
    await manager.async_update(
        {
            "energy_sources": [
                {
                    "type": "grid",
                    "stat_energy_from": _id(hass, "energy_grid_import"),
                    "stat_energy_to": _id(hass, "energy_grid_export"),
                    "stat_cost": None,
                    "entity_energy_price": None,
                    "number_energy_price": None,
                    "stat_compensation": None,
                    "entity_energy_price_export": None,
                    "number_energy_price_export": None,
                    "power_config": {
                        "stat_rate_from": _id(hass, "grid_import_power"),
                        "stat_rate_to": _id(hass, "grid_export_power"),
                    },
                },
                {
                    "type": "solar",
                    "stat_energy_from": _id(hass, "energy_solar"),
                    "stat_rate": _id(hass, "solar_power"),
                },
                {
                    "type": "battery",
                    "stat_energy_from_grid": _id(hass, "energy_battery_charge_grid"),
                    "stat_energy_from_solar": _id(hass, "energy_battery_charge_solar"),
                    "stat_energy_to_home": _id(hass, "energy_battery_discharge_home"),
                    "stat_energy_to_grid": _id(hass, "energy_battery_discharge_grid"),
                    "power_config": {
                        "stat_rate_from_grid": _id(hass, "battery_charge_grid_power"),
                        "stat_rate_from_solar": _id(hass, "battery_charge_solar_power"),
                        "stat_rate_to_home": _id(hass, "battery_discharge_home_power"),
                        "stat_rate_to_grid": _id(hass, "battery_discharge_grid_power"),
                    },
                    "stat_soc": _id(hass, "battery_soc"),
                    "entity_capacity": _id(hass, "battery_usable_capacity"),
                },
            ]
        }
    )
    await hass.async_block_till_done()
    battery = manager.data["energy_sources"][2]
    assert battery["entity_capacity"] == _id(hass, "battery_usable_capacity")
    assert battery["power_config"]["stat_rate_from_grid"] == _id(hass, "battery_charge_grid_power")

    await async_wait_recording_done(hass)
    now = dt_util.utcnow()
    start = now.replace(minute=now.minute - now.minute % 5, second=0, microsecond=0)
    # Compile the statistics of the current five minutes, as the recorder
    # does at their end.
    do_adhoc_statistics(hass, start=start)
    await async_wait_recording_done(hass)

    result = (await async_validate(hass)).as_dict()
    assert result["energy_sources"] == [[], [], []], result
