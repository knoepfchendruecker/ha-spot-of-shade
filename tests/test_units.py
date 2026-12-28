"""Unit tests for helpers the integration tests only reach indirectly."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip(
    "pytest_homeassistant_custom_component",
    reason="install pytest-homeassistant-custom-component (see README)",
)

from custom_components.spot_of_shade import data as data_module
from custom_components.spot_of_shade import messages, values
from custom_components.spot_of_shade.codec import encode
from custom_components.spot_of_shade.data import SpotOfShadeData
from custom_components.spot_of_shade.heatmap import Grid
from custom_components.spot_of_shade.sunpos import SunPositioner

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)


# -- messages ----------------------------------------------------------------


async def test_messages_fall_back_to_english(hass) -> None:
    hass.config.language = "zz"
    title = await messages.title(hass, "import_finished_history", name="Ost")
    assert title == "Spot of Shade import finished for Ost"
    # the missing language is remembered instead of probing the file again
    assert ("notifications", "zz") in messages._state(hass)["missing"]


async def test_messages_try_the_base_language(hass) -> None:
    hass.config.language = "de_DE"
    title = await messages.title(hass, "import_finished_history", name="Ost")
    assert "Ost" in title and "abgeschlossen" in title


async def test_messages_without_any_translation(hass, tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(messages, "TRANSLATION_DIR", tmp_path)
    monkeypatch.setattr(messages, "NOTIFICATION_DIR", tmp_path)
    hass.config.language = "zz"
    assert await messages.message(hass, "import_finished_history") == ""
    assert await messages.title(hass, "import_finished_history") == "Spot of Shade"
    assert await messages.exception(hass, "unit_unknown") == "unit_unknown"


async def test_messages_ignore_a_damaged_file(hass, tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(messages, "TRANSLATION_DIR", tmp_path)
    monkeypatch.setattr(messages, "NOTIFICATION_DIR", tmp_path)
    (tmp_path / "xx.json").write_text("not json", encoding="utf-8")
    (tmp_path / "yy.json").write_text("[]", encoding="utf-8")
    hass.config.language = "xx"
    assert await messages.message(hass, "import_finished_history") == ""
    hass.config.language = "yy"
    assert await messages.message(hass, "import_finished_history") == ""


def test_format_keeps_a_text_with_wrong_placeholders(caplog) -> None:
    with caplog.at_level("WARNING", logger="custom_components.spot_of_shade.messages"):
        assert messages._format("hi {name}", "k", {}) == "hi {name}"
    assert "Placeholders" in caplog.text


# -- values ------------------------------------------------------------------


def _power_state(state: str, unit: str | None) -> SimpleNamespace:
    return SimpleNamespace(
        state=state,
        entity_id="sensor.pv",
        attributes={"unit_of_measurement": unit},
    )


def test_power_to_watts_refuses_unknown_input() -> None:
    reported: set[str] = set()
    assert values.power_to_watts(None, reported) is None
    assert values.power_to_watts(_power_state("1.5", "MW"), reported) is None
    # the warning is not repeated for a unit already reported
    assert values.power_to_watts(_power_state("1.5", "MW"), reported) is None
    assert "MW" in reported
    assert values.power_to_watts(_power_state("many", "W"), reported) is None
    assert values.power_to_watts(_power_state("nan", "W"), reported) is None
    assert values.power_to_watts(_power_state("2", "kW"), reported) == 2000.0
    assert values.power_to_watts(_power_state("2", None), reported) == 2.0


def test_unreadable_store_backups_do_not_overwrite_each_other(
    tmp_path, monkeypatch
) -> None:
    from datetime import UTC, datetime

    from custom_components.spot_of_shade import data as data_module

    fixed = datetime(2026, 1, 2, 3, 4, 5, 123456, tzinfo=UTC)

    class FakeTime:
        @staticmethod
        def utcnow():
            return fixed

    monkeypatch.setattr(data_module, "dt_util", FakeTime)
    path = tmp_path / "spot_of_shade.test"
    path.write_text("not a heatmap", encoding="utf-8")

    first = data_module._backup_unreadable_store(path)
    second = data_module._backup_unreadable_store(path)

    assert first != second
    assert first.read_text(encoding="utf-8") == "not a heatmap"
    assert second.read_text(encoding="utf-8") == "not a heatmap"


def test_state_timestamp_reads_every_shape() -> None:
    assert values.state_timestamp({"timestamp": NOW}) == NOW
    assert values.state_timestamp({"last_changed": int(NOW.timestamp())}) == NOW
    assert values.state_timestamp({"last_updated": NOW.isoformat()}) == NOW
    assert values.state_timestamp({"state": "1"}) is None


# -- data --------------------------------------------------------------------


class _Store:
    def __init__(self, stored=None) -> None:
        self.stored = stored
        self.saved = None
        self.removed = False

    async def async_load(self):
        return self.stored

    async def async_save(self, payload) -> None:
        self.saved = payload

    async def async_remove(self) -> None:
        self.removed = True

    def async_delay_save(self, function, delay) -> None:
        self.delayed = True


async def _loaded(hass, stored, grid=None):
    store = _Store(stored)
    model = SpotOfShadeData(hass, "entry", grid or Grid())
    model._store = store
    await model.async_load(grid or Grid())
    return model, store


async def test_the_store_ignores_every_damaged_payload(hass) -> None:
    grid = Grid()
    valid = {
        "codec": "u32u16-zlib-b64",
        "grid": grid.as_dict(),
        "payload": encode([-1] * grid.size, [0] * grid.size),
    }
    payloads = [
        {"data": []},
        {"data": {"codec": "other"}},
        {"data": {"codec": valid["codec"], "grid": []}},
        {"data": {"codec": valid["codec"], "grid": valid["grid"], "payload": 1}},
        {"data": {"codec": valid["codec"], "grid": valid["grid"], "payload": "!!!"}},
    ]
    for payload in payloads:
        model, _ = await _loaded(hass, payload, grid)
        assert model.heatmap.filled_cells == 0


async def test_the_store_remaps_and_restores_stats(hass) -> None:
    stored_grid = Grid(cell_size=2)
    heat = data_module.Heatmap.empty(stored_grid)
    heat.add(180, 20, 500)
    stored = {
        "data": {
            "codec": "u32u16-zlib-b64",
            "grid": stored_grid.as_dict(),
            "payload": encode(heat.maxima, heat.counts),
        },
        "stats": {"samples": 7},
    }
    model, store = await _loaded(hass, stored, Grid(cell_size=1))
    assert model.heatmap.filled_cells == 1
    assert model.stats.samples == 7


async def test_regrid_reset_and_analysis(hass) -> None:
    model = SpotOfShadeData(hass, "entry", Grid())
    store = _Store()
    model._store = store
    assert model.regrid(Grid()) is False
    assert model.regrid(Grid(cell_size=3)) is True
    assert model.pixel_version == 1
    assert model.reset() is False
    model.record_analysis({"sample_count": 1})
    assert model.stats.analysis == {"sample_count": 1}
    await model.async_remove_store()
    assert store.removed is True


# -- sun position ------------------------------------------------------------


def test_the_observer_is_exposed() -> None:
    observer = SunPositioner(49.0, 8.4).observer
    assert observer.latitude == 49.0
    assert observer.longitude == 8.4


def test_the_stale_threshold_takes_only_the_offered_values() -> None:
    from custom_components.spot_of_shade.model import SpotOfShadeConfig

    base = {
        "power_sensor": "sensor.pv",
        "location": {"latitude": 52.46, "longitude": 13.32},
    }
    assert SpotOfShadeConfig.from_dict(base).stale_after == 72
    assert SpotOfShadeConfig.from_dict({**base, "stale_after": 72}).stale_after == 72
    assert SpotOfShadeConfig.from_dict({**base, "stale_after": 336}).stale_after == 336
    config = SpotOfShadeConfig.from_dict({**base, "stale_after": "168"})
    assert config.stale_after == 168
    assert SpotOfShadeConfig.from_dict({**base, "stale_after": 0}).stale_after == 0
    # a stored value the form never offered falls back instead of failing setup
    assert SpotOfShadeConfig.from_dict({**base, "stale_after": 5}).stale_after == 72
    config = SpotOfShadeConfig.from_dict({**base, "stale_after": "weekly"})
    assert config.stale_after == 72


async def test_the_analysis_reads_the_cadence(hass, monkeypatch) -> None:
    from custom_components.spot_of_shade import analysis
    from custom_components.spot_of_shade.model import SpotOfShadeConfig

    config = SpotOfShadeConfig.from_dict(
        {
            "power_sensor": "sensor.pv",
            "location": {"latitude": 52.46, "longitude": 13.32},
        }
    )

    async def stamps(*args, **kwargs):
        return [NOW - timedelta(minutes=1), NOW]

    monkeypatch.setattr(analysis, "async_collect_timestamps", stamps)
    result = await analysis.async_analyze(hass, config, days=1)
    assert result is not None
    assert result.sample_count == 2

    async def boom(*args, **kwargs):
        raise RuntimeError("recorder down")

    monkeypatch.setattr(analysis, "async_collect_timestamps", boom)
    assert await analysis.async_analyze(hass, config, days=1) is None


def test_parse_start_takes_every_shape() -> None:
    from datetime import date as date_type
    from zoneinfo import ZoneInfo

    from custom_components.spot_of_shade.backfill import parse_start

    assert parse_start(NOW) == NOW
    assert parse_start(date_type(2026, 11, 29)) == datetime(
        2026, 11, 29, tzinfo=UTC
    )
    assert parse_start("2026-11-29T12:00:00+00:00") == NOW
    assert parse_start("2026-11-29") == datetime(2026, 11, 29, tzinfo=UTC)
    # A plain date is the local calendar day of the instance.
    berlin = ZoneInfo("Europe/Berlin")
    assert parse_start("2026-11-29", berlin) == datetime(
        2026, 11, 28, 23, 0, tzinfo=UTC
    )
    assert parse_start(date_type(2026, 11, 29), berlin) == datetime(
        2026, 11, 28, 23, 0, tzinfo=UTC
    )
    # An explicit timestamp keeps its own zone.
    assert parse_start("2026-11-29T00:00:00+01:00", berlin) == datetime(
        2026, 11, 28, 23, 0, tzinfo=UTC
    )
    with pytest.raises(ValueError):
        parse_start(None)
    with pytest.raises(ValueError):
        parse_start("not a date")


def test_parse_start_reads_naive_timestamps_as_utc() -> None:
    """A timestamp without a zone never inherits the instance zone."""
    from datetime import date as date_type
    from zoneinfo import ZoneInfo

    from homeassistant.util import dt as dt_util

    from custom_components.spot_of_shade.backfill import parse_start

    berlin = ZoneInfo("Europe/Berlin")
    previous = dt_util.DEFAULT_TIME_ZONE
    dt_util.set_default_time_zone(berlin)
    try:
        naive = datetime(2026, 11, 29, 12, 0)
        assert parse_start(naive) == NOW
        assert parse_start("2026-11-29T12:00:00") == NOW
        # an explicit date still takes the caller's time zone, or UTC without one
        assert parse_start("2026-11-29", berlin) == datetime(
            2026, 11, 28, 23, 0, tzinfo=UTC
        )
        assert parse_start(date_type(2026, 11, 29)) == datetime(
            2026, 11, 29, tzinfo=UTC
        )
    finally:
        dt_util.set_default_time_zone(previous)


def test_slugify_collapses_and_falls_back() -> None:
    from custom_components.spot_of_shade.backfill import slugify

    assert slugify("Ost  Dach!") == "ost-dach"
    assert slugify("--") == "spot-of-shade"


def _ingest(**kwargs):
    from custom_components.spot_of_shade.backfill import Ingest
    from custom_components.spot_of_shade.heatmap import Grid

    writes = []

    def add(azimuth, elevation, watt, **rest):
        writes.append((azimuth, elevation, watt))
        return True

    return Ingest(Grid(), sun=lambda at: (180, 30), add=add, **kwargs), writes


def test_ingest_merges_one_value_and_one_hour() -> None:
    ingest, writes = _ingest()
    assert ingest.merge_hour(NOW, 50, spread=False) == (1, "ok", 0)
    assert writes

    ingest, writes = _ingest(filled=lambda cell: True)
    assert ingest.merge_hour(NOW, 50, spread=False) == (0, "ok", 1)

    ingest, _ = _ingest(max_power=100)
    assert ingest.merge_hour(NOW, 500, spread=False) == (0, "limit", 0)


def test_ingest_spreads_an_hour_over_the_arc() -> None:
    ingest, writes = _ingest()
    written, verdict, skipped = ingest.merge_hour(NOW, 50, spread=True)
    assert verdict == "ok"
    assert written >= 1
    assert skipped == 0

    # every arc cell above the limit: the hour is a limit, not production
    ingest, _ = _ingest(max_power=1)
    written, verdict, _skipped = ingest.merge_hour(NOW, 50, spread=True)
    assert (written, verdict) == (0, "limit")


def test_ingest_merge_span_stops_at_the_gap() -> None:
    ingest, writes = _ingest()
    assert ingest.merge_span(NOW, None, 50) == (1, 0, "ok")
    written, arc, verdict = ingest.merge_span(
        NOW, NOW + timedelta(minutes=20), 50
    )
    assert (written, arc, verdict) == (1, 0, "ok")

    # below the horizon: the arc writes nothing
    from custom_components.spot_of_shade.backfill import Ingest
    from custom_components.spot_of_shade.heatmap import Grid

    below = Ingest(Grid(), sun=lambda at: (180, -50), add=lambda *a, **k: True)
    written, arc, verdict = below.merge_span(
        NOW, NOW + timedelta(minutes=20), 50
    )
    assert (written, arc, verdict) == (0, 0, "outside")


def test_copying_an_upload_lands_in_the_temp_directory(tmp_path) -> None:
    import tempfile

    from custom_components.spot_of_shade.backfill import _copy_upload

    source = tmp_path / "upload.csv"
    source.write_text("180,30,500\n", encoding="utf-8")
    first = _copy_upload(source)
    second = _copy_upload(source)
    try:
        assert first.exists() and second.exists()
        assert first != second
        assert first.name.startswith("spot_of_shade-import-")
        assert first.name.endswith(".csv")
        assert first.resolve().parent == Path(tempfile.gettempdir()).resolve()
        assert first.read_text(encoding="utf-8") == "180,30,500\n"
    finally:
        first.unlink(missing_ok=True)
        second.unlink(missing_ok=True)



async def test_import_csv_refuses_a_missing_or_unreadable_file(
    hass, tmp_path
) -> None:
    from custom_components.spot_of_shade.backfill import async_import_csv
    from custom_components.spot_of_shade.errors import BackfillError
    from custom_components.spot_of_shade.heatmap import Grid

    runtime = SimpleNamespace(
        hass=hass,
        grid=Grid(),
        sun=SimpleNamespace(at=lambda at: (180, 30)),
        add_measurement=lambda *args, **kwargs: True,
        add_estimate=lambda *args, **kwargs: True,
        config=SimpleNamespace(max_power=0, power_sensor="sensor.pv"),
        data=SimpleNamespace(reset=lambda: False, record_import=lambda record: None),
        async_notify=lambda: None,
    )

    with pytest.raises(BackfillError) as caught:
        await async_import_csv(runtime, tmp_path / "missing.csv")
    assert caught.value.translation_key == "file_missing"

    with pytest.raises(BackfillError) as caught:
        await async_import_csv(runtime, tmp_path)
    assert caught.value.translation_key == "file_unreadable"


async def test_import_csv_counts_outside_and_over_limit(hass, tmp_path) -> None:
    from custom_components.spot_of_shade.backfill import async_import_csv
    from custom_components.spot_of_shade.heatmap import Grid

    runtime = SimpleNamespace(
        hass=hass,
        grid=Grid.from_bounds(
            azimuth_min=0, azimuth_max=180, elevation_min=-5, cell_size=1
        ),
        sun=SimpleNamespace(at=lambda at: (180, 30)),
        add_measurement=lambda *args, **kwargs: True,
        add_estimate=lambda *args, **kwargs: True,
        config=SimpleNamespace(max_power=100, power_sensor="sensor.pv"),
        data=SimpleNamespace(reset=lambda: False, record_import=lambda record: None),
        async_notify=lambda: None,
    )
    path = tmp_path / "rows.csv"
    path.write_text("200,30,10\n90,30,500\n90,30,50\n", encoding="utf-8")
    summary = await async_import_csv(runtime, path, fill_only=False)
    assert summary["counts"]["csv"]["outside"] == 1
    assert summary["counts"]["csv"]["limit"] == 1
    assert summary["counts"]["csv"]["cells_written"] == 1
    # A positional file without timestamps has no row_times.
    assert "row_times" not in summary


async def test_import_csv_records_row_times_only_when_present(hass, tmp_path) -> None:
    from custom_components.spot_of_shade.backfill import async_import_csv
    from custom_components.spot_of_shade.heatmap import Grid

    runtime = SimpleNamespace(
        hass=hass,
        grid=Grid(),
        sun=SimpleNamespace(at=lambda at: (180, 30)),
        add_measurement=lambda *args, **kwargs: True,
        add_estimate=lambda *args, **kwargs: True,
        config=SimpleNamespace(max_power=0, power_sensor="sensor.pv"),
        data=SimpleNamespace(reset=lambda: False, record_import=lambda record: None),
        async_notify=lambda: None,
    )
    path = tmp_path / "times.csv"
    path.write_text(
        "2026-06-01T02:00:00Z,10\n"
        "2026-06-01T01:00:00Z,20\n"
        "90,30,30\n",
        encoding="utf-8",
    )
    summary = await async_import_csv(runtime, path, fill_only=False)
    assert summary["row_times"] == {
        "first": "2026-06-01T01:00:00+00:00",
        "last": "2026-06-01T02:00:00+00:00",
    }
    assert summary["counts"]["csv"]["rows_parsed"] == 3
    assert summary["counts"]["csv"]["rows_derived"] == 2
