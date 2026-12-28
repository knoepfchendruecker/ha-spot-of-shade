"""Config, reconfigure and options flow for Spot of Shade."""

from __future__ import annotations

import asyncio
import logging
import math
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import probatio as vol
from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    ConfigEntry,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    BooleanSelector,
    DateSelector,
    EntitySelector,
    EntitySelectorConfig,
    EntityWithDeviceFilterSelectorConfig,
    FileSelector,
    FileSelectorConfig,
    LocationSelector,
    LocationSelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
)
from homeassistant.util import dt as dt_util

from . import bounds, font, horizon
from .analysis import analysis_days, async_analyze
from .backfill import store_uploaded_file
from .const import (
    ANALYSIS_DAYS,
    CONF_AZIMUTH_MAX,
    CONF_AZIMUTH_MIN,
    CONF_BAND_SHARE,
    CONF_CELL_SIZE,
    CONF_CONFIRM,
    CONF_CROP,
    CONF_CROP_AZIMUTH_MAX,
    CONF_CROP_AZIMUTH_MIN,
    CONF_CROP_ELEVATION_MAX,
    CONF_CROP_ELEVATION_MIN,
    CONF_ELEVATION_MIN,
    CONF_FILE,
    CONF_FILL_ONLY,
    CONF_IMAGE_SCALE,
    CONF_INCLUDE_LTS,
    CONF_INITIAL_IMPORT,
    CONF_LABELS,
    CONF_LOCATION,
    CONF_MAX_POWER,
    CONF_NAME,
    CONF_PEAK_FLOOR,
    CONF_POWER_SENSOR,
    CONF_RESET_FIRST,
    CONF_SPREAD_GAPS,
    CONF_SPREAD_HOURS,
    CONF_STALE_AFTER,
    CONF_START,
    CROP_AUTO,
    CROP_MANUAL,
    CROP_OFF,
    CROP_SUN,
    DEFAULT_AZIMUTH_MAX,
    DEFAULT_AZIMUTH_MIN,
    DEFAULT_CELL_SIZE,
    DEFAULT_CROP,
    DEFAULT_ELEVATION_MIN,
    DEFAULT_FILL_ONLY,
    DEFAULT_INCLUDE_LTS,
    DEFAULT_LABELS,
    DEFAULT_MAX_POWER,
    DEFAULT_RESET_FIRST,
    DEFAULT_SPREAD_HOURS,
    DOMAIN,
    ELEVATION_MIN_ALLOWED,
    ELEVATION_TOP,
    LABELS_BEARINGS,
    LABELS_DEGREES,
    LABELS_NONE,
    LOCATION_DECIMALS,
    MAX_POWER_LIMIT,
    MAX_SCALE,
    MIN_SCALE,
    STALE_AFTER_CHOICES,
    TARGET_IMAGE_SIDE,
)
from .errors import BackfillError
from .heatmap import MAX_CELL_SIZE, MIN_CELL_SIZE, Grid, round_degrees
from .http import download_link
from .image import view_for
from .model import SpotOfShadeConfig, stale_after_hours
from .png import image_size
from .recorder import purge_keep_days
from .runtime import SpotOfShadeRuntime
from .sampling import (
    MIN_SAMPLES,
    SamplingAnalysis,
    format_seconds,
    static_recommendation,
)
from .values import unit_is_supported

_LOGGER = logging.getLogger(__name__)

STEP_USER = "user"
STEP_LOCATION = "location"
STEP_BOUNDS = "bounds"
STEP_RESOLUTION = "resolution"
STEP_RECONFIGURE_RESOLUTION = "reconfigure_resolution"
STEP_RECONFIGURE_LOCATION = "reconfigure_location"
STEP_RECONFIGURE_BOUNDS = "reconfigure_bounds"
STEP_IMAGE = "image"
STEP_HISTORY = "history"

CONF_IMPORT_NOW = "import_now"
DEFAULT_IMPORT_DAYS = 365
LEGACY_KEYS = ("sample_interval",)


def _as_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _with_name(name: str, **placeholders: str) -> dict[str, str]:
    """Start a dialog's placeholders with the service name."""
    return {"name": name, **placeholders}


def _clamped_cell_size(value: Any) -> int:
    """A stored cell width clamped into the offered range for repair flows."""
    try:
        size = int(value)
    except (TypeError, ValueError, OverflowError):
        return DEFAULT_CELL_SIZE
    return min(MAX_CELL_SIZE, max(MIN_CELL_SIZE, size))


def _one_year_ago() -> str:
    return (dt_util.now().date() - timedelta(days=DEFAULT_IMPORT_DAYS)).isoformat()


