"""CSV export and the signed download link that serves it.

The export runs in a worker thread because it renders and writes a file; the
arrays it reads are copied on the event loop first.  A finished export issues a
``DownloadTicket``: a random token, valid for ten minutes and only for the file
of its own config entry, so a plain link in a notification works without a
bearer token.
"""

from __future__ import annotations

import logging
import os
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

from homeassistant.core import callback
from homeassistant.util import dt as dt_util

from . import horizon

# the file-name helper stays with the import pipeline; the export only borrows it
from .backfill import slugify
from .const import DOMAIN, EXPORT_SUBDIR
from .csvimport import encode_rows
from .errors import HorizonError
from .heatmap import Heatmap

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .runtime import WattMapRuntime

_LOGGER = logging.getLogger(__name__)

DOWNLOAD_LIFETIME = timedelta(minutes=10)


def csv_bytes(heatmap: Any) -> bytes:
    """Render a heatmap snapshot as CSV bytes (run this off the event loop)."""
    return encode_rows(heatmap.export_rows()).encode("utf-8")


async def async_write_csv(
    hass: HomeAssistant,
    heatmap: Any,
    filename: str,
    destination: Path | None = None,
) -> str:
    """Write a heatmap snapshot as CSV and return the path.

    Without a destination the file lands in the export folder under the
    generated name; with one, exactly there - and the name is then the caller's,
    so replacing it in place is the point (an automation reads that file).
    """
    directory = Path(hass.config.path(*EXPORT_SUBDIR))
    target = destination or directory / filename

    def _write() -> str:
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(f".{target.name}.{secrets.token_hex(4)}.tmp")
        try:
            temporary.write_bytes(csv_bytes(heatmap))
            os.replace(temporary, target)
            _sync_directory(target.parent)
        finally:
            temporary.unlink(missing_ok=True)
        return str(target)

    return await hass.async_add_executor_job(_write)


def default_horizon_path(hass: HomeAssistant, name: str) -> Path:
    """Where a horizon export lands without an explicit path.

    The name carries the service name and no entry id on purpose: the file is
    meant to sit at a fixed place that a forecast reads, so it is overwritten in
    place on every run.
    """
    return Path(hass.config.path(*EXPORT_SUBDIR)) / f"{slugify(name)}-horizon.txt"


def _sync_directory(directory: Path) -> None:
    """Make the rename itself durable; some filesystems refuse the fsync."""
    try:
        handle = os.open(directory, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(handle)
    except OSError:
        pass
    finally:
        os.close(handle)


def copy_heatmap(heatmap: Heatmap) -> Heatmap:
    """A snapshot the worker thread may read while the loop keeps writing."""
    return Heatmap.from_arrays(
        heatmap.grid, list(heatmap.maxima), list(heatmap.counts)
    )


def write_horizon(
    heatmap: Heatmap,
    target: Path,
    *,
    share: float = horizon.THRESHOLD_SHARE,
    peak: float = horizon.PEAK_SHARE,
    compare_text: str | None = None,
    ignore_above: float | None = None,
) -> dict[str, object]:
    """Estimate the horizon and replace ``target`` with it, atomically.

    A forecast that reads the file while it is being written would otherwise see
    half a horizon: the text goes to a temporary file in the same directory
    first, is flushed to disk, and then replaces the target in one step.
    """
    estimated = horizon.estimate(heatmap, share=share, peak=peak)
    if not estimated.points:
        return {}
    # the comparison is read and checked first: a comparison the file cannot
    # answer must not replace a horizon a forecast is reading right now
    deviations: list[dict[str, object]] | None = None
    compared = 0
    if compare_text is not None:
        theirs = horizon.parse(compare_text)
        if not theirs:
            raise HorizonError("compare_empty")
        compared = sum(
            1
            for point in estimated.points
            if point.azimuth != 360 and point.azimuth in theirs
        )
        if not compared:
            raise HorizonError("compare_no_overlap")
        deviations = horizon.deviations(estimated, theirs, ignore_above=ignore_above)
    target.parent.mkdir(parents=True, exist_ok=True)
    replaced = target.exists()
    temporary = target.with_name(f".{target.name}.{secrets.token_hex(4)}.tmp")
    try:
        with temporary.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(estimated.as_text())
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, target)
        _sync_directory(target.parent)
    finally:
        temporary.unlink(missing_ok=True)
    summary: dict[str, object] = {
        "path": str(target),
        "replaced": replaced,
        "measured_buckets": estimated.measured,
        "empty_buckets": estimated.never,
        "thin_buckets": len(estimated.thin),
        "notched_buckets": len(estimated.notched),
        "notched_azimuths": sorted(estimated.notched),
    }
    if deviations is not None:
        summary["deviations"] = deviations
        summary["compared_buckets"] = compared
    return summary


