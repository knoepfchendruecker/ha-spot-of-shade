"""CSV and horizon exports as in-memory download links.

Exports never write a file.  The bytes are rendered on a worker thread and
carried by a ``DownloadTicket``: a random token, valid for ten minutes and only
for the service of its own config entry.  The ticket carries the bytes, so a
newer export can never change what an already issued link returns and removing
anything from disk cannot break a download.
"""

from __future__ import annotations

import asyncio
import functools
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import callback
from homeassistant.util import dt as dt_util

from . import horizon
from .backfill import slugify
from .const import DOMAIN
from .csvimport import encode_rows
from .errors import BackfillError
from .heatmap import Heatmap

if TYPE_CHECKING:
    from .runtime import SpotOfShadeRuntime

DOWNLOAD_LIFETIME = timedelta(minutes=10)


def csv_bytes(heatmap: Any) -> bytes:
    """Render a heatmap snapshot as CSV bytes (run this off the event loop)."""
    return encode_rows(heatmap.export_rows()).encode("utf-8")


def copy_heatmap(heatmap: Heatmap) -> Heatmap:
    """A snapshot the worker thread may read while the loop keeps writing."""
    return Heatmap.from_arrays(
        heatmap.grid, list(heatmap.maxima), list(heatmap.counts)
    )


def csv_filename(name: str) -> str:
    """The download name of a CSV export."""
    return f"{slugify(name)}-heatmap.csv"


def horizon_filename(name: str) -> str:
    """The download name of a horizon estimation."""
    return f"{slugify(name)}-horizon.txt"


def render_horizon(
    heatmap: Heatmap,
    *,
    share: float = horizon.THRESHOLD_SHARE,
    peak: float = horizon.PEAK_SHARE,
) -> tuple[dict[str, object], bytes] | None:
    """Estimate the horizon, return its summary and bytes, or None if empty."""
    estimated = horizon.estimate(heatmap, share=share, peak=peak)
    if not estimated.points:
        return None
    return (
        {
            "measured_sections": estimated.measured,
            "empty_sections": estimated.never,
            "thin_sections": len(estimated.thin),
        },
        estimated.as_text().encode("utf-8"),
    )


@dataclass(frozen=True, slots=True)
class DownloadTicket:
    """One short-lived permission to read one exported file.

    The bytes are part of the permission, not a path: a second export replaces
    the ticket of the previous one, while a ticket object already held by a
    caller keeps serving exactly the bytes it was issued for.
    """

    token: str
    payload: bytes
    filename: str
    expires_at: datetime
    #: what the file is, not what its name ends in: a caller-chosen name can be
    #: anything from "latest.csv" to "latest" and must still download correctly
    content_type: str = "text/csv"

    @classmethod
    def issue(
        cls,
        payload: bytes,
        filename: str,
        content_type: str = "text/csv",
        now: datetime | None = None,
    ) -> DownloadTicket:
        moment = dt_util.utcnow() if now is None else now
        return cls(
            token=secrets.token_hex(16),
            payload=payload,
            filename=filename,
            expires_at=moment + DOWNLOAD_LIFETIME,
            content_type=content_type,
        )

    def url(self, entry_id: str) -> str:
        return f"/api/{DOMAIN}/export/{entry_id}?token={self.token}"

    def is_valid(self, token: str | None, now: datetime | None = None) -> bool:
        moment = dt_util.utcnow() if now is None else now
        if not token or moment > self.expires_at:
            return False
        return secrets.compare_digest(token, self.token)

    def read(self) -> tuple[bytes, str]:
        """The bytes this ticket was issued for."""
        return self.payload, self.filename


class Exporter:
    """Exports the heatmap of one entry and holds its outstanding ticket."""

    def __init__(self, runtime: SpotOfShadeRuntime) -> None:
        self._runtime = runtime
        self._ticket: DownloadTicket | None = None
        # serialize exports so ticket issue order matches request order: a
        # slower earlier export must not retire the URL of a later one
        self._lock = asyncio.Lock()

    @property
    def ticket(self) -> DownloadTicket | None:
        return self._ticket

    def issue_ticket(
        self, payload: bytes, filename: str, content_type: str = "text/csv"
    ) -> DownloadTicket:
        """Make the bytes just rendered downloadable for ten minutes.

        One ticket at a time: a new export replaces the link of the previous one,
        so the URL on screen always belongs to the export that just happened. The
        bytes are carried, not a path, so a later export cannot change what an
        old link returns.
        """
        self._ticket = DownloadTicket.issue(payload, filename, content_type)
        return self._ticket

    def _ensure_loaded(self) -> None:
        runtime = self._runtime
        if (
            runtime.removing
            or runtime.entry.state is not ConfigEntryState.LOADED
        ):
            raise BackfillError(
                "entry_not_loaded", entry_id=runtime.entry.entry_id
            )

    async def async_export_csv(self) -> tuple[str, str]:
        """Render the CSV and return (download filename, short-lived URL)."""
        runtime = self._runtime
        async with self._lock:
            self._ensure_loaded()
            snapshot, filename = self.snapshot()
            payload = await runtime.hass.async_add_executor_job(
                csv_bytes, snapshot
            )
            self._ensure_loaded()
            ticket = self.issue_ticket(payload, filename)
            return filename, ticket.url(runtime.entry.entry_id)

    async def async_export_horizon(
        self,
        *,
        share: float = horizon.THRESHOLD_SHARE,
        peak: float = horizon.PEAK_SHARE,
    ) -> tuple[dict[str, object], str, str]:
        """Estimate the horizon and return summary, filename and relative URL."""
        runtime = self._runtime
        async with self._lock:
            self._ensure_loaded()
            snapshot = copy_heatmap(runtime.data.heatmap)
            rendered = await runtime.hass.async_add_executor_job(
                functools.partial(render_horizon, snapshot, share=share, peak=peak)
            )
            if rendered is None:
                raise BackfillError("horizon_empty")
            self._ensure_loaded()
            summary, payload = rendered
            filename = horizon_filename(runtime.config.name)
            url = self.issue_ticket(
                payload, filename, content_type="text/plain"
            ).url(runtime.entry.entry_id)
            return summary, filename, url

    @callback
    def snapshot(self) -> tuple[Heatmap, str]:
        """Copy the arrays and build the download name, on the event loop.

        The copy keeps a running sampler from changing the data while the CSV is
        rendered in a worker thread (the same reason the image entity snapshots).
        """
        runtime = self._runtime
        snapshot = copy_heatmap(runtime.data.heatmap)
        return snapshot, csv_filename(runtime.config.name)

    def ticket_for(self, token: str | None) -> DownloadTicket | None:
        """The ticket a token still unlocks, or None.

        Returning the ticket instead of a boolean lets the caller serve exactly
        the bytes it validated: a second export replaces the ticket, and the old
        url would otherwise serve the new file.
        """
        ticket = self._ticket
        if ticket is not None and dt_util.utcnow() > ticket.expires_at:
            # release the payload; a download after the window is refused anyway
            self._ticket = None
            return None
        if ticket is None or not ticket.is_valid(token):
            return None
        return ticket
