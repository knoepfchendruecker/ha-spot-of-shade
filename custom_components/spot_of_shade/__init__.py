"""The Spot of Shade integration: heatmap of PV power over sun position.

This module owns the lifecycle of a config entry (setup, unload, remove, the
reload trigger).  What a user can *call* lives in ``services.py``, the sampling
in ``runtime.py``, the import pipeline in ``backfill.py``.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from homeassistant.components.frontend import (
    DATA_EXTRA_MODULE_URL,
    add_extra_js_url,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration
from homeassistant.util import dt as dt_util

from .analysis import build_sun_positioner
from .backfill import parse_start
from .const import (
    CONF_FILL_ONLY,
    CONF_INCLUDE_LTS,
    CONF_INITIAL_IMPORT,
    CONF_LOCATION,
    CONF_RESET_FIRST,
    CONF_SPREAD_HOURS,
    CONF_START,
    DEFAULT_FILL_ONLY,
    DOMAIN,
)
from .errors import BackfillError
from .http import CARD_URL, SpotOfShadeCardView, SpotOfShadeExportView
from .model import SpotOfShadeConfig
from .runtime import SpotOfShadeRuntime
from .services import async_register_services
from .ws import async_register_card_api

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.IMAGE, Platform.SENSOR]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type SpotOfShadeConfigEntry = ConfigEntry[SpotOfShadeRuntime]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up the integration: view and services exist once per domain.

    The services are registered here, not per entry, so a call is answered even
    while no entry is loaded; every handler validates the entry it is given.
    """
    hass.http.register_view(SpotOfShadeExportView(hass))
    hass.http.register_view(SpotOfShadeCardView())
    if DATA_EXTRA_MODULE_URL in hass.data:
        add_extra_js_url(hass, CARD_URL)
    else:
        _LOGGER.debug("Frontend extra module manager unavailable; card not registered")
    async_register_services(hass)
    async_register_card_api(hass)
    return True


async def async_setup_entry(
    hass: HomeAssistant, entry: SpotOfShadeConfigEntry
) -> bool:
    """Set up one PV system."""
    location = entry.data.get(CONF_LOCATION)
    if (
        not isinstance(location, Mapping)
        or location.get("latitude") is None
        or location.get("longitude") is None
    ):
        raise ConfigEntryError(
            translation_domain=DOMAIN,
            translation_key="location_missing",
        )
    try:
        config = SpotOfShadeConfig.from_dict(entry.data)
    except (KeyError, TypeError, ValueError, OverflowError) as err:
        raise ConfigEntryError(
            translation_domain=DOMAIN,
            translation_key="invalid_config",
            translation_placeholders={"error": str(err)},
        ) from err

    previous = getattr(entry, "runtime_data", None)
    if previous is not None:
        # A failed earlier setup may have left a runtime behind; stop it before
        # building the replacement so only one runtime ever runs per entry.
        await previous.async_unload()

    runtime = SpotOfShadeRuntime(
        hass, entry, config, build_sun_positioner(hass, config)
    )
    try:
        integration = await async_get_integration(hass, DOMAIN)
        runtime.version = integration.version or "unknown"
    except Exception:
        _LOGGER.debug("Could not read the Spot of Shade version", exc_info=True)
    entry.runtime_data = runtime
    platforms_forwarded = False
    try:
        await runtime.async_setup()
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
        platforms_forwarded = True
        entry.async_on_unload(entry.add_update_listener(_async_update_listener))

        pending = entry.data.get(CONF_INITIAL_IMPORT)
        if isinstance(pending, dict):
            await _async_start_pending_import(hass, entry, pending)
    except BaseException:
        await _async_abort_setup(hass, entry, runtime, platforms_forwarded)
        raise
    return True


async def _async_abort_setup(
    hass: HomeAssistant,
    entry: SpotOfShadeConfigEntry,
    runtime: SpotOfShadeRuntime,
    platforms_forwarded: bool,
) -> None:
    """Undo a partial setup so no runtime, listener or save survives it."""
    if platforms_forwarded:
        try:
            await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
        except Exception:
            _LOGGER.debug(
                "Could not unload platforms after a failed setup", exc_info=True
            )
    try:
        # An aborted setup must not write the store: it was not a loaded
        # integration yet and may leave the existing data untouched.
        await runtime.async_unload(save=False)
    except Exception:
        _LOGGER.exception("Could not stop the runtime after a failed setup")


async def async_unload_entry(
    hass: HomeAssistant, entry: SpotOfShadeConfigEntry
) -> bool:
    """Unload one PV system."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.async_unload()
    return unloaded


async def async_remove_entry(
    hass: HomeAssistant, entry: SpotOfShadeConfigEntry
) -> None:
    """Delete the stored heatmap together with the entry."""
    runtime = getattr(entry, "runtime_data", None)
    path = Path(hass.config.path(".storage", f"{DOMAIN}.{entry.entry_id}"))

    def _remove() -> None:
        path.unlink(missing_ok=True)

    if runtime is not None:
        runtime.removing = True
        await runtime.async_unload()
        await runtime.data.async_remove_store()
    await hass.async_add_executor_job(_remove)


async def _async_start_pending_import(
    hass: HomeAssistant, entry: SpotOfShadeConfigEntry, pending: dict[str, Any]
) -> None:
    """Run the history import requested during the initial setup."""
    runtime = entry.runtime_data
    try:
        start = parse_start(
            pending.get(CONF_START), dt_util.get_time_zone(hass.config.time_zone)
        )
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
        await _async_notify_import_failure(hass, entry, "invalid_start")
        return
    try:
        await runtime.start_import_history(
            start,
            include_lts=bool(pending.get(CONF_INCLUDE_LTS, True)),
            spread_hours=bool(pending.get(CONF_SPREAD_HOURS, True)),
            fill_only=bool(pending.get(CONF_FILL_ONLY, DEFAULT_FILL_ONLY)),
            reset_first=bool(pending.get(CONF_RESET_FIRST, False)),
        )
    except BackfillError as err:
        _LOGGER.warning("Initial import did not start: %s", err.translation_key)
        await _async_notify_import_failure(
            hass, entry, err.translation_key, **err.placeholders
        )


async def _async_notify_import_failure(
    hass: HomeAssistant, entry: SpotOfShadeConfigEntry, key: str, **placeholders: Any
) -> None:
    """Tell the wizard user that the import they asked for never started."""
    from . import messages

    runtime = entry.runtime_data
    await runtime.imports.async_notify_user(
        "import_failed",
        name=entry.title,
        body=await messages.exception(hass, key, **placeholders),
    )


async def _async_update_listener(
    hass: HomeAssistant, entry: SpotOfShadeConfigEntry
) -> None:
    """Reload when the configuration changed, not for bookkeeping writes."""
    runtime = entry.runtime_data
    try:
        config = SpotOfShadeConfig.from_dict(entry.data)
    except (KeyError, TypeError, ValueError):
        config = None
    if runtime is not None and config is not None and config == runtime.config:
        return
    await hass.config_entries.async_reload(entry.entry_id)
