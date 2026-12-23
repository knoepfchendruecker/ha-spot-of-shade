"""Constants for the Spot of Shade integration."""

from __future__ import annotations

from enum import StrEnum
from typing import Final

DOMAIN: Final = "spot_of_shade"
MANUFACTURER: Final = "Spot of Shade"

#: contract version the Lovelace cards check; bump when the card module and the
#: integration must move together (a new or changed command), not for a purely
#: additive field inside an existing payload
CARD_API_VERSION: Final = 4

#: stored entry locations keep five decimals (about 1 m): precise for the sun
#: path while avoiding long coordinate fractions from the setup form
LOCATION_DECIMALS: Final = 5
#: diagnostics show two decimals (about a kilometre): enough for the sun path
#: and troubleshooting location mismatches without home-address precision
DIAGNOSTIC_LOCATION_DECIMALS: Final = 2

# --- config entry keys -------------------------------------------------------
CONF_NAME: Final = "name"
CONF_POWER_SENSOR: Final = "power_sensor"
CONF_MAX_POWER: Final = "max_power"
CONF_LOCATION: Final = "location"
CONF_AZIMUTH_MIN: Final = "azimuth_min"
CONF_AZIMUTH_MAX: Final = "azimuth_max"
CONF_ELEVATION_MIN: Final = "elevation_min"
CONF_CELL_SIZE: Final = "cell_size"
CONF_IMAGE_SCALE: Final = "image_scale"
CONF_INITIAL_IMPORT: Final = "initial_import"
CONF_INCLUDE_LTS: Final = "include_lts"
CONF_START: Final = "start"
CONF_CONFIRM: Final = "confirm"
CONF_FILE: Final = "file"
CONF_SPREAD_GAPS: Final = "spread_gaps"
CONF_SPREAD_HOURS: Final = "spread_hours"
CONF_FILL_ONLY: Final = "fill_only"
CONF_RESET_FIRST: Final = "reset_first"
CONF_STALE_AFTER: Final = "stale_after"

# --- defaults ---------------------------------------------------------------
DEFAULT_AZIMUTH_MIN: Final = 0
DEFAULT_AZIMUTH_MAX: Final = 360
DEFAULT_ELEVATION_MIN: Final = -90  # a battery reports at night
DEFAULT_CELL_SIZE: Final = 1
DEFAULT_SCALE: Final = 1
DEFAULT_MAX_POWER: Final = 0
DEFAULT_INCLUDE_LTS: Final = True
DEFAULT_SPREAD_HOURS: Final = True
DEFAULT_FILL_ONLY: Final = True
DEFAULT_RESET_FIRST: Final = False
DEFAULT_STALE_AFTER: Final = 72
#: hours without a report before the stale-sensor repair; 0 disables it.
#: The right value is a property of the source sensor: a PV sensor reports every
#: few minutes, a battery can idle for days when the weather is dark. Three days
#: is the default - the picture is a long-term record, not an alarm, and 24 h
#: fired on ordinary winter days (22-25 times in 17 months, all on quiet sensors).
STALE_AFTER_CHOICES: Final = (24, 72, 168, 336, 0)

IMAGE_MARGIN: Final = 3  # pixels of frame band around the scaled heatmap
CONF_CROP: Final = "crop"
CONF_CROP_AZIMUTH_MIN: Final = "crop_azimuth_min"
CONF_CROP_AZIMUTH_MAX: Final = "crop_azimuth_max"
CONF_CROP_ELEVATION_MIN: Final = "crop_elevation_min"
CONF_CROP_ELEVATION_MAX: Final = "crop_elevation_max"
CROP_AUTO: Final = "auto"
CROP_OFF: Final = "off"
CROP_MANUAL: Final = "manual"
CROP_SUN: Final = "sun"
DEFAULT_CROP: Final = CROP_AUTO
DEFAULT_CROP_AZIMUTH_MIN: Final = 0
DEFAULT_CROP_AZIMUTH_MAX: Final = 360
CONF_PEAK_FLOOR: Final = "peak_floor"
CONF_BAND_SHARE: Final = "band_share"
#: what the azimuth ticks say: nothing, degrees, or compass letters in the
#: instance language (German names east "Ost", so its letter is O, not E)
CONF_LABELS: Final = "labels"
LABELS_NONE: Final = "none"
LABELS_DEGREES: Final = "degrees"
LABELS_BEARINGS: Final = "bearings"
DEFAULT_LABELS: Final = LABELS_DEGREES
# One sample per minute is the finest cadence the sun geometry can use:
# at 1 degree it needs roughly one to four minutes per cell, so anything
# faster only repeats the same cell. Doubles as the heartbeat that catches
# a plateau after a restart and runs the repair checks.
SAMPLE_MIN_SPACING: Final = 60
IMAGE_THROTTLE: Final = 30  # seconds between image re-renders

# --- limits -----------------------------------------------------------------
ELEVATION_TOP: Final = 90
ELEVATION_MIN_ALLOWED: Final = -90
MIN_SCALE: Final = 1
MAX_SCALE: Final = 20
MAX_POWER_LIMIT: Final = 1_000_000

# --- storage ----------------------------------------------------------------
STORAGE_VERSION: Final = 1
SAVE_DELAY: Final = 60  # seconds between debounced store writes

# --- analysis ---------------------------------------------------------------
ANALYSIS_DAYS: Final = 7  # window used to recommend a bin size (inside the
# default recorder retention of ten days, long enough that a single cloudy day
# does not flip the recommendation)
#: the longer side the scale aims at: every grid width renders about this size,
#: the shorter side follows from the aspect. A coarse grid hits MAX_SCALE first.
TARGET_IMAGE_SIDE: Final = 720  # px, scale recommendation
ANALYSIS_MAX_CHUNK: Final = 50_000  # downsample above this many history rows

# --- entities ---------------------------------------------------------------

# --- units ------------------------------------------------------------------
UNIT_WATT: Final = "W"
UNIT_KILOWATT: Final = "kW"
ACCEPTED_POWER_UNITS: Final = frozenset({UNIT_WATT, UNIT_KILOWATT, None})

# --- services ---------------------------------------------------------------
SERVICE_IMPORT_HISTORY: Final = "import_history"
SERVICE_EXPORT_CSV: Final = "export_csv"
SERVICE_EXPORT_HORIZON: Final = "export_horizon"
ATTR_ENTRY_ID: Final = "entry_id"

# --- repair issues ----------------------------------------------------------
ISSUE_SENSOR_MISSING: Final = "sensor_missing"
ISSUE_SENSOR_STALE: Final = "sensor_stale"
ISSUE_UNSUPPORTED_UNIT: Final = "unsupported_unit"

# --- vocabulary -------------------------------------------------------------
class SensorHealth(StrEnum):
    """What the configured power sensor currently is."""

    OK = "ok"
    MISSING = "missing"
    UNAVAILABLE = "unavailable"


# --- misc -------------------------------------------------------------------
RECORDER_DOMAIN: Final = "recorder"
FILE_UPLOAD_DOMAIN: Final = "file_upload"
