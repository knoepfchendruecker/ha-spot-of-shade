"""Texts that Home Assistant cannot translate for us.

Persistent notifications take a finished string, so the integration reads its own
``translations/<language>.json`` (the same files the frontend uses) and formats
the entry.  The files are small and read once per language, so the synchronous
read stays off the hot path.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from homeassistant.core import HomeAssistant

FALLBACK_LANGUAGE = "en"
TRANSLATION_DIR = Path(__file__).parent / "translations"

_LOGGER = logging.getLogger(__name__)
_CACHE: dict[str, dict[str, Any]] = {}


def _read(language: str) -> dict[str, Any] | None:
    if language in _CACHE:
        return _CACHE[language]
    path = TRANSLATION_DIR / f"{language}.json"
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as err:
        _LOGGER.warning("Cannot read %s: %s", path.name, err)
        return None
    _CACHE[language] = data
    return data


def _translations(hass: HomeAssistant) -> dict[str, Any]:
    language = getattr(hass.config, "language", FALLBACK_LANGUAGE) or FALLBACK_LANGUAGE
    candidates = [language]
    if "_" in language:
        candidates.append(language.split("_", 1)[0])
    if language != FALLBACK_LANGUAGE:
        candidates.append(FALLBACK_LANGUAGE)
    for candidate in candidates:
        data = _read(candidate)
        if data is not None:
            return data
    return {}


def message(hass: HomeAssistant, key: str, **placeholders: Any) -> str:
    """Return ``notifications.<key>.message`` in the language of the instance."""
    entry = _translations(hass).get("notifications", {}).get(key)
    text = entry.get("message") if isinstance(entry, dict) else None
    if not isinstance(text, str):
        return ""
    try:
        return text.format(**placeholders)
    except (KeyError, IndexError, ValueError):
        _LOGGER.warning("Placeholders of notifications.%s do not match", key)
        return text


def exception(hass: HomeAssistant, key: str, **placeholders: Any) -> str:
    """Return ``exceptions.<key>.message`` in the language of the instance."""
    entry = _translations(hass).get("exceptions", {}).get(key)
    text = entry.get("message") if isinstance(entry, dict) else None
    if not isinstance(text, str):
        return key
    try:
        return text.format(**placeholders)
    except (KeyError, IndexError, ValueError):
        return text


def title(hass: HomeAssistant, key: str) -> str:
    """Return ``notifications.<key>.title``."""
    entry = _translations(hass).get("notifications", {}).get(key)
    text = entry.get("title") if isinstance(entry, dict) else None
    return text if isinstance(text, str) else "WattMap"