def _iso_date(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text = str(value).strip()
    return text or None


def recommended_scale(columns: int, rows: int) -> int:
    """The factor that brings the longer side nearest the target (halves up).

    A single factor scales both axes, so the target belongs to the longer side:
    every landscape grid then renders about the same width, the height follows
    the elevation range, and a portrait grid cannot be blown up into a column of
    three thousand pixels. A coarse grid reaches MAX_SCALE first.
    """
    longest = max(columns, rows)
    if not longest:
        return MAX_SCALE
    factor = math.floor(TARGET_IMAGE_SIDE / longest + 0.5)
    return min(MAX_SCALE, max(MIN_SCALE, factor))


def _window_degrees(grid: Grid, window: Any) -> tuple[int, int, int, int]:
    """The window in degrees, for prefilling the manual fields."""
    details = bounds.window_details(grid, window)
    return (
        int(details["azimuth_min"]),
        int(details["azimuth_max"]),
        int(details["elevation_min"]),
        int(details["elevation_max"]),
    )


def _image_size(columns: int, rows: int, factor: int, labels: str) -> tuple[int, int]:
    """The render's own arithmetic, so the promise and the PNG cannot drift."""
    return image_size(columns, rows, factor, labels)


#: bytes one cell costs in memory: array('q') maxima plus array('H') counts
BYTES_PER_CELL = 10


def _format_memory(megabytes: float) -> str:
    """Memory of a grid in whole MB, or whole KB below one megabyte."""
    kilobytes = round(megabytes * 1000)
    if kilobytes < 1000:
        return f"{kilobytes} KB"
    return f"{round(kilobytes / 1000)} MB"


def _cell_options(
    grid: Grid, labels: str = DEFAULT_LABELS
) -> list[SelectOptionDict]:
    """One option per cell width, labelled with the size and memory it costs.

    The factor follows from the grid, so the numbers are the final ones - the old
    form printed sizes for the preselected width while the user could pick another.
    """
    options: list[SelectOptionDict] = []
    for size in range(MIN_CELL_SIZE, MAX_CELL_SIZE + 1):
        candidate = replace(grid, cell_size=size)
        factor = recommended_scale(candidate.columns, candidate.rows)
        width, height = _image_size(
            candidate.columns, candidate.rows, factor, labels
        )
        megabytes = candidate.columns * candidate.rows * BYTES_PER_CELL / 1_000_000
        options.append(
            {
                "value": str(size),
                "label": (
                    f"{size}° – {width}×{height} px · "
                    f"{_format_memory(megabytes)}"
                ),
            }
        )
    return options


def _retention_placeholders(hass: Any) -> dict[str, str]:
    """The configured recorder retention as days and as an ISO date."""
    days = purge_keep_days(hass)
    if days is None:
        return {"retention_days": "-", "retention_date": "-"}
    return {
        "retention_days": str(days),
        "retention_date": (
            dt_util.now().date() - timedelta(days=days)
        ).isoformat(),
    }


def _unlink_uploaded_copy(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        _LOGGER.debug("Could not remove an uploaded CSV copy", exc_info=True)


def _format_finished(value: str | None) -> str:
    """The last import completion in local time, as a neutral ISO date and time."""
    if not value:
        return "-"
    parsed = dt_util.parse_datetime(value)
    if parsed is None:
        return "-"
    return dt_util.as_local(parsed).strftime("%Y-%m-%d, %H:%M")


class _LenientLocationSelector(LocationSelector):
    """Keep the location selector UI but validate emptiness in the flow.

    Home Assistant validates a selected location before the step handler runs
    and would surface raw schema keys such as ``location.latitude``. The flow
    reports a localized error instead; valid coordinates are converted there.
    """

    def __call__(self, data: Any) -> Any:
        return data


class SpotOfShadeConfigFlow(ConfigFlow, domain=DOMAIN):
    """Ask for one PV system in five steps."""

    VERSION = 1

    def __init__(self) -> None:
        self._collected: dict[str, Any] = {}
        self._pending_import: dict[str, Any] | None = None
        self._analysis: SamplingAnalysis | None = None
        self._analysis_loaded = False
        self._analysis_days = ANALYSIS_DAYS

    # -- helpers --------------------------------------------------------------
    @property
    def _reconfiguring(self) -> bool:
        return self.source == SOURCE_RECONFIGURE

    def _merged(self) -> dict[str, Any]:
        base: dict[str, Any] = {}
        if self._reconfiguring:
            base = {
                key: value
                for key, value in self._get_reconfigure_entry().data.items()
                if key != CONF_INITIAL_IMPORT and key not in LEGACY_KEYS
            }
        base.update(self._collected)
        return base

    def _reconfigure_name(self) -> str:
        """The service name as currently entered in this reconfigure flow."""
        name = self._merged().get(CONF_NAME)
        if name:
            return str(name)
        return self._get_reconfigure_entry().title

    def _latitude(self, data: dict[str, Any]) -> float:
        """The latitude a form default starts from: stored, or HA's until saved."""
        location = data.get(CONF_LOCATION)
        latitude = location.get("latitude") if isinstance(location, dict) else None
        return self.hass.config.latitude if latitude is None else float(latitude)

    def _partial_config(self) -> SpotOfShadeConfig:
        return SpotOfShadeConfig.from_dict(self._merged())

    def _default_name(self, sensor: str) -> str:
        state = self.hass.states.get(sensor)
        if state is not None:
            friendly = state.attributes.get("friendly_name")
            if friendly:
                return str(friendly)
        return sensor.split(".", 1)[-1].replace("_", " ").title()

    async def _async_load_analysis(self) -> SamplingAnalysis | None:
        if self._analysis_loaded:
            return self._analysis
        self._analysis_loaded = True
        self._analysis_days = analysis_days(self.hass)
        try:
            self._analysis = await async_analyze(
                self.hass, self._partial_config(), self._analysis_days
            )
        except Exception:
            _LOGGER.debug("Cadence analysis unavailable", exc_info=True)
            self._analysis = None
        return self._analysis

    def _measured_cell_size(self, analysis: SamplingAnalysis | None) -> int:
        """What the measured cadence suggests, independent of stored config."""
        if analysis is not None and analysis.recommendation is not None:
            return analysis.recommendation
        if analysis is not None and analysis.median_interval:
            return static_recommendation(analysis.median_interval)
        return DEFAULT_CELL_SIZE

    def _preselected_cell_size(
        self, defaults: dict[str, Any], measured: int
    ) -> int:
        """The value the selector starts with: the stored one when reconfiguring.

        The reconfigure text names that value as preselected ("the currently used
        grid ({stored_cell_size}°)"), while the recommendation it prints is only a
        measurement. A reconfigure visit is often about a different setting - the
        sensor, the location, the picture, the crop - and this dialog comes along;
        a new grid would then be applied by a Submit nobody meant as a grid change,
        and a regrid reshapes the stored data.
        """
        if defaults.get(CONF_CELL_SIZE) is not None:
            return _clamped_cell_size(defaults.get(CONF_CELL_SIZE))
        if self._reconfiguring:
            # the same source the sentence quotes, so the two cannot drift
            return self._stored_cell_size()
        return measured

    def _grid_for(self, defaults: dict[str, Any], cell_size: int) -> Grid:
        return SpotOfShadeConfig.from_dict(
            {
                **defaults,
                **self._collected,
                CONF_CELL_SIZE: _clamped_cell_size(cell_size),
            }
        ).grid

    def _async_finish(self) -> ConfigFlowResult:
        data = {
            key: value
            for key, value in self._merged().items()
            if key != CONF_INITIAL_IMPORT and key not in LEGACY_KEYS
        }
        if self._pending_import is not None:
            data[CONF_INITIAL_IMPORT] = self._pending_import
        if CONF_AZIMUTH_MIN not in data and CONF_AZIMUTH_MAX not in data:
            # a new entry has no stored grid yet: start the full circle at the
            # seam opposite the noon sun, so the arc does not sit on both edges
            data[CONF_AZIMUTH_MIN], data[CONF_AZIMUTH_MAX] = (
                bounds.full_circle_bounds(self._latitude(data))
            )
        try:
            config = SpotOfShadeConfig.from_dict(data)
        except (KeyError, TypeError, ValueError) as err:
            _LOGGER.debug("Rejecting invalid Spot of Shade data %s: %s", data, err)
            return self.async_abort(reason="invalid_config")
        if self._reconfiguring:
            entry = self._get_reconfigure_entry()
            was_loaded = entry.state is ConfigEntryState.LOADED
            # Write the data and let the update listener schedule the reload:
            # Home Assistant 2026.12 drops reloads scheduled by the flow itself
            # when an update listener is registered. A failed setup has no
            # listener, so its repaired configuration reloads explicitly.
            self.hass.config_entries.async_update_entry(
                entry, data=data, title=config.name
            )
            if not was_loaded:
                self.hass.config_entries.async_schedule_reload(entry.entry_id)
            return self.async_abort(
                reason="reconfigure_successful",
                description_placeholders=_with_name(config.name),
            )
        return self.async_create_entry(title=config.name, data=data)

    # -- step 1: sensor -------------------------------------------------------
    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        defaults = self._merged()
        if user_input is not None:
            sensor = user_input[CONF_POWER_SENSOR]
            state = self.hass.states.get(sensor)
            unit = (
                None if state is None else state.attributes.get("unit_of_measurement")
            )
            if not unit_is_supported(unit):
                errors["base"] = "invalid_unit"
            else:
                name = str(user_input.get(CONF_NAME) or "").strip() or (
                    self._default_name(sensor)
                )
                self._collected.update(user_input)
                self._collected[CONF_NAME] = name
                self._collected[CONF_STALE_AFTER] = stale_after_hours(
                    user_input.get(CONF_STALE_AFTER)
                )
                return await self.async_step_location()
        stored_max = "-"
        if self._reconfiguring:
            runtime = getattr(self._get_reconfigure_entry(), "runtime_data", None)
            if runtime is not None and runtime.data.heatmap.reference >= 0:
                stored_max = f"{runtime.data.heatmap.reference} W"
        return self.async_show_form(
            step_id=STEP_USER,
            data_schema=vol.Schema(
                {
                    vol.Optional(
                        CONF_NAME, default=defaults.get(CONF_NAME, vol.UNDEFINED)
                    ): TextSelector(),
                    vol.Required(
                        CONF_POWER_SENSOR,
                        default=defaults.get(CONF_POWER_SENSOR, vol.UNDEFINED),
                    ): EntitySelector(
                        EntitySelectorConfig(
                            domain="sensor",
                            multiple=False,
                            filter=[
                                EntityWithDeviceFilterSelectorConfig(
                                    domain="sensor", device_class="power"
                                ),
                                EntityWithDeviceFilterSelectorConfig(
                                    domain="sensor",
                                    unit_of_measurement=["W", "kW"],
                                ),
                            ],
                        )
                    ),
                    vol.Optional(
                        CONF_MAX_POWER,
                        default=defaults.get(CONF_MAX_POWER, DEFAULT_MAX_POWER),
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=0,
                            max=MAX_POWER_LIMIT,
                            step=1,
                            unit_of_measurement="W",
                            mode=NumberSelectorMode.BOX,
                        )
                    ),
                    vol.Optional(
                        CONF_STALE_AFTER,
                        default=str(
                            stale_after_hours(defaults.get(CONF_STALE_AFTER))
                        ),
                    ): SelectSelector(
                        SelectSelectorConfig(
                            options=[str(hours) for hours in STALE_AFTER_CHOICES],
                            translation_key="stale_after",
                        )
                    ),
                }
            ),
            errors=errors,
            description_placeholders={"max_stored": stored_max},
        )

    # -- step 2: observer -----------------------------------------------------
    async def async_step_location(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        defaults = self._merged()
        errors: dict[str, str] = {}
        if user_input is not None:
            location = user_input.get(CONF_LOCATION)
            if not isinstance(location, dict):
                errors["base"] = "location_required"
            else:
                try:
                    latitude = round(
                        float(location["latitude"]), LOCATION_DECIMALS
                    )
                    longitude = round(
                        float(location["longitude"]), LOCATION_DECIMALS
                    )
                except (KeyError, TypeError, ValueError):
                    errors["base"] = "location_required"
                else:
                    self._collected[CONF_LOCATION] = {
                        "latitude": latitude,
                        "longitude": longitude,
                    }
                    if self._reconfiguring:
                        # a grid change belongs to reconfigure; a new entry starts
                        # with the full range and crops only the picture
                        return await self.async_step_bounds()
                    return await self.async_step_image()

        existing = defaults.get(CONF_LOCATION)
        if isinstance(existing, dict) and existing.get("latitude") is not None:
            suggested = {
                "latitude": round(float(existing["latitude"]), LOCATION_DECIMALS),
                "longitude": round(float(existing["longitude"]), LOCATION_DECIMALS),
            }
        else:
            # the form is prefilled from Home Assistant, never wired to it:
            # what is saved here is the service's own copy
            suggested = {
                "latitude": round(self.hass.config.latitude, LOCATION_DECIMALS),
                "longitude": round(self.hass.config.longitude, LOCATION_DECIMALS),
            }
        placeholders = {
            "latitude": f"{suggested['latitude']:.5f}",
            "longitude": f"{suggested['longitude']:.5f}",
        }
        step_id = STEP_LOCATION
        if self._reconfiguring:
            step_id = STEP_RECONFIGURE_LOCATION
            placeholders = _with_name(self._reconfigure_name(), **placeholders)
        return self.async_show_form(
            step_id=step_id,
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_LOCATION, default=suggested): (
                        _LenientLocationSelector(
                            LocationSelectorConfig(icon="mdi:solar-power")
                        )
                    )
                }
            ),
            errors=errors,
            description_placeholders=placeholders,
        )

    async def async_step_reconfigure_location(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """The observer step inside reconfigure, named for this service."""
        return await self.async_step_location(user_input)

    # -- step 3: bounds -------------------------------------------------------
    async def async_step_bounds(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        defaults = self._merged()
        if user_input is not None:
            elevation_min = _as_int(
                user_input.get(CONF_ELEVATION_MIN), DEFAULT_ELEVATION_MIN
            )
            if not ELEVATION_MIN_ALLOWED <= elevation_min < ELEVATION_TOP:
                errors["base"] = "invalid_elevation"
            else:
                self._collected[CONF_AZIMUTH_MIN] = _as_int(
                    user_input.get(CONF_AZIMUTH_MIN), DEFAULT_AZIMUTH_MIN
                )
                self._collected[CONF_AZIMUTH_MAX] = _as_int(
                    user_input.get(CONF_AZIMUTH_MAX), DEFAULT_AZIMUTH_MAX
                )
                self._collected[CONF_ELEVATION_MIN] = elevation_min
                if self._reconfiguring:
                    return await self.async_step_reconfigure_resolution()
                return await self.async_step_image()
        anchor_start, anchor_end = bounds.full_circle_bounds(
            self._latitude(defaults)
        )
        start = _as_int(defaults.get(CONF_AZIMUTH_MIN, anchor_start), anchor_start)
        end = _as_int(defaults.get(CONF_AZIMUTH_MAX, anchor_end), anchor_end)
        placeholders = self._bounds_placeholders(defaults)
        step_id = STEP_BOUNDS
        if self._reconfiguring:
            step_id = STEP_RECONFIGURE_BOUNDS
            placeholders = _with_name(self._reconfigure_name(), **placeholders)
        return self.async_show_form(
            step_id=step_id,
            data_schema=vol.Schema(
                {
                    vol.Optional(
                        CONF_AZIMUTH_MIN,
                        default=start,
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=0,
                            max=359,
                            step=1,
                            unit_of_measurement="°",
                            mode=NumberSelectorMode.BOX,
                        )
                    ),
                    vol.Optional(
                        CONF_AZIMUTH_MAX,
                        default=end,
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=1,
                            max=360,
                            step=1,
                            unit_of_measurement="°",
                            mode=NumberSelectorMode.BOX,
                        )
                    ),
                    vol.Optional(
                        CONF_ELEVATION_MIN,
                        default=defaults.get(
                            CONF_ELEVATION_MIN, DEFAULT_ELEVATION_MIN
                        ),
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=ELEVATION_MIN_ALLOWED,
                            max=ELEVATION_TOP - 1,
                            step=1,
                            unit_of_measurement="°",
                            mode=NumberSelectorMode.BOX,
                        )
                    ),
                }
            ),
            errors=errors,
            description_placeholders=placeholders,
        )

    async def async_step_reconfigure_bounds(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """The bounds step inside reconfigure, named for this service."""
        return await self.async_step_bounds(user_input)

    def _bounds_placeholders(self, defaults: dict[str, Any]) -> dict[str, str]:
        """What the sun path and the stored data suggest, as pure data.

        The prose lives in the translation; here only the numbers are built, so
        the two languages cannot drift apart.
        """
        suggestion: dict[str, Any] | None = None
        if self._reconfiguring:
            runtime = getattr(self._get_reconfigure_entry(), "runtime_data", None)
            if runtime is not None:
                suggestion = runtime.suggestion
        if suggestion is None:
            latitude = self._latitude(defaults)
            grid = self._grid_for(
                defaults, _clamped_cell_size(defaults.get(CONF_CELL_SIZE))
            )
            suggestion = bounds.suggest(
                latitude=latitude, extent=None, grid=grid
            ).as_dict()
        low = _as_int(suggestion["azimuth_min"], 0)
        high = _as_int(suggestion["azimuth_max"], 0)
        azimuth = "0°–360°" if low % 360 == high % 360 else f"{low}°–{high}°"
        return {
            "azimuth": azimuth,
            "elevation_min": f"{_as_int(suggestion['elevation_min'], 0)}°",
        }

    # -- step 4: resolution ---------------------------------------------------
    async def async_step_resolution(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return await self._async_resolution(STEP_RESOLUTION, user_input)

    async def async_step_reconfigure_resolution(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """The same step, plus a note about the data already stored."""
        return await self._async_resolution(
            STEP_RECONFIGURE_RESOLUTION, user_input
        )

    async def _async_resolution(
        self, step_id: str, user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        defaults = self._merged()
        analysis = await self._async_load_analysis()
        if user_input is not None:
            self._collected[CONF_CELL_SIZE] = _clamped_cell_size(
                user_input.get(CONF_CELL_SIZE)
            )
            # the scaling factor is not a question: it follows from the grid, so
            # that the picture reaches a readable width
            grid = self._grid_for(self._merged(), self._collected[CONF_CELL_SIZE])
            self._collected[CONF_IMAGE_SCALE] = recommended_scale(
                grid.columns, grid.rows
            )
            if self._reconfiguring:
                return self._async_finish()
            return await self.async_step_history()

        measured = self._measured_cell_size(analysis)
        selected = self._preselected_cell_size(defaults, measured)
        grid = self._grid_for(defaults, selected)
        placeholders = {
            "sensor": self._collected.get(CONF_POWER_SENSOR, "-"),
            "days": str(self._analysis_days),
            "values": str(analysis.sample_count if analysis is not None else 0),
            "min_values": str(MIN_SAMPLES),
            "median": format_seconds(
                analysis.median_interval if analysis is not None else None
            ),
            "jump": (
                "-"
                if analysis is None or analysis.azimuth_jump_p95 is None
                else str(round_degrees(analysis.azimuth_jump_p95))
            ),
            "recommendation": f"{measured}°",
            "target_px": str(TARGET_IMAGE_SIDE),
            "max_scale": str(MAX_SCALE),
        }
        if step_id == STEP_RECONFIGURE_RESOLUTION:
            # only this step's text writes {stored_cell_size} and {name}; a
            # future step routed through here must not reach for a reconfigure
            # entry that may not exist
            placeholders["stored_cell_size"] = str(self._stored_cell_size())
            placeholders["name"] = self._reconfigure_name()
        return self.async_show_form(
            step_id=step_id,
            data_schema=vol.Schema(
                {
                    vol.Optional(
                        CONF_CELL_SIZE, default=str(selected)
                    ): SelectSelector(
                        SelectSelectorConfig(
                            options=_cell_options(grid, self._labels()),
                            mode=SelectSelectorMode.LIST,
                        )
                    ),
                }
            ),
            description_placeholders=placeholders,
        )

    def _labels(self) -> str:
        """The label mode this entry has (or the default while configuring)."""
        labels = str(self._merged().get(CONF_LABELS, DEFAULT_LABELS))
        if labels not in (LABELS_NONE, LABELS_DEGREES, LABELS_BEARINGS):
            return DEFAULT_LABELS
        return labels

    def _stored_cell_size(self) -> int:
        """Cell width the stored data was recorded with."""
        runtime: SpotOfShadeRuntime | None = getattr(
            self._get_reconfigure_entry(), "runtime_data", None
        )
        if runtime is not None:
            return runtime.data.heatmap.grid.cell_size
        return _clamped_cell_size(
            self._get_reconfigure_entry().data.get(CONF_CELL_SIZE)
        )

    # -- step 5: picture -------------------------------------------------------
    async def async_step_image(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Labels and crop mode; the data arrives after the flow, the sun is known."""
        defaults = self._merged()
        labels = str(defaults.get(CONF_LABELS, DEFAULT_LABELS))
        if labels not in (LABELS_NONE, LABELS_DEGREES, LABELS_BEARINGS):
            labels = DEFAULT_LABELS
        crop = str(defaults.get(CONF_CROP, DEFAULT_CROP))
        if crop not in (CROP_AUTO, CROP_SUN, CROP_OFF, CROP_MANUAL):
            crop = DEFAULT_CROP
        if user_input is not None:
            submitted = str(user_input.get(CONF_LABELS, labels))
            self._collected[CONF_LABELS] = (
                submitted
                if submitted in (LABELS_NONE, LABELS_DEGREES, LABELS_BEARINGS)
                else labels
            )
            submitted_crop = str(user_input.get(CONF_CROP, crop))
            self._collected[CONF_CROP] = (
                submitted_crop
                if submitted_crop in (CROP_AUTO, CROP_SUN, CROP_OFF)
                else crop
            )
            return await self.async_step_resolution()
        return self.async_show_form(
            step_id=STEP_IMAGE,
            description_placeholders={
                "bearings": ", ".join(font.bearings(self.hass.config.language)),
            },
            data_schema=vol.Schema(
                {
                    vol.Optional(CONF_LABELS, default=labels): SelectSelector(
                        SelectSelectorConfig(
                            options=[
                                LABELS_NONE,
                                LABELS_DEGREES,
                                LABELS_BEARINGS,
                            ],
                            translation_key="labels_mode",
                        )
                    ),
                    vol.Optional(CONF_CROP, default=crop): SelectSelector(
                        SelectSelectorConfig(
                            options=[CROP_AUTO, CROP_SUN, CROP_OFF],
                            translation_key="crop_mode",
                        )
                    ),
                }
            ),
        )

    # -- step 6: initial import ----------------------------------------------
    async def async_step_history(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            start = _iso_date(user_input.get(CONF_START))
            if user_input.get(CONF_IMPORT_NOW, True) and start:
                self._pending_import = {
                    CONF_START: start,
                    CONF_INCLUDE_LTS: bool(
                        user_input.get(CONF_INCLUDE_LTS, DEFAULT_INCLUDE_LTS)
                    ),
                    CONF_SPREAD_HOURS: bool(
                        user_input.get(CONF_SPREAD_HOURS, DEFAULT_SPREAD_HOURS)
                    ),
                    CONF_FILL_ONLY: bool(
                        user_input.get(CONF_FILL_ONLY, DEFAULT_FILL_ONLY)
                    ),
                    CONF_RESET_FIRST: bool(
                        user_input.get(CONF_RESET_FIRST, DEFAULT_RESET_FIRST)
                    ),
                }
            return self._async_finish()
        return self.async_show_form(
            step_id=STEP_HISTORY,
            data_schema=vol.Schema(
                {
                    vol.Optional(CONF_IMPORT_NOW, default=True): BooleanSelector(),
                    vol.Optional(CONF_START, default=_one_year_ago()): DateSelector(),
                    vol.Optional(
                        CONF_INCLUDE_LTS, default=DEFAULT_INCLUDE_LTS
                    ): BooleanSelector(),
                    vol.Optional(
                        CONF_SPREAD_HOURS, default=DEFAULT_SPREAD_HOURS
                    ): BooleanSelector(),
                    vol.Optional(
                        CONF_FILL_ONLY, default=DEFAULT_FILL_ONLY
                    ): BooleanSelector(),
                    vol.Optional(
                        CONF_RESET_FIRST, default=DEFAULT_RESET_FIRST
                    ): BooleanSelector(),
                }
            ),
            description_placeholders=_retention_placeholders(self.hass),
        )

    # -- reconfigure ----------------------------------------------------------
    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        # Only fields touched by this flow belong in _collected; _merged reads
        # the current entry data underneath, so a parallel options change for
        # labels or crop is not overwritten with the stale start snapshot.
        self._collected = {}
        return await self.async_step_user()

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: ConfigEntry,
    ) -> SpotOfShadeOptionsFlow:
        return SpotOfShadeOptionsFlow()


class SpotOfShadeOptionsFlow(OptionsFlow):
    """Settings panel actions: import and export."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if self._loaded_runtime is None:
            return self.async_abort(
                reason="entry_not_loaded",
                description_placeholders=_with_name(self.config_entry.title),
            )
        return self.async_show_menu(
            step_id="init",
            menu_options=[
                "image",
                "import_history",
                "import_csv",
                "export_csv",
                "export_horizon",
                "reset",
            ],
            description_placeholders=_with_name(self.config_entry.title),
        )

    async def async_step_image(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """How the picture is drawn: labels, and what part of the grid it shows."""
        if self._loaded_runtime is None:
            return self.async_abort(
                reason="entry_not_loaded",
                description_placeholders=_with_name(self.config_entry.title),
            )
        entry = self.config_entry
        runtime = self._runtime
        labels = str(entry.data.get(CONF_LABELS, DEFAULT_LABELS))
        if labels not in (LABELS_NONE, LABELS_DEGREES, LABELS_BEARINGS):
            labels = DEFAULT_LABELS
        crop = str(entry.data.get(CONF_CROP, DEFAULT_CROP))
        if crop not in (CROP_AUTO, CROP_OFF, CROP_MANUAL, CROP_SUN):
            crop = DEFAULT_CROP
        if user_input is not None:
            data = dict(entry.data)
            submitted = str(user_input.get(CONF_LABELS, labels))
            data[CONF_LABELS] = (
                submitted
                if submitted in (LABELS_NONE, LABELS_DEGREES, LABELS_BEARINGS)
                else labels
            )
            submitted_crop = str(user_input.get(CONF_CROP, crop))
            data[CONF_CROP] = (
                submitted_crop
                if submitted_crop in (CROP_AUTO, CROP_SUN, CROP_OFF, CROP_MANUAL)
                else crop
            )
            for key in (
                CONF_CROP_AZIMUTH_MIN,
                CONF_CROP_AZIMUTH_MAX,
                CONF_CROP_ELEVATION_MIN,
                CONF_CROP_ELEVATION_MAX,
            ):
                if key in user_input:
                    data[key] = _as_int(user_input[key], int(data.get(key, 0)))
            # an inverted elevation is not a crop, and silently showing the whole
            # height again reads as "the setting worked"
            elevation_min = _as_int(data.get(CONF_CROP_ELEVATION_MIN), 0)
            elevation_max = _as_int(data.get(CONF_CROP_ELEVATION_MAX), 0)
            if data[CONF_CROP] == CROP_MANUAL and elevation_min >= elevation_max:
                return self._image_form(
                    data[CONF_LABELS],
                    data[CONF_CROP],
                    (
                        data[CONF_CROP_AZIMUTH_MIN],
                        data[CONF_CROP_AZIMUTH_MAX],
                        data[CONF_CROP_ELEVATION_MIN],
                        data[CONF_CROP_ELEVATION_MAX],
                    ),
                    runtime,
                    errors={"base": "crop_range"},
                )
            if data != entry.data:
                # a setting in entry.data, like every other one: the update
                # listener reloads the entry and the renderer picks it up
                self.hass.config_entries.async_update_entry(entry, data=data)
            return self.async_create_entry(title="", data=dict(entry.options))
        degrees = _window_degrees(runtime.data.grid, runtime.window)
        return self._image_form(labels, crop, degrees, runtime)

    def _image_form(
        self,
        labels: str,
        crop: str,
        degrees: tuple[int, int, int, int],
        runtime: SpotOfShadeRuntime,
        errors: dict[str, str] | None = None,
    ) -> ConfigFlowResult:
        """The options form, also used to show a rejected submission."""
        view = view_for(runtime.data.grid, runtime.window)
        # "Current size" is the size of the saved image, not a preview of the
        # submitted labels - a rejected submission did not change either
        size = _image_size(
            view.columns, view.rows, runtime.config.image_scale, runtime.config.labels
        )
        return self.async_show_form(
            step_id="image",
            data_schema=vol.Schema(
                {
                    vol.Optional(CONF_LABELS, default=labels): SelectSelector(
                        SelectSelectorConfig(
                            options=[
                                LABELS_NONE,
                                LABELS_DEGREES,
                                LABELS_BEARINGS,
                            ],
                            translation_key="labels_mode",
                        )
                    ),
                    vol.Optional(CONF_CROP, default=crop): SelectSelector(
                        SelectSelectorConfig(
                            options=[CROP_AUTO, CROP_SUN, CROP_OFF, CROP_MANUAL],
                            translation_key="crop_mode",
                        )
                    ),
                    vol.Optional(
                        CONF_CROP_AZIMUTH_MIN, default=degrees[0]
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=0, max=359, step=1, unit_of_measurement="°",
                            mode=NumberSelectorMode.BOX,
                        )
                    ),
                    vol.Optional(
                        CONF_CROP_AZIMUTH_MAX, default=degrees[1]
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=1, max=360, step=1, unit_of_measurement="°",
                            mode=NumberSelectorMode.BOX,
                        )
                    ),
                    vol.Optional(
                        CONF_CROP_ELEVATION_MIN, default=degrees[2]
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=ELEVATION_MIN_ALLOWED, max=ELEVATION_TOP - 1, step=1,
                            unit_of_measurement="°", mode=NumberSelectorMode.BOX,
                        )
                    ),
                    vol.Optional(
                        CONF_CROP_ELEVATION_MAX, default=degrees[3]
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=ELEVATION_MIN_ALLOWED + 1, max=ELEVATION_TOP, step=1,
                            unit_of_measurement="°", mode=NumberSelectorMode.BOX,
                        )
                    ),
                }
            ),
            errors=errors,
            description_placeholders=_with_name(
                self.config_entry.title,
                size=f"{size[0]}×{size[1]}",
                bearings=", ".join(font.bearings(self.hass.config.language)),
            ),
        )

    @property
    def _loaded_runtime(self) -> SpotOfShadeRuntime | None:
        if self.config_entry.state is not ConfigEntryState.LOADED:
            return None
        return getattr(self.config_entry, "runtime_data", None)

    @property
    def _runtime(self) -> SpotOfShadeRuntime:
        runtime = self._loaded_runtime
        if runtime is None:  # pragma: no cover - guarded by async_step_init
            raise BackfillError("entry_not_loaded")
        return runtime

    async def async_step_import_history(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        runtime = self._loaded_runtime
        if runtime is None:
            return self.async_abort(
                reason="entry_not_loaded",
                description_placeholders=_with_name(self.config_entry.title),
            )
        errors: dict[str, str] = {}
        if user_input is not None:
            start = _iso_date(user_input.get(CONF_START))
            parsed = dt_util.parse_date(start) if start else None
            if parsed is None:
                errors["base"] = "invalid_start"
                start_day = dt_util.now().date()
            else:
                start_day = parsed
            try:
                if errors:
                    raise BackfillError("invalid_start")
                await runtime.start_import_history(
                    dt_util.start_of_local_day(start_day),
                    include_lts=bool(
                        user_input.get(CONF_INCLUDE_LTS, DEFAULT_INCLUDE_LTS)
                    ),
                    spread_hours=bool(
                        user_input.get(CONF_SPREAD_HOURS, DEFAULT_SPREAD_HOURS)
                    ),
                    fill_only=bool(
                        user_input.get(CONF_FILL_ONLY, DEFAULT_FILL_ONLY)
                    ),
                    reset_first=bool(
                        user_input.get(CONF_RESET_FIRST, DEFAULT_RESET_FIRST)
                    ),
                )
            except BackfillError as err:
                if err.translation_key == "entry_not_loaded":
                    # the entry went away while the unit was resolved; a form
                    # error cannot help and re-reading the runtime would raise
                    return self.async_abort(
                        reason="entry_not_loaded",
                        description_placeholders=_with_name(self.config_entry.title),
                    )
                errors["base"] = err.translation_key
            else:
                return self.async_abort(
                    reason="import_started",
                    description_placeholders=_with_name(self.config_entry.title),
                )
        last = runtime.data.stats.last_import
        placeholders = _retention_placeholders(self.hass)
        placeholders["last"] = _format_finished(last.finished if last else None)
        placeholders.update(_with_name(self.config_entry.title))
        return self.async_show_form(
            step_id="import_history",
            data_schema=vol.Schema(
                {
                    vol.Optional(CONF_START, default=_one_year_ago()): DateSelector(),
                    vol.Optional(
                        CONF_INCLUDE_LTS, default=DEFAULT_INCLUDE_LTS
                    ): BooleanSelector(),
                    vol.Optional(
                        CONF_SPREAD_HOURS, default=DEFAULT_SPREAD_HOURS
                    ): BooleanSelector(),
                    vol.Optional(
                        CONF_FILL_ONLY, default=DEFAULT_FILL_ONLY
                    ): BooleanSelector(),
                    vol.Optional(
                        CONF_RESET_FIRST, default=DEFAULT_RESET_FIRST
                    ): BooleanSelector(),
                }
            ),
            errors=errors,
            description_placeholders=placeholders,
        )

    async def async_step_import_csv(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        runtime = self._loaded_runtime
        if runtime is None:
            return self.async_abort(
                reason="entry_not_loaded",
                description_placeholders=_with_name(self.config_entry.title),
            )
        errors: dict[str, str] = {}
        stored: Path | None = None
        if user_input is not None:
            upload_id = user_input.get(CONF_FILE)
            if not isinstance(upload_id, str):
                errors["base"] = "csv_failed"
            else:
                try:
                    copy_job = self.hass.async_add_executor_job(
                        store_uploaded_file, self.hass, upload_id
                    )
                    try:
                        stored = await asyncio.shield(copy_job)
                    except asyncio.CancelledError:
                        # The executor copy keeps running after our await is
                        # cancelled; arrange for its result to be removed too.
                        copy_job.add_done_callback(self._cleanup_cancelled_copy)
                        raise
                    await runtime.start_import_csv(
                        stored,
                        cleanup=True,
                        reset_first=bool(
                            user_input.get(CONF_RESET_FIRST, DEFAULT_RESET_FIRST)
                        ),
                        spread_gaps=bool(user_input.get(CONF_SPREAD_GAPS, False)),
                        fill_only=bool(
                            user_input.get(CONF_FILL_ONLY, DEFAULT_FILL_ONLY)
                        ),
                    )
                except BackfillError as err:
                    if stored is not None:
                        await runtime.async_discard_file(stored)
                    if err.translation_key == "entry_not_loaded":
                        return self.async_abort(
                            reason="entry_not_loaded",
                            description_placeholders=_with_name(self.config_entry.title),
                        )
                    errors["base"] = err.translation_key
                except (OSError, ValueError):
                    # the copy itself failed; a stat error in start_import_csv is
                    # a BackfillError now, so `stored` is normally None here
                    if stored is not None:
                        await runtime.async_discard_file(stored)
                    _LOGGER.exception("Reading the uploaded CSV failed")
                    errors["base"] = "csv_failed"
                except BaseException:
                    # a cancellation or unexpected error after the copy must not
                    # leave the temporary upload behind
                    if stored is not None:
                        await runtime.async_discard_file(stored)
                    raise
                else:
                    return self.async_abort(
                        reason="csv_import_started",
                        description_placeholders=_with_name(self.config_entry.title),
                    )
        return self.async_show_form(
            step_id="import_csv",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_FILE): FileSelector(
                        FileSelectorConfig(accept=".csv,text/csv")
                    ),
                    vol.Optional(
                        CONF_SPREAD_GAPS, default=False
                    ): BooleanSelector(),
                    vol.Optional(
                        CONF_FILL_ONLY, default=DEFAULT_FILL_ONLY
                    ): BooleanSelector(),
                    vol.Optional(
                        CONF_RESET_FIRST, default=DEFAULT_RESET_FIRST
                    ): BooleanSelector(),
                }
            ),
            errors=errors,
            description_placeholders=_with_name(self.config_entry.title),
        )

    def _cleanup_cancelled_copy(self, future: Any) -> None:
        """Remove an upload copy whose waiting flow task was cancelled."""
        if future.cancelled():
            return
        try:
            path = future.result()
        except Exception:
            return
        if isinstance(path, Path):
            self.hass.async_add_executor_job(_unlink_uploaded_copy, path)

    async def async_step_export_csv(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        runtime = self._loaded_runtime
        if runtime is None:
            return self.async_abort(
                reason="entry_not_loaded",
                description_placeholders=_with_name(self.config_entry.title),
            )
        try:
            filename, url = await runtime.async_export_csv()
        except BackfillError as err:
            if err.translation_key == "entry_not_loaded":
                return self.async_abort(
                    reason="entry_not_loaded",
                    description_placeholders=_with_name(self.config_entry.title),
                )
            raise
        return self.async_abort(
            reason="csv_exported",
            description_placeholders=_with_name(
                self.config_entry.title,
                download=download_link(self.hass, filename, url),
            ),
        )

    async def async_step_export_horizon(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Offer the production-onset curve as a download.

        The two thresholds are the same ones the action takes; the sliders show
        their limits, and the handler checks them again for direct submissions.
        """
        runtime = self._loaded_runtime
        if runtime is None:
            return self.async_abort(
                reason="entry_not_loaded",
                description_placeholders=_with_name(self.config_entry.title),
            )
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                share = float(
                    user_input.get(CONF_BAND_SHARE, horizon.THRESHOLD_SHARE * 100)
                )
                peak = float(
                    user_input.get(CONF_PEAK_FLOOR, horizon.PEAK_SHARE * 100)
                )
                if not (0.5 <= share <= 50 and 0 <= peak <= 30):
                    raise ValueError("thresholds outside the slider ranges")
                summary, filename, url = await runtime.async_export_horizon(
                    share=share / 100, peak=peak / 100
                )
            except (TypeError, ValueError):
                # outside the slider ranges or not a number, submitted directly
                errors["base"] = "threshold_range"
            except BackfillError as err:
                if err.translation_key == "entry_not_loaded":
                    return self.async_abort(
                        reason="entry_not_loaded",
                        description_placeholders=_with_name(
                            self.config_entry.title
                        ),
                    )
                errors["base"] = err.translation_key
            else:
                return self.async_abort(
                    reason="horizon_exported",
                    description_placeholders=_with_name(
                        self.config_entry.title,
                        measured=str(summary["measured_sections"]),
                        empty=str(summary["empty_sections"]),
                        thin=str(summary["thin_sections"]),
                        download=download_link(self.hass, filename, url),
                    ),
                )
        return self.async_show_form(
            step_id="export_horizon",
            data_schema=vol.Schema(
                {
                    vol.Optional(
                        CONF_BAND_SHARE,
                        default=horizon.THRESHOLD_SHARE * 100,
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=0.5,
                            max=50,
                            step=0.5,
                            unit_of_measurement="%",
                            mode=NumberSelectorMode.SLIDER,
                        )
                    ),
                    vol.Optional(
                        CONF_PEAK_FLOOR,
                        default=horizon.PEAK_SHARE * 100,
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=0,
                            max=30,
                            step=0.5,
                            unit_of_measurement="%",
                            mode=NumberSelectorMode.SLIDER,
                        )
                    ),
                }
            ),
            errors=errors,
            description_placeholders=_with_name(self.config_entry.title),
        )

    async def async_step_reset(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if self._loaded_runtime is None:
            return self.async_abort(
                reason="entry_not_loaded",
                description_placeholders=_with_name(self.config_entry.title),
            )
        errors: dict[str, str] = {}
        if user_input is not None:
            if not user_input.get(CONF_CONFIRM):
                return self.async_abort(
                    reason="reset_cancelled",
                    description_placeholders=_with_name(self.config_entry.title),
                )
            try:
                changed = self._runtime.reset()
            except BackfillError as err:
                errors["base"] = err.translation_key
            else:
                return self.async_abort(
                    reason="data_reset" if changed else "reset_empty",
                    description_placeholders=_with_name(self.config_entry.title),
                )
        filled = self._runtime.data.heatmap.filled_cells
        return self.async_show_form(
            step_id="reset",
            data_schema=vol.Schema(
                {vol.Optional(CONF_CONFIRM, default=False): BooleanSelector()}
            ),
            errors=errors,
            description_placeholders=_with_name(
                self.config_entry.title, filled=str(filled)
            ),
        )
