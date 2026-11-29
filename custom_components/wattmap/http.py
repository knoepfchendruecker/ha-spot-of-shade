"""Signed, short-lived CSV download for WattMap.

Home Assistant's own file downloads work through authenticated fetch calls; a
plain link in a notification or a config flow message cannot carry a bearer
token.  The image platform solves that with a token in the query string, and this
view does the same: an export issues a random token that is valid for ten
minutes and only for its own config entry.
"""

from __future__ import annotations

from aiohttp import hdrs, web
from homeassistant.components.http import HomeAssistantView
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers.network import NoURLAvailableError, get_url

from .const import DOMAIN

TOKEN_PARAM = "token"


def attachment_name(filename: str) -> str:
    """A file name that survives the header, whatever the caller wrote.

    The file on disk keeps its name; a quote, a backslash or a control character
    would end the quoted string early or be rejected by aiohttp, so the download
    gets a cleaned name instead.
    """
    cleaned = "".join(
        char
        for char in filename
        if char.isprintable() and char not in '"\\'
    ).strip()
    return cleaned or f"{DOMAIN}-export"


def absolute_url(hass: HomeAssistant, url: str) -> str:
    """A relative download path as an absolute url.

    A relative ``/api/...`` link inside a dialog is caught by the frontend router,
    so a click there lands on the dashboard; a service response is more useful
    absolute as well. Without a known base url (a bare test harness) the relative
    one is still better than nothing.
    """
    try:
        return f"{get_url(hass).rstrip('/')}{url}"
    except NoURLAvailableError:
        return url


class WattMapExportView(HomeAssistantView):
    """Serve the current heatmap as a CSV attachment."""

    name = "api:wattmap:export"
    url = f"/api/{DOMAIN}/export/{{entry_id}}"
    requires_auth = False

    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass

    async def get(
        self, request: web.Request, entry_id: str
    ) -> web.StreamResponse:
        entry = self._hass.config_entries.async_get_entry(entry_id)
        runtime = (
            getattr(entry, "runtime_data", None)
            if entry is not None
            and entry.domain == DOMAIN
            and entry.state is ConfigEntryState.LOADED
            else None
        )
        if runtime is None:
            raise web.HTTPNotFound()
        # validate and take the ticket in one step: a second export between the
        # check and the read would otherwise serve the newer file
        ticket = runtime.export_ticket(request.query.get(TOKEN_PARAM))
        if ticket is None:
            raise web.HTTPUnauthorized()

        download = await self._hass.async_add_executor_job(ticket.read)
        if download is None:
            raise web.HTTPNotFound()
        payload, filename = download
        content_type = "text/csv" if filename.lower().endswith(".csv") else "text/plain"
        return web.Response(
            body=payload,
            content_type=content_type,
            charset="utf-8",
            headers={
                hdrs.CONTENT_DISPOSITION: (
                    f'attachment; filename="{attachment_name(filename)}"'
                ),
                hdrs.CACHE_CONTROL: "no-store",
            },
        )
