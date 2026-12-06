"""Texts that Home Assistant cannot translate for us.

Persistent notifications take a finished string, so the integration reads its own
``translations/<language>.json`` (the same files the frontend uses) and formats
the entry.  Reading a file is I/O and therefore runs in the executor; the parsed
document is cached per language, which makes every later access free.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, cast

from homeassistant.core import HomeAssistant

from .const import DOMAIN

FALLBACK_LANGUAGE = "en"
TRANSLATION_DIR = Path(__file__).parent / "translations"

_LOGGER = logging.getLogger(__name__)

# per Home Assistant instance, not per process: two instances in one test run
# must not share a translation cache
_DATA_KEY = f"{DOMAIN}_translations"


def _cache(hass: HomeAssistant) -> tuple[dict[str, dict[str, Any]], set[str]]:
    data = hass.data.setdefault(_DATA_KEY, {"cache": {}, "missing": set()})
    return (
        cast("dict[str, dict[str, Any]]", data["cache"]),
        cast("set[str]", data["missing"]),
    )


#: a file that does not exist, distinct from a file that contains JSON null
_MISSING = object()


def _load_file(path: Path) -> dict[str, Any] | object:
    """Read one translation file; ``_MISSING`` when it does not exist."""
    if not path.exists():
        return _MISSING
    return cast("dict[str, Any]", json.loads(path.read_text(encoding="utf-8")))


async def _read(hass: HomeAssistant, language: str) -> dict[str, Any] | None:
    cache, missing = _cache(hass)
    if language in cache:
        return cache[language]
    if language in missing:
        # no file for this language: remember it instead of probing every time
        return None
    path = TRANSLATION_DIR / f"{language}.json"
    try:
        data = await hass.async_add_executor_job(_load_file, path)
    except (OSError, ValueError) as err:
        _LOGGER.warning("Cannot read %s: %s", path.name, err)
        missing.add(language)
        return None
    if data is _MISSING:
        missing.add(language)
        return None
    if not isinstance(data, dict):
        _LOGGER.warning("%s does not contain a translation object", path.name)
        missing.add(language)
        return None
    cache[language] = data
    return data


async def _translations(hass: HomeAssistant) -> dict[str, Any]:
    language = getattr(hass.config, "language", FALLBACK_LANGUAGE) or FALLBACK_LANGUAGE
    candidates = [language]
    if "_" in language:
        candidates.append(language.split("_", 1)[0])
    if language != FALLBACK_LANGUAGE:
        candidates.append(FALLBACK_LANGUAGE)
    for candidate in candidates:
        data = await _read(hass, candidate)
        if data is not None:
            return data
    return {}


def _format(text: str, key: str, placeholders: dict[str, Any]) -> str:
    try:
        return text.format(**placeholders)
    except (KeyError, IndexError, ValueError):
        _LOGGER.warning("Placeholders of %s do not match", key)
        return text


async def message(hass: HomeAssistant, key: str, **placeholders: Any) -> str:
    """Return ``notifications.<key>.message`` in the language of the instance."""
    entry = (await _translations(hass)).get("notifications", {}).get(key)
    text = entry.get("message") if isinstance(entry, dict) else None
    if not isinstance(text, str):
        return ""
    return _format(text, f"notifications.{key}.message", placeholders)


async def title(hass: HomeAssistant, key: str, **placeholders: Any) -> str:
    """Return ``notifications.<key>.title``, formatted like the message."""
    entry = (await _translations(hass)).get("notifications", {}).get(key)
    text = entry.get("title") if isinstance(entry, dict) else None
    if not isinstance(text, str):
        return "Spot of Shade"
    return _format(text, f"notifications.{key}.title", placeholders)


async def exception(hass: HomeAssistant, key: str, **placeholders: Any) -> str:
    """Return ``exceptions.<key>.message`` in the language of the instance."""
    entry = (await _translations(hass)).get("exceptions", {}).get(key)
    text = entry.get("message") if isinstance(entry, dict) else None
    if not isinstance(text, str):
        return key
    return _format(text, f"exceptions.{key}.message", placeholders)
