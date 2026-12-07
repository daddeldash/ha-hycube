"""Constants for the HyCube integration."""

from __future__ import annotations

from datetime import timedelta
from typing import Final

DOMAIN: Final = "hycube"
MANUFACTURER: Final = "HyCube Technologies GmbH"

DEFAULT_USERNAME: Final = "hycube"
DEFAULT_PASSWORD: Final = "hycube"

# --- Options -----------------------------------------------------------------
CONF_SCAN_INTERVAL: Final = "scan_interval"
CONF_STATUS_INTERVAL: Final = "status_interval"
CONF_BATTERY_CAPACITY: Final = "battery_capacity"
CONF_PROFILE_WEEKS: Final = "profile_weeks"  # no longer used: the archive is kept for good
CONF_TEMPERATURE_ENTITY: Final = "temperature_entity"
CONF_WEATHER_ENTITY: Final = "weather_entity"
CONF_PROFILE_SOURCE: Final = "profile_source"
CONF_CONTROL_ENABLED: Final = "control_enabled"
CONF_CMD_STANDARD: Final = "cmd_standard"
CONF_CMD_HOLD: Final = "cmd_hold"
CONF_CMD_GRID_CHARGE: Final = "cmd_grid_charge"
# Schedule ("Fahrplan") options
CONF_TIBBER_HOME: Final = "tibber_home"
CONF_PLAN_GRID_CHARGE: Final = "plan_grid_charge"
CONF_PLAN_HOLD: Final = "plan_hold"
CONF_GRID_CHARGE_POWER: Final = "grid_charge_power"
CONF_MAX_CHARGE_SOC: Final = "max_charge_soc"
CONF_EFFICIENCY: Final = "efficiency"
CONF_SHIFT_COST: Final = "shift_cost"
CONF_EXPORT_PRICE: Final = "export_price"
CONF_PV_FACTOR: Final = "pv_factor"
CONF_PV_AUTO_CORRECT: Final = "pv_auto_correct"
CONF_STANDBY_POWER: Final = "standby_power"

DEFAULT_GRID_CHARGE_POWER: Final = 2500  # W drawn from the grid while charging
DEFAULT_MAX_CHARGE_SOC: Final = 100  # % grid charging never goes above this
# ct per kWh moved in time. The cautious plan (three cases, efficiency
# discount, cost per mode change) covers model errors already; on fourteen
# real days an extra 1 ct halved the saving and made the worst case worse.
DEFAULT_SHIFT_COST: Final = 0.0
LEGACY_SHIFT_COST: Final = 1.0  # default up to version 1.3, dropped by the migration
DEFAULT_EXPORT_PRICE: Final = 0.0  # ct per kWh fed into the grid
DEFAULT_PV_FACTOR: Final = 1.0
# Stored-and-returned share of the energy charged into the battery, used until
# the integration has measured it.
DEFAULT_EFFICIENCY: Final = 0.78
# W the storage system draws on top while the battery holds energy. On the
# author's device the daily energy balance showed no such difference (about
# 1 W); its trickle charge is part of the measured efficiency already.
DEFAULT_STANDBY_POWER: Final = 0
# Version 1.3 suggested 50 W; that value is dropped by the entry migration.
LEGACY_STANDBY_POWER: Final = 50
# The schedule only leaves "standard" if that still pays with these
# assumptions: less consumption to cover, more PV for free, a worse battery.
CAUTION_LOAD: Final = 0.75
CAUTION_PV: Final = 1.25
CAUTION_EFFICIENCY: Final = 0.9
# A measured efficiency already contains the trickle charge, so less is taken off.
CAUTION_EFFICIENCY_MEASURED: Final = 0.95
# Efficiency from the charge and discharge counters: days looked at, and how
# much must have been charged in them for the ratio to be trusted.
EFFICIENCY_WINDOW_DAYS: Final = 90
EFFICIENCY_MIN_CHARGE: Final = 15.0  # kWh
EFFICIENCY_MIN_DAYS: Final = 14
# A plan must save at least this much (EUR) in every case it is tested on.
PLAN_MIN_GAIN: Final = 0.05
# The battery stops delivering at the reserve and its SoC reading recovers a
# few percent afterwards. Up to this much above the reserve counts as empty.
BATTERY_REST_MARGIN: Final = 5  # %
# Highest charge and discharge power seen: held for this long, and only
# trusted above PEAK_MIN_POWER.
PEAK_WINDOW: Final = 60  # s
PEAK_MIN_POWER: Final = 500  # W
EFFICIENCY_MIN_SAMPLES: Final = 3
# AC/DC conversion when charging from the grid, on top of the battery losses.
GRID_CHARGE_AC_EFFICIENCY: Final = 0.95
# Changing the battery mode sends requests that rewrite the device's battery
# split; a plan must gain at least this much (EUR) per change.
PLAN_SWITCH_COST: Final = 0.005
PLAN_SLOT_MINUTES: Final = 15
# After leaving "hold" the battery was seen not to discharge for up to 1.5 h.
# The plan assumes that long, so it ends "hold" early enough.
HOLD_RELEASE_IDLE: Final = 5400  # s
# "Hold" is left out of the plan this long after the controller was seen
# refilling the reserve from the grid.
HOLD_BLOCK_SECONDS: Final = 86400

