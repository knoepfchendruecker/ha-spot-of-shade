"""Storage, sampler, service and diagnostics behaviour tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

pytest.importorskip(
    "pytest_homeassistant_custom_component",
    reason="install pytest-homeassistant-custom-component (see README)",
)

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from support import BlockingGate, _setup_entry

from custom_components.spot_of_shade import messages
from custom_components.spot_of_shade.heatmap import Grid


@pytest.fixture(autouse=True)
def _enable_custom_integrations(enable_custom_integrations):
    yield


async def test_csv_download_view(hass: HomeAssistant, hass_client) -> None:
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    hass.states.async_set("sensor.pv", "400", {"unit_of_measurement": "W"})
    await hass.async_block_till_done()

    filename, url = await runtime.async_export_csv()
    assert filename == "ost-heatmap.csv"
    assert "/" not in filename

    client = await hass_client()
    response = await client.get(url)
    assert response.status == 200
    assert "text/csv" in response.headers["Content-Type"]
    assert "attachment" in response.headers["Content-Disposition"]
    body = await response.text()
    assert body.splitlines()[0] == "azimuth,elevation,watt,count"

    denied = await client.get(url.replace("token=", "token=wrong"))
    assert denied.status == 401


async def test_sampler_uses_its_own_clock_and_the_state_timestamp(
    hass: HomeAssistant,
) -> None:

    from custom_components.spot_of_shade.sampler import Sampler
    from custom_components.spot_of_shade.sunpos import SunPositioner

    now = [datetime(2026, 6, 21, 10, 0, tzinfo=UTC)]
    added: list[tuple[float, float, float, object]] = []
    sun = SunPositioner(52.46, 13.32, 40)
    sampler = Sampler(
        sensor="sensor.pv",
        max_power=0,
        sun=sun.at,
        add=lambda az, el, watt, at=None: added.append((az, el, watt, at)) or True,
        clock=lambda: now[0],
    )

    hass.states.async_set("sensor.pv", "400", {"unit_of_measurement": "W"})
    first = hass.states.get("sensor.pv")
    assert sampler.sample(first) is True
    # the measurement is placed at the state's own timestamp, not at the clock
    assert added[-1][3] == first.last_updated
    assert sampler.last_seen == now[0]

    # the very same stamp is a duplicate
    assert sampler.sample(first) is False

    # a new value closer than the minimum spacing is skipped. The stamps are set
    # explicitly: two async_set calls can share one clock tick, and then the
    # dedupe branch would stop the sample before the spacing branch is reached.
    hass.states.async_set(
        "sensor.pv",
        "410",
        {"unit_of_measurement": "W"},
        timestamp=first.last_updated.timestamp() + 1,
    )
    closer = hass.states.get("sensor.pv")
    assert closer.last_updated > first.last_updated
    assert sampler.sample(closer) is False
    assert closer.last_reported is not None  # it reported, it just was skipped

    now[0] += timedelta(seconds=61)
    hass.states.async_set(
        "sensor.pv",
        "420",
        {"unit_of_measurement": "W"},
        timestamp=first.last_updated.timestamp() + 62,
    )
    assert sampler.sample(hass.states.get("sensor.pv")) is True


async def test_sampler_spaces_measurement_time_and_drops_dense_changes(
    hass: HomeAssistant,
) -> None:
    """A value too close to the last accepted stamp is consumed, not retried."""

    from custom_components.spot_of_shade.sampler import Sampler
    from custom_components.spot_of_shade.sunpos import SunPositioner

    now = [datetime(2026, 6, 21, 10, 0, tzinfo=UTC)]
    added: list[object] = []
    sampler = Sampler(
        sensor="sensor.pv",
        max_power=0,
        sun=SunPositioner(52.46, 13.32, 40).at,
        add=lambda az, el, watt, at=None: added.append(at) or True,
        clock=lambda: now[0],
    )
    hass.states.async_set("sensor.pv", "400", {"unit_of_measurement": "W"})
    first = hass.states.get("sensor.pv")
    assert sampler.sample(first) is True

    # A change 10 s later is rejected permanently; advancing the wall clock alone
    # and sampling the same state again must not pick it up at its old sun.
    hass.states.async_set(
        "sensor.pv",
        "410",
        {"unit_of_measurement": "W"},
        timestamp=first.last_changed.timestamp() + 10,
    )
    dense = hass.states.get("sensor.pv")
    assert sampler.sample(dense) is False
    now[0] += timedelta(minutes=5)
    assert sampler.sample(dense) is False

    # The next real change, at least 60 s after the accepted stamp, is taken.
    hass.states.async_set(
        "sensor.pv",
        "420",
        {"unit_of_measurement": "W"},
        timestamp=first.last_changed.timestamp() + 61,
    )
    assert sampler.sample(hass.states.get("sensor.pv")) is True
    assert len(added) == 2


async def test_a_reporting_sensor_with_a_bad_unit_stays_alive(
    hass: HomeAssistant,
) -> None:
    """Every report updates last_seen, even when the unit is unusable."""

    from custom_components.spot_of_shade.sampler import Sampler
    from custom_components.spot_of_shade.sunpos import SunPositioner

    now = [datetime(2026, 6, 21, 10, 0, tzinfo=UTC)]
    sampler = Sampler(
        sensor="sensor.pv",
        max_power=0,
        sun=SunPositioner(52.46, 13.32, 40).at,
        add=lambda *args, **kwargs: True,
        clock=lambda: now[0],
    )
    hass.states.async_set("sensor.pv", "1.2", {"unit_of_measurement": "MW"})
    state = hass.states.get("sensor.pv")
    assert sampler.sample(state) is False
    first_seen = sampler.last_seen
    assert first_seen == now[0]

    now[0] += timedelta(minutes=15)
    hass.states.async_set(
        "sensor.pv",
        "1.3",
        {"unit_of_measurement": "MW"},
        timestamp=state.last_changed.timestamp() + 900,
    )
    assert sampler.sample(hass.states.get("sensor.pv")) is False
    assert sampler.last_seen == now[0]
    assert sampler.last_seen > first_seen


async def test_a_sampler_interval_boundary_is_accepted(hass: HomeAssistant) -> None:

    from custom_components.spot_of_shade.sampler import Sampler
    from custom_components.spot_of_shade.sunpos import SunPositioner

    now = datetime(2026, 6, 21, 10, 0, tzinfo=UTC)
    added: list[object] = []
    sampler = Sampler(
        sensor="sensor.pv",
        max_power=0,
        sun=SunPositioner(52.46, 13.32, 40).at,
        add=lambda az, el, watt, at=None: added.append(at) or True,
        clock=lambda: now,
    )
    hass.states.async_set("sensor.pv", "400", {"unit_of_measurement": "W"})
    assert sampler.sample(hass.states.get("sensor.pv")) is True
    first = hass.states.get("sensor.pv")
    hass.states.async_set(
        "sensor.pv",
        "410",
        {"unit_of_measurement": "W"},
        timestamp=first.last_changed.timestamp() + 60,
    )
    assert sampler.sample(hass.states.get("sensor.pv")) is True
    assert len(added) == 2


async def test_sampler_counts_a_plateau_as_alive(hass: HomeAssistant) -> None:
    """A repeated value keeps the sensor alive, it just is not a measurement."""

    from custom_components.spot_of_shade.sampler import Sampler
    from custom_components.spot_of_shade.sunpos import SunPositioner

    now = [datetime(2026, 6, 21, 10, 0, tzinfo=UTC)]
    sampler = Sampler(
        sensor="sensor.pv",
        max_power=0,
        sun=SunPositioner(52.46, 13.32, 40).at,
        add=lambda *args, **kwargs: False,
        clock=lambda: now[0],
    )

    hass.states.async_set("sensor.pv", "5", {"unit_of_measurement": "W"})
    state = hass.states.get("sensor.pv")
    sampler.sample(state)
    first_seen = sampler.last_seen

    now[0] += timedelta(minutes=10)
    hass.states.async_set("sensor.pv", "5", {"unit_of_measurement": "W"})
    plateau = hass.states.get("sensor.pv")
    assert plateau.last_updated == state.last_updated  # no change in value
    sampler.sample(plateau)

    assert sampler.last_seen > first_seen  # still reported, therefore alive


async def test_store_writes_the_scheduled_snapshot(hass: HomeAssistant) -> None:
    """The payload is encoded later, so it must not read live arrays.

    Pins the HA ``Store`` internals this relies on: the delayed save keeps the
    callable in ``_data["data_func"]`` and the flag in ``_serialize_in_event_loop``.
    A Store refactor that renames them fails here, not on the instance.
    """
    from custom_components.spot_of_shade.codec import decode

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    data = runtime.data
    runtime.add_measurement(180, 30, 111, at=dt_util.utcnow())
    data.async_schedule_save()
    scheduled = data._store._data["data_func"]

    runtime.add_measurement(180, 30, 999, at=dt_util.utcnow())
    assert data.heatmap.reference == 999

    payload = scheduled()
    maxima, _counts = decode(payload["data"]["payload"], data.heatmap.grid.size)
    assert max(maxima) == 111  # the snapshot, not the live state
    # and it is encoded off the event loop
    assert data._store._serialize_in_event_loop is False


async def test_sensor_health_is_an_enum(hass: HomeAssistant) -> None:
    from custom_components.spot_of_shade.const import SensorHealth

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    assert runtime.sensor_health() is SensorHealth.OK

    hass.states.async_set("sensor.pv", "unavailable")
    assert runtime.sensor_health() is SensorHealth.UNAVAILABLE

    hass.states.async_remove("sensor.pv")
    assert runtime.sensor_health() is SensorHealth.MISSING


async def test_translation_cache_lives_on_the_instance(hass: HomeAssistant) -> None:
    """No module globals: a second HomeAssistant must not see the first cache."""

    assert messages._DATA_KEY not in hass.data
    text = await messages.title(hass, "import_failed", name="X")

    cache, _missing = messages._cache(hass)
    assert hass.data[messages._DATA_KEY]["cache"] is cache
    assert cache  # the language file was parsed exactly once, into hass.data
    assert text  # and the text came out of that cache
    assert not [name for name in dir(messages) if name.startswith("_CACHE")]


async def test_notification_failure_logs_once(
    hass: HomeAssistant, caplog, monkeypatch
) -> None:
    """A broken notification is a warning, and repeating it adds no lines."""
    import logging


    entry = await _setup_entry(hass)
    runtime = entry.runtime_data

    async def boom(*args, **kwargs):
        raise RuntimeError("no notification for you")

    monkeypatch.setattr(messages, "message", boom)
    with caplog.at_level(
        logging.WARNING, logger="custom_components.spot_of_shade.importer"
    ):
        await runtime.imports.async_notify_user("import_failed", error="x")
        await runtime.imports.async_notify_user("import_failed", error="x")

    lines = [
        record
        for record in caplog.records
        if "Could not create the Spot of Shade notification" in record.message
    ]
    assert len(lines) == 1
    assert lines[0].levelname == "WARNING"


async def test_stats_serialize_to_the_stored_shape() -> None:
    """to_dict() writes the nested import counters the store and UI publish."""

    from custom_components.spot_of_shade.stats import (
        CsvCounts,
        ImportRecord,
        ImportWindow,
        LtsCounts,
        RawCounts,
        RowTimes,
        SampleRecord,
        Stats,
    )

    at = datetime(2026, 6, 21, 10, 30, tzinfo=UTC)
    stats = Stats(
        samples=7,
        last_sample=SampleRecord(at=at, azimuth=180.0, elevation=31.5, watt=420),
        last_import=ImportRecord(
            kind="history",
            window=ImportWindow(
                "2026-06-01T00:00:00+00:00", "2026-06-02T00:00:00+00:00"
            ),
            include_lts=True,
            spread_hours=True,
            fill_only=True,
            raw=RawCounts(usable=12, merged=10, outside=1, limit=1, unusable=0),
            lts=LtsCounts(
                values=4,
                hours_written=2,
                cells_written=5,
                filled_skipped=1,
                outside=2,
                limit=0,
                unusable=0,
            ),
            duration=1.4,
            finished="2026-06-21T10:31:00+00:00",
        ),
        analysis={"sample_count": 3},
    )

    assert stats.to_dict() == {
        "samples": 7,
        "last_sample": {
            "at": "2026-06-21T10:30:00+00:00",
            "azimuth": 180.0,
            "elevation": 31.5,
            "watt": 420,
        },
        "last_import": {
            "kind": "history",
            "window": {
                "start": "2026-06-01T00:00:00+00:00",
                "end": "2026-06-02T00:00:00+00:00",
            },
            "options": {
                "include_lts": True,
                "spread_hours": True,
                "fill_only": True,
            },
            "counts": {
                "raw": {
                    "usable": 12,
                    "merged": 10,
                    "outside": 1,
                    "limit": 1,
                    "unusable": 0,
                },
                "lts": {
                    "values": 4,
                    "hours_written": 2,
                    "cells_written": 5,
                    "filled_skipped": 1,
                    "outside": 2,
                    "limit": 0,
                    "unusable": 0,
                },
            },
            "duration": 1.4,
            "finished": "2026-06-21T10:31:00+00:00",
        },
        "analysis": {"sample_count": 3},
    }

    csv_record = ImportRecord(
        kind="csv",
        file="bkw.csv",
        row_times=RowTimes("2026-06-01T00:00:00+00:00", "2026-06-01T01:00:00+00:00"),
        fill_only=True,
        spread_gaps=False,
        csv=CsvCounts(
            rows_parsed=12,
            rows_derived=2,
            cells_written=10,
            outside=1,
            limit=1,
        ),
        duration=0.3,
        finished="2026-06-21T10:32:00+00:00",
    )
    assert csv_record.to_dict() == {
        "kind": "csv",
        "file": "bkw.csv",
        "row_times": {
            "first": "2026-06-01T00:00:00+00:00",
            "last": "2026-06-01T01:00:00+00:00",
        },
        "options": {"fill_only": True, "spread_gaps": False},
        "counts": {
            "csv": {
                "rows_parsed": 12,
                "rows_derived": 2,
                "cells_written": 10,
                "spread_cells": 0,
                "outside": 1,
                "limit": 1,
                "unusable": 0,
            }
        },
        "duration": 0.3,
        "finished": "2026-06-21T10:32:00+00:00",
    }
    # A CSV without timestamps simply has no row_times key.
    untimed = ImportRecord(
        kind="csv", file="places.csv", csv=CsvCounts(rows_parsed=1, cells_written=1),
        duration=0.1, finished="",
    )
    assert "row_times" not in untimed.to_dict()


async def test_stats_roundtrip_and_survive_a_broken_payload() -> None:
    """A counter from another version must never keep the heatmap from loading."""

    from custom_components.spot_of_shade.stats import (
        CsvCounts,
        ImportRecord,
        SampleRecord,
        Stats,
    )

    original = Stats(
        samples=9,
        last_sample=SampleRecord(
            at=datetime(2026, 6, 21, 10, 30, tzinfo=UTC),
            azimuth=180.0,
            elevation=31.5,
            watt=420,
        ),
        last_import=ImportRecord(
            kind="csv", file="a.csv", csv=CsvCounts(rows_parsed=3), duration=0.1,
            finished="",
        ),
        analysis={"recommendation": 3},
    )
    assert Stats.from_dict(original.to_dict()) == original

    derived = Stats(
        last_import=ImportRecord(
            kind="csv",
            file="moments.csv",
            csv=CsvCounts(
                rows_parsed=20,
                rows_derived=20,
                cells_written=10,
                spread_cells=87,
            ),
            duration=0.2,
            finished="",
        )
    )
    assert Stats.from_dict(derived.to_dict()) == derived

    assert Stats.from_dict(None) == Stats()
    assert Stats.from_dict({}) == Stats()
    assert Stats.from_dict("kaputt") == Stats()
    # unknown keys are ignored, unusable values fall back to the defaults
    assert Stats.from_dict(
        {
            "samples": "viele",
            "last_sample": {"azimuth": 1.0},
            "last_import": {"kind": ""},
            "analysis": ["kein", "dict"],
            "zukunft": {"x": 1},
        }
    ) == Stats()
    # parse_datetime raises for a well-formed but impossible date (day 30 in
    # February) - that must not escape from_dict
    assert Stats.from_dict(
        {"last_sample": {"at": "2026-02-30T10:00:00+00:00", "watt": 5}}
    ).last_sample is None
    # "inf"/"nan" are parseable floats and must not reach the attributes or JSON
    broken_numbers = Stats.from_dict(
        {
            "last_sample": {
                "at": "2026-06-21T10:30:00+00:00",
                "azimuth": "inf",
                "elevation": "nan",
                "watt": "nan",
            },
            "last_import": {"kind": "csv", "duration": "inf", "counts": {"csv": {}}},
        }
    )
    assert broken_numbers.last_sample is not None
    assert broken_numbers.last_sample.azimuth == 0.0
    assert broken_numbers.last_sample.elevation == 0.0
    assert broken_numbers.last_sample.watt == 0
    assert broken_numbers.last_import is not None
    assert broken_numbers.last_import.duration == 0.0
    # a half-broken sample keeps what is usable instead of throwing it away
    half = Stats.from_dict(
        {"samples": 3, "last_sample": {"at": "2026-06-21T10:30:00+00:00", "watt": 5}}
    )
    assert half.samples == 3
    assert half.last_sample is not None
    assert half.last_sample.watt == 5
    assert half.last_sample.azimuth == 0.0
    # old flat import records are ignored without losing the heatmap or stats
    old = Stats.from_dict(
        {"samples": 2, "last_import": {"kind": "csv", "csv_rows": 10}}
    )
    assert old.samples == 2
    assert old.last_import is None


async def test_store_loads_a_payload_written_by_the_dict_version(
    hass: HomeAssistant,
) -> None:
    """The 0.1.1 file shape (plain stats dict) still loads."""
    from custom_components.spot_of_shade.stats import SampleRecord, Stats

    entry = await _setup_entry(hass)
    data = entry.runtime_data.data

    data.stats = Stats.from_dict(
        {
            "samples": 201278,
            "last_sample": {
                "at": "2026-11-23T07:44:32.517294+00:00",
                "azimuth": 131.9,
                "elevation": 6.7,
                "watt": 0,
            },
            "last_import": {
                "kind": "csv",
                "file": "bkw.csv",
                "csv_rows": 157530,
                "raw_samples": 100639,
                "outside": 56891,
                "limit": 0,
                "duration": 12.1,
                "finished": "2026-11-23T01:19:50.655723+00:00",
            },
            "analysis": None,
        }
    )
    assert data.stats.samples == 201278
    assert data.stats.last_sample == SampleRecord(
        at=dt_util.parse_datetime("2026-11-23T07:44:32.517294+00:00"),
        azimuth=131.9,
        elevation=6.7,
        watt=0,
    )
    assert data.last_sample_at is not None
    # Old flat import records are dropped cleanly; the heatmap stays loaded.
    assert data.stats.last_import is None
    assert data.stats.to_dict()["last_import"] is None


async def test_reset_clears_a_lone_import_record(hass: HomeAssistant) -> None:
    """An import that filled no cell still leaves state that reset must drop."""
    from custom_components.spot_of_shade.stats import CsvCounts, ImportRecord

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    runtime.data.record_import(
        ImportRecord(
            kind="csv",
            file="leer.csv",
            csv=CsvCounts(),
            duration=0.1,
            finished="",
        )
    )

    assert runtime.data.heatmap.filled_cells == 0  # nothing was merged
    assert runtime.reset() is True
    assert runtime.data.stats.last_import is None


async def test_download_ticket_expires_and_binds_one_token() -> None:
    """The ticket is the whole rule: ten minutes, one token, one file."""

    from custom_components.spot_of_shade.export import DOWNLOAD_LIFETIME, DownloadTicket

    now = datetime(2026, 6, 21, 12, 0, tzinfo=UTC)
    ticket = DownloadTicket.issue(b"a,b\n1,2\n", "a.csv", now=now)

    assert ticket.expires_at == now + DOWNLOAD_LIFETIME
    assert ticket.filename == "a.csv"
    assert ticket.read() == (b"a,b\n1,2\n", "a.csv")
    assert ticket.url("entry1") == (
        f"/api/spot_of_shade/export/entry1?token={ticket.token}"
    )
    assert ticket.is_valid(ticket.token, now=now + timedelta(minutes=9))
    # valid *at* the expiry instant, refused one second later
    assert ticket.is_valid(ticket.token, now=now + DOWNLOAD_LIFETIME)
    assert not ticket.is_valid(
        ticket.token, now=now + DOWNLOAD_LIFETIME + timedelta(seconds=1)
    )
    assert not ticket.is_valid(ticket.token, now=now + timedelta(minutes=11))
    assert not ticket.is_valid("0123456789abcdef", now=now)
    assert not ticket.is_valid(None, now=now)
    assert not ticket.is_valid("", now=now)


def test_a_recorded_state_keeps_the_unit_it_was_recorded_with() -> None:
    """The rows the recorder hands back are States, not dictionaries."""
    from homeassistant.core import State

    from custom_components.spot_of_shade.recorder import state_watts

    row = State("sensor.pv", "500", {"unit_of_measurement": "W"})
    assert state_watts(row) == 500.0


def test_an_unsupported_unit_is_refused_not_assumed_to_be_watts() -> None:
    """A sensor switching to MW must not store 1.2 MW as 1.2 W forever."""
    from homeassistant.core import State

    from custom_components.spot_of_shade.values import power_to_watts

    megawatt = State("sensor.pv", "1.2", {"unit_of_measurement": "MW"})
    assert power_to_watts(megawatt) is None

    kilowatt = State("sensor.pv", "1.2", {"unit_of_measurement": "kW"})
    assert power_to_watts(kilowatt) == 1200.0

    no_unit = State("sensor.pv", "42")
    assert power_to_watts(no_unit) == 42.0
    alias = State("sensor.pv", "1.2", {"unit_of_measurement": "kilowatt"})
    assert power_to_watts(alias) is None


def test_a_recorded_row_uses_the_unit_it_was_recorded_with() -> None:
    """The past keeps its unit: a sensor that switched to kW must not repay it."""
    from custom_components.spot_of_shade.recorder import state_watts

    old = {"state": "500", "attributes": {"unit_of_measurement": "W"}}
    new = {"state": "0.5", "attributes": {"unit_of_measurement": "kW"}}
    unsupported = {"state": "1", "attributes": {"unit_of_measurement": "MW"}}
    bare = {"state": "700"}

    assert state_watts(old) == 500.0  # its own W, not today's kW
    assert state_watts(new) == 500.0
    assert state_watts(unsupported) is None
    assert state_watts(bare) == 700.0  # no unit is unitless: watts
    alias = {"state": "0.7", "attributes": {"unit_of_measurement": "kilowatt"}}
    assert state_watts(alias) is None  # long unit names are not accepted


def test_actions_offer_the_spot_of_shade_entries() -> None:
    """A dropdown of the entries beats a text field that expects an entry id."""
    import pathlib

    import yaml

    schema = yaml.safe_load(
        (pathlib.Path("custom_components/spot_of_shade") / "services.yaml").read_text(
            encoding="utf-8"
        )
    )
    for name, spec in schema.items():
        selector = spec["fields"]["entry_id"]["selector"]
        assert selector == {"config_entry": {"integration": "spot_of_shade"}}, name


def test_the_attachment_name_is_safe_for_the_header() -> None:
    """The header gets a cleaned name; the file on disk keeps its own."""
    from custom_components.spot_of_shade.http import (
        attachment_name,
        content_disposition,
    )

    assert attachment_name("ost-2026-11-29.csv") == "ost-2026-11-29.csv"
    assert attachment_name("küste.csv") == "küste.csv"
    assert attachment_name('a"b.csv') == "ab.csv"
    assert attachment_name("a\nb.csv") == "ab.csv"
    assert attachment_name("a\\b.csv") == "ab.csv"
    assert attachment_name('"\n') == "spot_of_shade-export"

    assert (
        content_disposition("ost-2026-11-29.csv")
        == 'attachment; filename="ost-2026-11-29.csv"'
    )
    assert content_disposition("küste.csv") == (
        'attachment; filename="kuste.csv"; filename*=UTF-8\'\'k%C3%BCste.csv'
    )


def test_the_download_link_opts_out_of_the_frontend_router(monkeypatch) -> None:
    """Same-origin links are routed in-app unless the anchor has a target."""
    from custom_components.spot_of_shade import http as http_module

    monkeypatch.setattr(
        http_module,
        "absolute_url",
        lambda hass, url: "https://haus.example/api/spot_of_shade/export/x?token=a&b=1",
    )
    link = http_module.download_link(
        None, "a&b.csv", "/api/spot_of_shade/export/x"
    )
    assert link == (
        '<a href="https://haus.example/api/spot_of_shade/export/x?token=a&amp;b=1"'
        ' target="_blank">a&amp;b.csv</a>'
    )


def test_markdown_text_leaves_no_styling_characters() -> None:
    """A file name is text, not markup: marked would italicise the underscores."""
    from custom_components.spot_of_shade.http import markdown_text

    assert markdown_text("ost-2026.csv") == "ost-2026.csv"
    assert markdown_text("day_1*csv") == "day&#95;1&#42;csv"
    assert markdown_text("a[1]`x`.csv") == "a&#91;1&#93;&#96;x&#96;.csv"
    assert markdown_text("a&b.csv") == "a&amp;b.csv"


def test_both_exports_offer_a_download_placeholder() -> None:
    import json
    import pathlib

    base = pathlib.Path("custom_components/spot_of_shade")
    for name in ("strings.json", "translations/en.json", "translations/de.json"):
        data = json.loads((base / name).read_text(encoding="utf-8"))
        for reason in ("csv_exported", "horizon_exported"):
            assert "{download}" in data["options"]["abort"][reason], (name, reason)


async def test_store_payload_shape_is_frozen() -> None:
    """Stored files keep the codec name, grid dict and codec string shape."""
    from custom_components.spot_of_shade.data import SpotOfShadeData
    from custom_components.spot_of_shade.heatmap import NO_VALUE

    grid = Grid(
        azimuth_min=0,
        azimuth_span=2,
        elevation_min=0,
        elevation_max=1,
        cell_size=1,
    )
    payload = SpotOfShadeData._encode(
        (grid.as_dict(), [NO_VALUE, 500, 0, 7], [0, 2, 1, 4], {})
    )
    assert payload == {
        "data": {
            "codec": "u32u16-zlib-b64",
            "grid": {
                "azimuth_min": 0,
                "azimuth_span": 2,
                "elevation_min": 0,
                "elevation_max": 1,
                "cell_size": 1,
            },
            "payload": "eNr7/////y+MDGDADiaZGBgZWBgAbU0FAA==",
        },
        "stats": {},
    }


async def test_diagnostics_payload_keys_are_frozen(hass: HomeAssistant) -> None:
    """The diagnostics download keeps its keys when the config model changes."""
    from custom_components.spot_of_shade.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    entry = await _setup_entry(hass)
    payload = await async_get_config_entry_diagnostics(hass, entry)
    assert set(payload) == {
        "integration_version",
        "config",
        "labels",
        "crop",
        "location",
        "grid",
        "stats",
        "window",
        "extent",
        "suggestion",
        "progress",
        "import_running",
        "unsupported_unit",
        "data_version",
        "heartbeat",
        "domain",
    }
    assert set(payload["config"]) == {
        "name",
        "power_sensor",
        "max_power",
        "stale_after",
        "azimuth_min",
        "azimuth_max",
        "elevation_min",
        "cell_size",
        "image_scale",
        "location",
    }
    assert set(payload["crop"]) == {
        "mode",
        "azimuth_min",
        "azimuth_max",
        "elevation_min",
        "elevation_max",
    }


async def test_immediate_store_save_keeps_its_snapshot(
    hass: HomeAssistant, hass_storage, monkeypatch
) -> None:
    """The immediate save copies on the loop before encoding in the worker."""
    import asyncio

    from custom_components.spot_of_shade.codec import decode
    from custom_components.spot_of_shade.data import SpotOfShadeData

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    runtime.add_measurement(180, 30, 111, at=dt_util.utcnow())
    gate = BlockingGate()
    real_encode = SpotOfShadeData._encode

    monkeypatch.setattr(
        SpotOfShadeData, "_encode", staticmethod(gate.wrap(real_encode))
    )
    task = asyncio.create_task(runtime.data.async_save())
    try:
        await gate.wait_started(hass)
        runtime.add_measurement(180, 30, 999, at=dt_util.utcnow())
        assert runtime.data.heatmap.reference == 999
    finally:
        gate.release()
    await task
    stored = hass_storage["spot_of_shade.testentry"]["data"]
    maxima, _counts = decode(stored["data"]["payload"], runtime.data.grid.size)
    assert max(maxima) == 111


async def test_image_render_keeps_its_snapshot(
    hass: HomeAssistant, monkeypatch
) -> None:
    """A sample arriving during the PNG worker render does not enter the picture."""
    import asyncio

    from custom_components.spot_of_shade import image as image_module
    from custom_components.spot_of_shade.heatmap import Heatmap
    from custom_components.spot_of_shade.image import SpotOfShadeHeatmapImage

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    runtime.add_measurement(180, 30, 100, at=dt_util.utcnow())
    runtime.add_measurement(120, 20, 500, at=dt_util.utcnow())
    entity = SpotOfShadeHeatmapImage(runtime)
    entity.hass = hass
    snapshot = Heatmap.from_arrays(
        runtime.data.grid,
        list(runtime.data.heatmap.maxima),
        list(runtime.data.heatmap.counts),
    )
    expected = await hass.async_add_executor_job(
        image_module._render,
        snapshot,
        runtime.config.image_scale,
        runtime.config.labels,
        hass.config.language,
        runtime.window,
    )
    gate = BlockingGate()
    real_render = image_module._render
    monkeypatch.setattr(image_module, "_render", gate.wrap(real_render))
    task = asyncio.create_task(entity.async_image())
    try:
        await gate.wait_started(hass)
        runtime.add_measurement(180, 30, 900, at=dt_util.utcnow())
    finally:
        gate.release()
    assert await task == expected


async def test_csv_export_keeps_its_snapshot(
    hass: HomeAssistant, monkeypatch
) -> None:
    import asyncio

    from custom_components.spot_of_shade import export

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    runtime.add_measurement(180, 30, 111, at=dt_util.utcnow())
    gate = BlockingGate()
    real_csv = export.csv_bytes
    monkeypatch.setattr(export, "csv_bytes", gate.wrap(real_csv))
    task = asyncio.create_task(runtime.async_export_csv())
    try:
        await gate.wait_started(hass)
        runtime.add_measurement(180, 30, 999, at=dt_util.utcnow())
    finally:
        gate.release()
    _filename, url = await task
    ticket = runtime.export_ticket(url.split("token=", 1)[1])
    assert ticket is not None
    payload, _name = ticket.read()
    assert b"111" in payload
    assert b"999" not in payload


async def test_horizon_export_keeps_its_snapshot(
    hass: HomeAssistant, monkeypatch
) -> None:
    import asyncio

    from custom_components.spot_of_shade import export

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    for elevation in range(15, 60, 5):
        runtime.add_measurement(180, elevation, 500, at=dt_util.utcnow())
    expected = export.render_horizon(export.copy_heatmap(runtime.data.heatmap))
    assert expected is not None
    gate = BlockingGate()
    real_render = export.render_horizon
    monkeypatch.setattr(export, "render_horizon", gate.wrap(real_render))
    task = asyncio.create_task(runtime.async_export_horizon())
    try:
        await gate.wait_started(hass)
        runtime.add_measurement(100, 5, 500, at=dt_util.utcnow())
    finally:
        gate.release()
    summary, _filename, url = await task
    ticket = runtime.export_ticket(url.split("token=", 1)[1])
    assert ticket is not None
    payload, _name = ticket.read()
    assert summary == expected[0]
    assert payload == expected[1]


async def test_immediate_save_persists_a_newer_scheduled_snapshot(
    hass: HomeAssistant, hass_storage, monkeypatch
) -> None:
    """A live sample scheduled during an immediate save must not be lost."""
    import asyncio

    from custom_components.spot_of_shade.codec import decode
    from custom_components.spot_of_shade.data import SpotOfShadeData

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    data = runtime.data
    data.add_sample(180, 30, 111, at=dt_util.utcnow(), schedule_save=False)
    gate = BlockingGate()
    real_encode = SpotOfShadeData._encode
    monkeypatch.setattr(
        SpotOfShadeData, "_encode", staticmethod(gate.wrap(real_encode))
    )
    task = asyncio.create_task(data.async_save())
    try:
        await gate.wait_started(hass)
        # schedule_save=True is how the live sampler reports a new sample
        data.add_sample(181, 31, 222, at=dt_util.utcnow())
    finally:
        gate.release()
    await task
    stored = hass_storage["spot_of_shade.testentry"]["data"]
    maxima, _counts = decode(stored["data"]["payload"], data.grid.size)
    assert max(maxima) == 222
    assert data._store._delay_handle is None


async def test_remove_waits_for_a_running_delayed_store_write(
    hass: HomeAssistant, freezer, hass_storage, monkeypatch
) -> None:
    """Removing must not delete while a delayed write is still running."""
    import asyncio

    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    freezer.move_to("2026-06-21 12:00:00+00:00")
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    data = runtime.data
    data.add_sample(180, 30, 111, at=dt_util.utcnow(), schedule_save=False)
    release = asyncio.Event()
    started = asyncio.Event()
    real_write = data._store._async_write_data

    async def gated_write(payload):
        started.set()
        await release.wait()
        await real_write(payload)

    monkeypatch.setattr(data._store, "_async_write_data", gated_write)
    real_remove = data._store.async_remove

    async def locked_remove():
        # Home Assistant 2026.11+ acquires the write lock inside async_remove.
        async with data._store._write_lock:
            await real_remove()

    monkeypatch.setattr(data._store, "async_remove", locked_remove)
    data.async_schedule_save()
    freezer.tick(timedelta(seconds=61))
    async_fire_time_changed(hass, dt_util.utcnow())
    await started.wait()
    remove = asyncio.create_task(data.async_remove_store())
    try:
        await asyncio.sleep(0)
        assert not remove.done()
    finally:
        release.set()
    await asyncio.wait_for(remove, timeout=2)
    await hass.async_block_till_done()
    assert "spot_of_shade.testentry" not in hass_storage
