"""The WattMap integration: heatmap of PV power over sun position."""

from __future__ import annotations

import logging
from datetime import date, datetime, time
from pathlib import Path
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.service import async_register_admin_service
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration
from homeassistant.util import dt as dt_util

from .analysis import build_sun_positioner
from .backfill import BackfillError
from .const import (
    ATTR_ENTRY_ID,
    CONF_CONFIRM,
    CONF_INCLUDE_LTS,
    CONF_INITIAL_IMPORT,
    CONF_PATH,
    CONF_RESET_FIRST,
    CONF_SPREAD_HOURS,
    CONF_START,
    DOMAIN,
    SERVICE_EXPORT_CSV,
    SERVICE_IMPORT_CSV,
    SERVICE_IMPORT_HISTORY,
    SERVICE_RESET,
)
from .http import WattMapExportView
from .model import WattMapConfig
from .runtime import WattMapRuntime

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.IMAGE, Platform.SENSOR]

type WattMapConfigEntry = ConfigEntry[WattMapRuntime]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up the integration (services and view are registered per entry)."""
    hass.data.setdefault(DOMAIN, {})
    return True


@callback
def _async_register_view(hass: HomeAssistant) -> None:
    if hass.data.get(f"{DOMAIN}_export_view"):
        return
    hass.http.register_view(WattMapExportView(hass))
    hass.data[f"{DOMAIN}_export_view"] = True


async def async_setup_entry(
    hass: HomeAssistant, entry: WattMapConfigEntry
) -> bool:
    """Set up one PV system."""
    try:
        config = WattMapConfig.from_dict(entry.data)
    except (KeyError, TypeError, ValueError) as err:
        _LOGGER.error("Invalid WattMap configuration: %s", err)
        return False

    runtime = WattMapRuntime(
        hass, entry, config, build_sun_positioner(hass, config)
    )
    try:
        integration = await async_get_integration(hass, DOMAIN)
        runtime.version = integration.version or "unknown"
    except Exception:  # noqa: BLE001 - the version is informational only
        _LOGGER.debug("Could not read the WattMap version", exc_info=True)
    entry.runtime_data = runtime
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = runtime
    await runtime.async_setup()

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    _async_register_services(hass)
    _async_register_view(hass)

    pending = entry.data.get(CONF_INITIAL_IMPORT)
    if isinstance(pending, dict):
        await _async_start_pending_import(hass, entry, pending)
    return True


async def async_unload_entry(
    hass: HomeAssistant, entry: WattMapConfigEntry
) -> bool:
    """Unload one PV system."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        runtime = entry.runtime_data
        await runtime.async_unload()
        hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
    return unloaded


async def async_remove_entry(
    hass: HomeAssistant, entry: WattMapConfigEntry
) -> None:
    """Delete the stored heatmap together with the entry."""
    runtime = getattr(entry, "runtime_data", None)
    path = Path(hass.config.path(".storage", f"{DOMAIN}.{entry.entry_id}"))

    def _remove() -> None:
        path.unlink(missing_ok=True)

    if runtime is not None:
        runtime.removing = True
        await runtime.data.async_remove_store()
    await hass.async_add_executor_job(_remove)


async def _async_start_pending_import(
    hass: HomeAssistant, entry: WattMapConfigEntry, pending: dict[str, Any]
) -> None:
    """Run the history import requested during the initial setup."""
    runtime = entry.runtime_data
    try:
        start = _parse_start(pending.get(CONF_START))
    except ValueError as err:
        _LOGGER.warning("Ignoring invalid initial import: %s", err)
        start = None
    # Clear the marker first: the update listener ignores writes that do not
    # change the configuration, so this does not reload the entry.
    data = {
        key: value
        for key, value in entry.data.items()
        if key != CONF_INITIAL_IMPORT
    }
    hass.config_entries.async_update_entry(entry, data=data)
    if start is None:
        return
    try:
        await runtime.start_import_history(
            start,
            include_lts=bool(pending.get(CONF_INCLUDE_LTS, True)),
            spread_hours=bool(pending.get(CONF_SPREAD_HOURS, True)),
            reset_first=bool(pending.get(CONF_RESET_FIRST, False)),
        )
    except BackfillError as err:
        _LOGGER.warning("Initial import did not start: %s", err.translation_key)


async def _async_update_listener(
    hass: HomeAssistant, entry: WattMapConfigEntry
) -> None:
    """Reload when the configuration changed, not for bookkeeping writes."""
    runtime = entry.runtime_data
    try:
        config = WattMapConfig.from_dict(entry.data)
    except (KeyError, TypeError, ValueError):
        config = None
    if runtime is not None and config is not None and config == runtime.config:
        return
    await hass.config_entries.async_reload(entry.entry_id)