DEFAULT_SCAN_INTERVAL: Final = 10  # s, realtime power values (/get_values/)
MIN_SCAN_INTERVAL: Final = 5
DEFAULT_STATUS_INTERVAL: Final = 60  # s, status flags (/data_row/)
DEFAULT_BATTERY_CAPACITY: Final = 10.0  # kWh usable

# Command templates for the battery modes, one request per line, sent in order.
# From the HyWeb UI (2.065):
#   /smartCharging/ManualChargingActivation/?value=<SoC>  grid charging up to SoC
#   /smartCharging/ManualChargingActivation/?value=       stop grid charging
#   /Bat/setCustomBat/?x_active=<%>&x_passive=<%>         battery split: normal
#       operation and buffer; emergency reserve is the rest above 5 % protection
# There is no "block discharge" request. "Hold" shrinks normal operation so the
# reserve starts at the current SoC (x_active = 100 - SoC, at least 10).
# Placeholders: {soc} grid-charge target, {current_soc}, {hold_active}.
BATTERY_PROTECTION: Final = 5  # % deep-discharge protection, never usable
BATTERY_ACTIVE_DEFAULT: Final = 85  # % normal operation of the default split
BATTERY_SPLIT_DEFAULT: Final = (
    f"/Bat/setCustomBat/?x_active={BATTERY_ACTIVE_DEFAULT}&x_passive=5"
)
CHARGE_STOP: Final = "/smartCharging/ManualChargingActivation/?value="
DEFAULT_CMD_STANDARD: Final = f"{CHARGE_STOP}\n{BATTERY_SPLIT_DEFAULT}"
DEFAULT_CMD_HOLD: Final = (
    f"{CHARGE_STOP}\n/Bat/setCustomBat/?x_active={{hold_active}}&x_passive=5"
)
DEFAULT_CMD_GRID_CHARGE: Final = (
    f"{BATTERY_SPLIT_DEFAULT}\n/smartCharging/ManualChargingActivation/?value={{soc}}"
)
# Single-request defaults of entry version 1.1, replaced by the migration.
LEGACY_CMD_STANDARD: Final = CHARGE_STOP
LEGACY_CMD_GRID_CHARGE: Final = "/smartCharging/ManualChargingActivation/?value={soc}"

HOLD_MIN_ACTIVE: Final = 10  # % normal operation never set below this
HOLD_RESEND_STEP: Final = 5  # % SoC rise before the hold limit is moved up
HOLD_RESEND_MIN_INTERVAL: Final = 900  # s between two hold updates
# Battery charging above this while PV is below HOLD_PV_IDLE in hold mode
# means the controller refills the reserve from the grid.
HOLD_GRID_CHARGE_WARN: Final = 100  # W
HOLD_PV_IDLE: Final = 50  # W
# After leaving "hold" the battery should supply the home again. Grid import
# above this while the battery idles above its reserve is reported once.
HOLD_RELEASE_GRID_MIN: Final = 50  # W
HOLD_RELEASE_WATCH: Final = 3600  # s after leaving hold that are watched
HOLD_RELEASE_WARN_AFTER: Final = 600  # s of idling before the warning

# --- Capacity estimate --------------------------------------------------------
CAPACITY_MIN_DROP: Final = 20  # % SoC drop per discharge sample
# Charging rarely runs 20 % in one go in winter; both ends of a stretch sit on
# a SoC step, so a shorter one is still exact enough for the running mean.
CAPACITY_MIN_RISE: Final = 10  # % SoC rise per charge sample
CAPACITY_MAX_CHARGE_WH: Final = 20  # opposite flow that invalidates a stretch
CAPACITY_WEIGHT: Final = 0.3  # weight of a new sample in the running mean