@dataclass(frozen=True, slots=True)
class DownloadTicket:
    """One short-lived permission to read one exported file."""

    token: str
    path: str
    expires_at: datetime
    #: what the file is, not what its name ends in: a caller-chosen name can be
    #: anything from "latest.csv" to "latest" and must still download correctly
    content_type: str = "text/csv"

    @classmethod
    def issue(
        cls,
        path: str,
        content_type: str = "text/csv",
        now: datetime | None = None,
    ) -> DownloadTicket:
        moment = dt_util.utcnow() if now is None else now
        return cls(
            token=secrets.token_hex(16),
            path=path,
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

    def read(self) -> tuple[bytes, str] | None:
        """Read the file this ticket points at, None if it is gone."""
        path = Path(self.path)
        try:
            return path.read_bytes(), path.name
        except OSError:
            _LOGGER.debug("Export file %s is gone", path, exc_info=True)
            return None


class Exporter:
    """Exports the heatmap of one entry and holds its outstanding ticket."""

    def __init__(self, runtime: WattMapRuntime) -> None:
        self._runtime = runtime
        self._ticket: DownloadTicket | None = None

    @property
    def ticket(self) -> DownloadTicket | None:
        return self._ticket

    def issue_ticket(
        self, path: str, content_type: str = "text/csv"
    ) -> DownloadTicket:
        """Make one file downloadable for ten minutes.

        One ticket at a time: a new export replaces the link of the previous one,
        so the URL on screen always belongs to the export that just happened.
        """
        self._ticket = DownloadTicket.issue(path, content_type)
        return self._ticket

    async def async_export_csv(
        self, destination: Path | None = None
    ) -> tuple[str, str]:
        """Write the CSV and return (path, short-lived download url)."""
        snapshot, filename = self.snapshot()
        runtime = self._runtime
        path = await async_write_csv(runtime.hass, snapshot, filename, destination)
        return path, self.issue_ticket(path).url(runtime.entry.entry_id)

    @callback
    def snapshot(self) -> tuple[Heatmap, str]:
        """Copy the arrays and build the file name, on the event loop.

        The copy keeps a running sampler from changing the data while the CSV is
        rendered in a worker thread (the same reason the image entity snapshots).
        """
        runtime = self._runtime
        snapshot = copy_heatmap(runtime.data.heatmap)
        stamp = dt_util.utcnow().strftime("%Y%m%d-%H%M%S")
        # the entry id keeps two entries with the same name from overwriting each
        # other's file; the random suffix does the same for two exports of the
        # same entry within one second, which the stamp cannot tell apart (a
        # service caller exporting twice would otherwise silently lose the first
        # file). The token itself is scoped by the view resolving the runtime of
        # the entry in the url
        name = (
            f"{slugify(runtime.config.name)}-{stamp}-"
            f"{runtime.entry.entry_id[:8]}-{secrets.token_hex(3)}.csv"
        )
        return snapshot, name

    def ticket_for(self, token: str | None) -> DownloadTicket | None:
        """The ticket a token still unlocks, or None.

        Returning the ticket instead of a boolean lets the caller read exactly the
        file it validated: between a check and a read in two steps, a second
        export would have replaced the ticket, and the old url would serve the new
        file.
        """
        ticket = self._ticket
        if ticket is None or not ticket.is_valid(token):
            return None
        return ticket