# --- services ---------------------------------------------------------------
SERVICE_SCHEMA_IMPORT_HISTORY = vol.Schema(
    {
        vol.Required(ATTR_ENTRY_ID): cv.string,
        vol.Required(CONF_START): vol.Any(cv.date, cv.datetime, cv.string),
        vol.Optional(CONF_INCLUDE_LTS, default=True): cv.boolean,
        vol.Optional(CONF_SPREAD_HOURS, default=True): cv.boolean,
        vol.Optional(CONF_RESET_FIRST, default=False): cv.boolean,
    }
)
SERVICE_SCHEMA_IMPORT_CSV = vol.Schema(
    {
        vol.Required(ATTR_ENTRY_ID): cv.string,
        vol.Required(CONF_PATH): cv.string,
        vol.Optional(CONF_RESET_FIRST, default=False): cv.boolean,
    }
)
SERVICE_SCHEMA_ENTRY = vol.Schema({vol.Required(ATTR_ENTRY_ID): cv.string})
SERVICE_SCHEMA_RESET = vol.Schema(
    {
        vol.Required(ATTR_ENTRY_ID): cv.string,
        vol.Required(CONF_CONFIRM, default=False): cv.boolean,
    }
)


def _service_error(err: BackfillError) -> ServiceValidationError:
    """Turn an import error into a translated service error."""
    return ServiceValidationError(
        translation_domain=DOMAIN,
        translation_key=err.translation_key,
        translation_placeholders=err.placeholders,
    )


def _parse_start(value: Any) -> datetime:
    """Turn a date, datetime or ISO string into an aware datetime."""
    if value is None:
        raise ValueError("no start date given")
    if isinstance(value, datetime):
        return dt_util.as_utc(value)
    if isinstance(value, date):
        return dt_util.as_utc(datetime.combine(value, time.min))
    if isinstance(value, str):
        parsed = dt_util.parse_datetime(value)
        if parsed is not None:
            return dt_util.as_utc(parsed)
        parsed_date = dt_util.parse_date(value)
        if parsed_date is not None:
            return dt_util.as_utc(datetime.combine(parsed_date, time.min))
    raise ValueError(f"cannot parse start {value!r}")


def _runtime_from_call(hass: HomeAssistant, call: ServiceCall) -> WattMapRuntime:
    entry_id = call.data[ATTR_ENTRY_ID]
    entry = hass.config_entries.async_get_entry(entry_id)
    if entry is None or entry.domain != DOMAIN:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="unknown_entry",
            translation_placeholders={"entry_id": entry_id},
        )
    runtime: WattMapRuntime | None = getattr(entry, "runtime_data", None)
    if runtime is None:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="entry_not_loaded",
            translation_placeholders={"entry_id": entry_id},
        )
    return runtime


@callback
def _async_register_services(hass: HomeAssistant) -> None:
    if hass.services.has_service(DOMAIN, SERVICE_IMPORT_HISTORY):
        return

    async def _import_history(call: ServiceCall) -> None:
        runtime = _runtime_from_call(hass, call)
        try:
            start = _parse_start(call.data.get(CONF_START))
        except ValueError as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="invalid_start"
            ) from err
        try:
            await runtime.start_import_history(
                start,
                include_lts=bool(call.data.get(CONF_INCLUDE_LTS, True)),
                spread_hours=bool(call.data.get(CONF_SPREAD_HOURS, True)),
                reset_first=bool(call.data.get(CONF_RESET_FIRST, False)),
            )
        except BackfillError as err:
            raise _service_error(err) from err

    async def _import_csv(call: ServiceCall) -> None:
        runtime = _runtime_from_call(hass, call)
        path = Path(hass.config.path(call.data[CONF_PATH])).resolve()
        config_dir = Path(hass.config.config_dir).resolve()
        if not path.is_relative_to(config_dir):
            # the path comes from a service call; keep it inside the config folder
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="path_outside_config",
                translation_placeholders={"path": str(path)},
            )
        try:
            runtime.start_import_csv(
                path, reset_first=bool(call.data.get(CONF_RESET_FIRST, False))
            )
        except BackfillError as err:
            raise _service_error(err) from err

    async def _export_csv(call: ServiceCall) -> ServiceResponse:
        runtime = _runtime_from_call(hass, call)
        path, url = await runtime.async_export_csv()
        return {"path": path, "url": url}

    async def _reset(call: ServiceCall) -> None:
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

    # admin-only like reset: reset_first can erase the same data
    async_register_admin_service(
        hass,
        DOMAIN,
        SERVICE_IMPORT_HISTORY,
        _import_history,
        schema=SERVICE_SCHEMA_IMPORT_HISTORY,
    )
    # admin-only as well: reset_first can erase the same data as reset
    async_register_admin_service(
        hass,
        DOMAIN,
        SERVICE_IMPORT_CSV,
        _import_csv,
        schema=SERVICE_SCHEMA_IMPORT_CSV,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_EXPORT_CSV,
        _export_csv,
        schema=SERVICE_SCHEMA_ENTRY,
        supports_response=True,
    )
    async_register_admin_service(
        hass, DOMAIN, SERVICE_RESET, _reset, schema=SERVICE_SCHEMA_RESET
    )