# --- Polling behaviour --------------------------------------------------------
MAX_BACKOFF: Final = timedelta(minutes=5)
# After "Too many connections" stay away at least this long.
BUSY_BACKOFF: Final = timedelta(seconds=60)
TOKEN_REFRESH_MARGIN: Final = 120  # s before "exp" a new token is requested
REQUEST_TIMEOUT: Final = 10  # s
REQUEST_SPACING: Final = 0.5  # s minimum between two requests to the device
# Transient poll failures within this window keep the last values instead of
# turning every entity unavailable.
STALE_TOLERANCE: Final = timedelta(seconds=120)
# Past days of /db_today/ fetched for the archive, one at a time.
HISTORY_REQUEST_SPACING: Final = 3.0  # s
# Days fetched per run (nightly and at start) until the archive reaches as far
# back as the device's own statistics.
ARCHIVE_DAYS_PER_RUN: Final = 30

# A gap between two successful samples longer than this triggers a backfill
# from the 5-minute statistics of /db_today/.
GAP_BACKFILL_FACTOR: Final = 3
GAP_MIN_BACKFILL: Final = timedelta(seconds=90)
# Without backfill data, gaps up to this length are bridged by trapezoid rule;
# longer gaps are skipped rather than guessed.
GAP_MAX_INTERPOLATE: Final = timedelta(minutes=10)

STORAGE_VERSION: Final = 1
STORAGE_SAVE_DELAY: Final = 30  # s

# --- Battery modes ------------------------------------------------------------
MODE_STANDARD: Final = "standard"
MODE_HOLD: Final = "hold"
MODE_GRID_CHARGE: Final = "grid_charge"
MODES: Final = [MODE_STANDARD, MODE_HOLD, MODE_GRID_CHARGE]
MODE_COMMAND_OPTION: Final = {
    MODE_STANDARD: CONF_CMD_STANDARD,
    MODE_HOLD: CONF_CMD_HOLD,
    MODE_GRID_CHARGE: CONF_CMD_GRID_CHARGE,
}
MODE_COMMAND_DEFAULT: Final = {
    MODE_STANDARD: DEFAULT_CMD_STANDARD,
    MODE_HOLD: DEFAULT_CMD_HOLD,
    MODE_GRID_CHARGE: DEFAULT_CMD_GRID_CHARGE,
}

# --- Schedule: what supplies the home in a slot ---------------------------------
SOURCE_SOLAR: Final = "solar"
SOURCE_BATTERY: Final = "battery"
SOURCE_GRID: Final = "grid"
SOURCE_GRID_CHARGE: Final = "grid_charge"
SOURCES: Final = [SOURCE_SOLAR, SOURCE_BATTERY, SOURCE_GRID, SOURCE_GRID_CHARGE]

DEFAULT_TARGET_SOC: Final = 80

# --- Energy counters (keys of the persisted totals, Wh) -----------------------
ENERGY_GRID_IMPORT: Final = "grid_import"
ENERGY_GRID_EXPORT: Final = "grid_export"
ENERGY_BATTERY_CHARGE: Final = "battery_charge"
ENERGY_BATTERY_DISCHARGE: Final = "battery_discharge"
ENERGY_SOLAR: Final = "solar"
ENERGY_EXTERNAL: Final = "external_production"
ENERGY_HOME: Final = "home"
# Battery flows per direction (Energy dashboard 2026.12, "separately for
# grid, solar and home"). Charge = from solar + from grid, discharge = to
# home + to grid; the split is made per sample, see energy.battery_flows().
ENERGY_BATTERY_CHARGE_SOLAR: Final = "battery_charge_solar"
ENERGY_BATTERY_CHARGE_GRID: Final = "battery_charge_grid"
ENERGY_BATTERY_DISCHARGE_HOME: Final = "battery_discharge_home"
ENERGY_BATTERY_DISCHARGE_GRID: Final = "battery_discharge_grid"
ENERGY_BATTERY_FLOWS: Final = [
    ENERGY_BATTERY_CHARGE_GRID,
    ENERGY_BATTERY_CHARGE_SOLAR,
    ENERGY_BATTERY_DISCHARGE_HOME,
    ENERGY_BATTERY_DISCHARGE_GRID,
]
ENERGY_KEYS: Final = [
    ENERGY_GRID_IMPORT,
    ENERGY_GRID_EXPORT,
    ENERGY_BATTERY_CHARGE,
    ENERGY_BATTERY_DISCHARGE,
    ENERGY_SOLAR,
    ENERGY_EXTERNAL,
    ENERGY_HOME,
    *ENERGY_BATTERY_FLOWS,
]
