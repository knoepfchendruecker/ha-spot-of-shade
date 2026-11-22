"""Constants for the WattMap integration."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "wattmap"
NAME: Final = "WattMap"
MANUFACTURER: Final = "WattMap"

# --- config entry keys -------------------------------------------------------
CONF_NAME: Final = "name"
CONF_POWER_SENSOR: Final = "power_sensor"
CONF_MAX_POWER: Final = "max_power"
CONF_LOCATION: Final = "location"
CONF_AZIMUTH_MIN: Final = "azimuth_min"
CONF_AZIMUTH_MAX: Final = "azimuth_max"
CONF_ELEVATION_MIN: Final = "elevation_min"
CONF_BIN_SIZE: Final = "bin_size"
CONF_SCALE: Final = "scale"
CONF_SAMPLE_INTERVAL: Final = "sample_interval"
CONF_INITIAL_IMPORT: Final = "initial_import"
CONF_INCLUDE_LTS: Final = "include_lts"
CONF_START: Final = "start"
CONF_CONFIRM: Final = "confirm"
CONF_PATH: Final = "path"
CONF_FILE: Final = "file"

# --- defaults ---------------------------------------------------------------
DEFAULT_AZIMUTH_MIN: Final = 0
DEFAULT_AZIMUTH_MAX: Final = 360
DEFAULT_ELEVATION_MIN: Final = -5
DEFAULT_BIN_SIZE: Final = 1
DEFAULT_SCALE: Final = 1
DEFAULT_SAMPLE_INTERVAL: Final = 60
DEFAULT_MAX_POWER: Final = 0
DEFAULT_INCLUDE_LTS: Final = True

# --- limits -----------------------------------------------------------------
ELEVATION_TOP: Final = 90
ELEVATION_MIN_ALLOWED: Final = -90
MIN_SCALE: Final = 1
MAX_SCALE: Final = 5
MIN_SAMPLE_INTERVAL: Final = 10
MAX_SAMPLE_INTERVAL: Final = 3600
MAX_POWER_LIMIT: Final = 1_000_000

# --- storage ----------------------------------------------------------------
STORAGE_VERSION: Final = 1
SAVE_DELAY: Final = 60  # seconds between debounced store writes

# --- analysis ---------------------------------------------------------------
ANALYSIS_DAYS: Final = 2  # window used to recommend a bin size
ANALYSIS_MAX_CHUNK: Final = 50_000  # downsample above this many history rows

# --- files ------------------------------------------------------------------
SUBDIR: Final = "wattmap"
EXPORT_SUBDIR: Final = ("wattmap", "exports")
IMPORT_SUBDIR: Final = ("wattmap", "imports")

# --- entities ---------------------------------------------------------------
SIGNAL_DEVICE_NAME: Final = "PV heatmap"

# --- units ------------------------------------------------------------------
UNIT_WATT: Final = "W"
UNIT_KILOWATT: Final = "kW"
ACCEPTED_POWER_UNITS: Final = frozenset({UNIT_WATT, UNIT_KILOWATT, None})

# --- services ---------------------------------------------------------------
SERVICE_IMPORT_HISTORY: Final = "import_history"
SERVICE_IMPORT_CSV: Final = "import_csv"
SERVICE_EXPORT_CSV: Final = "export_csv"
SERVICE_RESET: Final = "reset"
ATTR_ENTRY_ID: Final = "entry_id"

# --- repair issues ----------------------------------------------------------
ISSUE_SENSOR_MISSING: Final = "sensor_missing"
ISSUE_SENSOR_STALE: Final = "sensor_stale"
STALE_AFTER_HOURS: Final = 24

# --- misc -------------------------------------------------------------------
RECORDER_DOMAIN: Final = "recorder"
FILE_UPLOAD_DOMAIN: Final = "file_upload"
