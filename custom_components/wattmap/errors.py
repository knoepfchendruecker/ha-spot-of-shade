"""Errors the integration raises as values, not as prose.

A ``BackfillError`` carries a translation key and its placeholders, so the flow,
the service and the task can each turn it into the text their surface needs.
"""

from __future__ import annotations

from homeassistant.exceptions import HomeAssistantError


class BackfillError(HomeAssistantError):
    """Raised when an import cannot run, carrying a translation key."""

    def __init__(self, translation_key: str, **placeholders: str) -> None:
        super().__init__(translation_key)
        self.translation_key = translation_key
        self.placeholders = placeholders
