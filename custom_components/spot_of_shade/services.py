"""The service surface of the integration.

Everything an automation or a script can trigger lives here: the five actions,
their schemas and the translation of an import error into a service error.  The
lifecycle in ``__init__.py`` only registers this module once per domain.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import probatio as vol
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.service import async_register_admin_service
from homeassistant.util import dt as dt_util

from . import horizon
from .backfill import parse_start
from .const import (
    ATTR_ENTRY_ID,
    CONF_BAND_SHARE,
    CONF_COMPARE,
    CONF_CONFIRM,
    CONF_FILL_ONLY,
    CONF_INCLUDE_LTS,
    CONF_PATH,
    CONF_PEAK_FLOOR,
    CONF_RESET_FIRST,
    CONF_SPREAD_GAPS,
    CONF_SPREAD_HOURS,
    CONF_START,
    DEFAULT_FILL_ONLY,
    DOMAIN,
    SERVICE_EXPORT_CSV,
    SERVICE_EXPORT_HORIZON,
    SERVICE_IMPORT_CSV,
    SERVICE_IMPORT_HISTORY,
    SERVICE_RESET,
)
from .errors import BackfillError
from .http import absolute_url
from .runtime import SpotOfShadeRuntime

SERVICE_SCHEMA_IMPORT_HISTORY = vol.Schema(
    {
        vol.Required(ATTR_ENTRY_ID): cv.string,
        vol.Required(CONF_START): vol.Any(cv.date, cv.datetime, cv.string),
        vol.Optional(CONF_INCLUDE_LTS, default=True): cv.boolean,
        vol.Optional(CONF_SPREAD_HOURS, default=True): cv.boolean,
        vol.Optional(CONF_FILL_ONLY, default=DEFAULT_FILL_ONLY): cv.boolean,
        vol.Optional(CONF_RESET_FIRST, default=False): cv.boolean,
    }
)
SERVICE_SCHEMA_IMPORT_CSV = vol.Schema(
    {
        vol.Required(ATTR_ENTRY_ID): cv.string,
        vol.Required(CONF_PATH): cv.string,
        vol.Optional(CONF_SPREAD_GAPS, default=False): cv.boolean,
        vol.Optional(CONF_FILL_ONLY, default=DEFAULT_FILL_ONLY): cv.boolean,
        vol.Optional(CONF_RESET_FIRST, default=False): cv.boolean,
    }
)
SERVICE_SCHEMA_ENTRY = vol.Schema({vol.Required(ATTR_ENTRY_ID): cv.string})
SERVICE_SCHEMA_EXPORT_CSV = vol.Schema(
    {
        vol.Required(ATTR_ENTRY_ID): cv.string,
        vol.Optional(CONF_PATH): cv.string,
    }
)
SERVICE_SCHEMA_HORIZON = vol.Schema(
    {
        vol.Required(ATTR_ENTRY_ID): cv.string,
        vol.Optional(CONF_COMPARE): cv.string,
        vol.Optional(CONF_PATH): cv.string,
        # the schema injects the default before the handler sees the call, so
        # this number has to be the real one - a fallback in the handler below
        # never runs
        vol.Optional(CONF_BAND_SHARE, default=horizon.THRESHOLD_SHARE * 100): vol.All(
            vol.Coerce(float), vol.Range(min=0.5, max=50)
        ),
        # 30 % was measured to empty a real bucket here (the western gap under the
        # trees), so the schema stops where the global floor starts eating light
        # that is genuinely produced
        vol.Optional(CONF_PEAK_FLOOR, default=horizon.PEAK_SHARE * 100): vol.All(
            vol.Coerce(float), vol.Range(min=0, max=30)
        ),
    }
)
SERVICE_SCHEMA_RESET = vol.Schema(
    {
        vol.Required(ATTR_ENTRY_ID): cv.string,
        vol.Required(CONF_CONFIRM, default=False): cv.boolean,
    }
)


def _config_path(hass: HomeAssistant, value: str | None) -> Path | None:
    """Resolve an optional user supplied path, kept inside the config folder."""
    if not value:
        return None
    return _checked_path(hass, value)


def _checked_path(hass: HomeAssistant, value: str) -> Path:
    """Resolve a user supplied path, kept inside the config folder."""
    candidate = Path(hass.config.path(value)).resolve()
    config_dir = Path(hass.config.config_dir).resolve()
    if not candidate.is_relative_to(config_dir):
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="path_outside_config",
            translation_placeholders={"path": str(candidate)},
        )
    if candidate.is_dir():
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="path_is_directory",
            translation_placeholders={"path": str(candidate)},
        )
    return candidate


def _horizon_paths(
    hass: HomeAssistant, compare: str | None, destination: str | None
) -> tuple[Path | None, Path | None]:
    """Both optional horizon paths, resolved off the event loop."""
    return _config_path(hass, compare), _config_path(hass, destination)


def _file_error() -> ServiceValidationError:
    """A write failure with a message the user can act on, not a traceback."""
    return ServiceValidationError(
        translation_domain=DOMAIN,
        translation_key="export_failed",
    )


def _service_error(err: BackfillError) -> ServiceValidationError:
    """Turn an import error into a translated service error."""
    return ServiceValidationError(
        translation_domain=DOMAIN,
        translation_key=err.translation_key,
        translation_placeholders=err.placeholders,
    )


def _runtime_from_call(hass: HomeAssistant, call: ServiceCall) -> SpotOfShadeRuntime:
    """The runtime of the entry a service call names, or a translated error."""
    entry_id = call.data[ATTR_ENTRY_ID]
    entry = hass.config_entries.async_get_entry(entry_id)
    if entry is None or entry.domain != DOMAIN:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="unknown_entry",
            translation_placeholders={"entry_id": entry_id},
        )
    # runtime_data is assigned before the entry finishes setup and survives a
    # failed setup, so it alone does not say the runtime is usable
    runtime: SpotOfShadeRuntime | None = (
        getattr(entry, "runtime_data", None)
        if entry.state is ConfigEntryState.LOADED
        else None
    )
    if runtime is None:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="entry_not_loaded",
            translation_placeholders={"entry_id": entry_id},
        )
    return runtime


def _start_from_call(call: ServiceCall, time_zone: Any) -> Any:
    """Parse the mandatory start date of an import, as a service error."""
    try:
        return parse_start(call.data.get(CONF_START), time_zone)
    except ValueError as err:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="invalid_start"
        ) from err


async def _import_history(hass: HomeAssistant, call: ServiceCall) -> None:
    runtime = _runtime_from_call(hass, call)
    start = _start_from_call(call, dt_util.get_time_zone(hass.config.time_zone))
    try:
        await runtime.start_import_history(
            start,
            include_lts=bool(call.data.get(CONF_INCLUDE_LTS, True)),
            spread_hours=bool(call.data.get(CONF_SPREAD_HOURS, True)),
            fill_only=bool(call.data.get(CONF_FILL_ONLY, DEFAULT_FILL_ONLY)),
            reset_first=bool(call.data.get(CONF_RESET_FIRST, False)),
        )
    except BackfillError as err:
        raise _service_error(err) from err


async def _import_csv(hass: HomeAssistant, call: ServiceCall) -> None:
    runtime = _runtime_from_call(hass, call)
    # resolve() looks at the filesystem; the checks stay the same, just off the loop
    path = await hass.async_add_executor_job(
        _checked_path, hass, call.data[CONF_PATH]
    )
    try:
        await runtime.start_import_csv(
            path,
            reset_first=bool(call.data.get(CONF_RESET_FIRST, False)),
            spread_gaps=bool(call.data.get(CONF_SPREAD_GAPS, False)),
            fill_only=bool(call.data.get(CONF_FILL_ONLY, DEFAULT_FILL_ONLY)),
        )
    except BackfillError as err:
        raise _service_error(err) from err


async def _export_csv(hass: HomeAssistant, call: ServiceCall) -> ServiceResponse:
    runtime = _runtime_from_call(hass, call)
    destination = await hass.async_add_executor_job(
        _config_path, hass, call.data.get(CONF_PATH)
    )
    try:
        path, url = await runtime.async_export_csv(destination)
    except OSError as err:
        raise _file_error() from err
    return {"path": path, "url": absolute_url(hass, url)}


async def _export_horizon(
    hass: HomeAssistant, call: ServiceCall
) -> ServiceResponse:
    runtime = _runtime_from_call(hass, call)
    compare, destination = await hass.async_add_executor_job(
        _horizon_paths,
        hass,
        call.data.get(CONF_COMPARE),
        call.data.get(CONF_PATH),
    )
    share = call.data[CONF_BAND_SHARE] / 100
    peak = call.data[CONF_PEAK_FLOOR] / 100
    try:
        summary = await runtime.async_export_horizon(
            compare, destination=destination, share=share, peak=peak
        )
    except BackfillError as err:
        raise _service_error(err) from err
    except OSError as err:
        raise _file_error() from err
    summary["url"] = absolute_url(hass, str(summary["url"]))
    return summary


async def _reset(hass: HomeAssistant, call: ServiceCall) -> None:
    runtime = _runtime_from_call(hass, call)
    if not call.data.get(CONF_CONFIRM):
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="confirm_required",
        )
    try:
        runtime.reset()
    except BackfillError as err:
        raise _service_error(err) from err


@callback
def async_register_services(hass: HomeAssistant) -> None:
    """Register the services once per Home Assistant instance."""
    if hass.services.has_service(DOMAIN, SERVICE_IMPORT_HISTORY):
        return

    # Home Assistant hands a handler the call only, so each one closes over hass
    async def import_history(call: ServiceCall) -> None:
        await _import_history(hass, call)

    async def import_csv(call: ServiceCall) -> None:
        await _import_csv(hass, call)

    async def export_csv(call: ServiceCall) -> ServiceResponse:
        return await _export_csv(hass, call)

    async def export_horizon(call: ServiceCall) -> ServiceResponse:
        return await _export_horizon(hass, call)

    async def reset(call: ServiceCall) -> None:
        await _reset(hass, call)

    # admin-only like reset: reset_first can erase the same data
    async_register_admin_service(
        hass,
        DOMAIN,
        SERVICE_IMPORT_HISTORY,
        import_history,
        schema=SERVICE_SCHEMA_IMPORT_HISTORY,
    )
    # admin-only as well: reset_first can erase the same data as reset
    async_register_admin_service(
        hass,
        DOMAIN,
        SERVICE_IMPORT_CSV,
        import_csv,
        schema=SERVICE_SCHEMA_IMPORT_CSV,
    )
    # admin-only since it can name the file it writes: inside the config folder
    # that is everything from secrets.yaml to another integration's code
    async_register_admin_service(
        hass,
        DOMAIN,
        SERVICE_EXPORT_CSV,
        export_csv,
        schema=SERVICE_SCHEMA_EXPORT_CSV,
        supports_response=SupportsResponse.OPTIONAL,
    )
    # admin-only: the caller names the file it writes, and inside the config
    # folder that is everything from secrets.yaml to another integration's code
    async_register_admin_service(
        hass,
        DOMAIN,
        SERVICE_EXPORT_HORIZON,
        export_horizon,
        schema=SERVICE_SCHEMA_HORIZON,
        supports_response=SupportsResponse.OPTIONAL,
    )
    async_register_admin_service(
        hass, DOMAIN, SERVICE_RESET, reset, schema=SERVICE_SCHEMA_RESET
    )
