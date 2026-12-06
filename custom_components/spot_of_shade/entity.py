"""Entity plumbing shared by the platforms."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo

from .const import DOMAIN, MANUFACTURER


def unique_id(entry_id: str, suffix: str) -> str:
    """Stable unique id of one entity of a config entry."""
    return f"{entry_id}_{suffix}"


def device_info(entry_id: str, name: str) -> DeviceInfo:
    """Every entity of an entry lives on the same device."""
    return DeviceInfo(
        identifiers={(DOMAIN, entry_id)},
        name=name,
        manufacturer=MANUFACTURER,
        model="PV heatmap",
        # the entry groups a PV system, not hardware; Home Assistant lists and
        # filters it as a service then, which is the word the dialog already uses
        entry_type=DeviceEntryType.SERVICE,
    )
