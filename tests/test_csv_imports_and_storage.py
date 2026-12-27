"""CSV imports, exports, reset and grid changes."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip(
    "pytest_homeassistant_custom_component",
    reason="install pytest-homeassistant-custom-component (see README)",
)

from datetime import datetime, timedelta

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from support import (
    ENTRY_DATA,
    NOON,
    _power,
    _setup_entry,
)

from custom_components.spot_of_shade.const import (
    CONF_AZIMUTH_MAX,
    CONF_AZIMUTH_MIN,
    CONF_CELL_SIZE,
    CONF_ELEVATION_MIN,
    CONF_LOCATION,
)

pytest_plugins = ["pytest_homeassistant_custom_component"]


@pytest.fixture(autouse=True)
def _enable_custom_integrations(enable_custom_integrations):
    """Let Home Assistant load our custom component."""
    yield


async def test_csv_import_derives_the_position_from_a_timestamp(
    hass: HomeAssistant, freezer
) -> None:
    """A one-column export from a time series database: timestamp and watt.

    The row times are built from "now", so the clock has to be frozen: run after
    sunset, the sun of that moment is below the grid and both rows are skipped -
    which is what this test did every evening.
    """
    freezer.move_to(NOON)
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data

    start = dt_util.utcnow().replace(minute=0, second=0, microsecond=0)
    import_dir = Path(hass.config.path("spot_of_shade", "imports"))
    import_dir.mkdir(parents=True, exist_ok=True)
    source = import_dir / "moments.csv"
    source.write_text(
        f"{start.isoformat()},420\n"
        f"{(start + timedelta(minutes=5)).isoformat()},380\n",
        encoding="utf-8",
    )

    await runtime.start_import_csv(source)
    await hass.async_block_till_done()
    for _ in range(100):
        if not runtime.import_running:
            break
        await hass.async_block_till_done()
    await hass.async_block_till_done()

    heatmap = runtime.data.heatmap
    assert heatmap.sample_count == 2
    index = runtime.grid.cell(*runtime.sun.at(start))
    assert index is not None
    assert heatmap.maxima[index] == 420
    record = runtime.data.stats.last_import
    assert record is not None
    assert record.derived_samples == 2


async def test_csv_import_can_fill_the_gaps_between_samples(
    hass: HomeAssistant,
) -> None:
    """Two hourly values: two dots, or the arc the sun covered between them."""
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data

    # daylight, so the arc has cells to fill
    start = datetime(2026, 6, 21, 10, 0, tzinfo=dt_util.UTC)
    import_dir = Path(hass.config.path("spot_of_shade", "imports"))
    import_dir.mkdir(parents=True, exist_ok=True)
    source = import_dir / "hourly.csv"
    source.write_text(
        f"{start.isoformat()},420\n"
        f"{(start + timedelta(hours=1)).isoformat()},420\n",
        encoding="utf-8",
    )

    async def run(**kwargs) -> int:
        await runtime.start_import_csv(source, **kwargs)
        await hass.async_block_till_done()
        for _ in range(100):
            if not runtime.import_running:
                break
            await hass.async_block_till_done()
        await hass.async_block_till_done()
        return runtime.data.heatmap.sample_count

    assert await run() == 2
    assert runtime.data.stats.last_import is not None
    assert runtime.data.stats.last_import.spread_cells == 0

    runtime.data.reset()
    filled = await run(spread_gaps=True)
    assert filled > 5
    record = runtime.data.stats.last_import
    assert record is not None
    # the counters must agree with what is in the heatmap: the last row is merged
    # before the record is built, and the arc is counted as itself
    assert record.raw_samples == filled
    assert record.derived_samples == 2
    assert record.spread_cells == filled - 2
    assert record.to_dict()["counts"]["csv"]["cells_written"] == filled


async def test_csv_spread_covers_a_ten_minute_arc_and_does_not_spread_zero(
    hass: HomeAssistant,
) -> None:
    """A 10-minute Chronograf-style row set on a 1 degree grid.

    The arc between 11:00 and 11:10 must cover every cell the sun crossed; the
    0 W row at 11:10 is a measured dot, not a dark arc towards 11:20.
    """
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    start = datetime(2026, 6, 21, 11, 0, tzinfo=dt_util.UTC)
    middle = start + timedelta(minutes=10)
    end = start + timedelta(minutes=20)
    import_dir = Path(hass.config.path("spot_of_shade", "imports"))
    import_dir.mkdir(parents=True, exist_ok=True)
    source = import_dir / "ten-minutes.csv"
    lines = []
    moment = start
    while moment <= end:
        for minute in range(10):
            row_time = moment + timedelta(minutes=minute)
            if row_time > end:
                break
            if row_time in (start, middle, end):
                watt = 0 if row_time == middle else 500
                lines.append(f'"{row_time.isoformat()}","{watt}"')
            else:
                lines.append(f'"{row_time.isoformat()}",')
        moment += timedelta(minutes=10)
    source.write_text(
        '"time","W.mean_value"\n' + "\n".join(lines) + "\n",
        encoding="utf-8",
    )

    await runtime.start_import_csv(
        source, spread_gaps=True, fill_only=True, reset_first=True
    )
    await hass.async_block_till_done()
    for _ in range(100):
        if not runtime.import_running:
            break
        await hass.async_block_till_done()
    await hass.async_block_till_done()

    heatmap = runtime.data.heatmap
    expected: set[int] = set()
    sample = start
    while sample < middle:
        index = runtime.grid.cell(*runtime.sun.at(sample))
        if index is not None:
            expected.add(index)
        sample += timedelta(seconds=1)
    for point in (middle, end):
        index = runtime.grid.cell(*runtime.sun.at(point))
        assert index is not None
        expected.add(index)
    actual = {index for index, count in enumerate(heatmap.counts) if count}
    assert actual == expected


async def test_csv_direct_low_sample_does_not_block_later_higher_spread(
    hass: HomeAssistant,
) -> None:
    """A low direct 41 W sample must not freeze cell 190/53 at 41 W."""
    entry = await _setup_entry(
        hass,
        {
            **ENTRY_DATA,
            CONF_LOCATION: {"latitude": 49.0239, "longitude": 8.3908},
            CONF_ELEVATION_MIN: -90,
        },
    )
    runtime = entry.runtime_data
    import_dir = Path(hass.config.path("spot_of_shade", "imports"))
    import_dir.mkdir(parents=True, exist_ok=True)
    source = import_dir / "april-days.csv"
    source.write_text(
        '"2026-04-21T13:41:00+02:00","36"\n'
        '"2026-04-21T13:51:00+02:00","41"\n'
        '"2026-04-21T14:01:00+02:00","63"\n'
        '"2026-04-22T13:42:00+02:00","695"\n'
        '"2026-04-22T13:52:00+02:00","720"\n'
        '"2026-04-23T13:43:00+02:00","713"\n'
        '"2026-04-23T13:53:00+02:00","726"\n',
        encoding="utf-8",
    )

    await runtime.start_import_csv(
        source, spread_gaps=True, fill_only=True, reset_first=True
    )
    await hass.async_block_till_done()
    for _ in range(100):
        if not runtime.import_running:
            break
        await hass.async_block_till_done()
    await hass.async_block_till_done()

    heatmap = runtime.data.heatmap
    target = runtime.grid.cell(190, 53)
    assert target is not None
    assert heatmap.maxima[target] == 713
    assert heatmap.counts[target] == 4


async def test_the_import_never_paints_below_the_horizon(
    hass: HomeAssistant,
) -> None:
    """A value spread into the twilight would stay there forever."""
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data

    # sunset at this latitude and date is around 19:25 UTC
    start = datetime(2026, 6, 21, 19, 0, tzinfo=dt_util.UTC)
    import_dir = Path(hass.config.path("spot_of_shade", "imports"))
    import_dir.mkdir(parents=True, exist_ok=True)
    source = import_dir / "sunset.csv"
    source.write_text(
        f"{start.isoformat()},300\n"
        f"{(start + timedelta(minutes=90)).isoformat()},120\n",
        encoding="utf-8",
    )

    await runtime.start_import_csv(source, spread_gaps=True)
    await hass.async_block_till_done()
    for _ in range(100):
        if not runtime.import_running:
            break
        await hass.async_block_till_done()
    await hass.async_block_till_done()

    heatmap = runtime.data.heatmap
    filled = [i for i, count in enumerate(heatmap.counts) if count]
    assert filled  # the 19:00 value plus its arc
    assert all(runtime.grid.coordinates(i)[1] >= 0 for i in filled)


async def test_a_csv_import_plans_sun_positions_off_the_event_loop(
    hass: HomeAssistant, monkeypatch
) -> None:
    """The expensive sun math must not run as a synchronous loop task."""
    import asyncio
    import threading

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    loop_thread = threading.get_ident()
    seen: list[int] = []
    original = runtime.sun.at

    def recording(when):
        seen.append(threading.get_ident())
        return original(when)

    monkeypatch.setattr(runtime.sun, "at", recording)
    start = datetime(2026, 6, 21, 10, 0, tzinfo=dt_util.UTC)
    import_dir = Path(hass.config.path("spot_of_shade", "imports"))
    import_dir.mkdir(parents=True, exist_ok=True)
    source = import_dir / "moments.csv"
    source.write_text(
        "\n".join(
            f"{start + timedelta(minutes=5 * step)},420"
            for step in range(3)
        )
        + "\n",
        encoding="utf-8",
    )

    await runtime.start_import_csv(source, spread_gaps=True)
    for _ in range(500):
        if not runtime.import_running:
            break
        await asyncio.sleep(0.005)

    assert not runtime.import_running
    assert runtime.data.heatmap.sample_count > 3
    assert seen
    assert loop_thread not in seen


async def test_cancelling_an_import_does_not_wait_for_the_planner(
    hass: HomeAssistant, monkeypatch
) -> None:
    """A cancelled import returns while its worker still plans a discarded batch."""
    import asyncio
    import threading

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    started = threading.Event()
    release = threading.Event()
    original = runtime.sun.at

    def gated(when):
        started.set()
        release.wait(5)
        return original(when)

    monkeypatch.setattr(runtime.sun, "at", gated)
    start = datetime(2026, 6, 21, 10, 0, tzinfo=dt_util.UTC)
    import_dir = Path(hass.config.path("spot_of_shade", "imports"))
    import_dir.mkdir(parents=True, exist_ok=True)
    source = import_dir / "cancelled.csv"
    source.write_text(f"{start.isoformat()},420\n", encoding="utf-8")

    await runtime.start_import_csv(source)
    for _ in range(500):
        if started.is_set():
            break
        await asyncio.sleep(0.005)
    assert started.is_set()

    try:
        await asyncio.wait_for(runtime.imports.async_cancel(), timeout=2)
    finally:
        release.set()
        await asyncio.sleep(0.05)

    assert not runtime.import_running
    assert runtime.imports.progress == {"phase": "cancelled"}


async def test_spread_gaps_does_nothing_without_timestamps(
    hass: HomeAssistant,
) -> None:
    """The help says it is pointless there; prove it instead of assuming."""
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    import_dir = Path(hass.config.path("spot_of_shade", "imports"))
    import_dir.mkdir(parents=True, exist_ok=True)
    source = import_dir / "places.csv"
    source.write_text("180,30,420\n181,31,410\n", encoding="utf-8")

    await runtime.start_import_csv(source, spread_gaps=True)
    await hass.async_block_till_done()
    for _ in range(100):
        if not runtime.import_running:
            break
        await hass.async_block_till_done()
    await hass.async_block_till_done()

    assert runtime.data.heatmap.sample_count == 2
    record = runtime.data.stats.last_import
    assert record is not None and record.spread_cells == 0


async def test_csv_import_and_export(hass: HomeAssistant, tmp_path) -> None:
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data

    source = tmp_path / "test.csv"
    source.write_text(
        "azimuth,elevation,watt\n180,30,120\n180,30,90\n190,20,300\n",
        encoding="utf-8",
    )

    await runtime.start_import_csv(source)
    await hass.async_block_till_done()
    for _ in range(100):
        if not runtime.import_running:
            break
        await hass.async_block_till_done()
    await hass.async_block_till_done()

    heatmap = runtime.data.heatmap
    assert heatmap.filled_cells == 2
    assert heatmap.reference == 300
    assert heatmap.sample_count == 3

    response = await runtime.async_export_csv()
    assert isinstance(response, tuple) and len(response) == 2
    filename, url = response
    assert filename == "ost-heatmap.csv"
    assert url.startswith("/api/spot_of_shade/export/")
    assert "token=" in url
    ticket = runtime.export_ticket(url.split("token=", 1)[1])
    assert ticket is not None
    payload, name = ticket.read()
    assert name == filename
    lines = payload.decode("utf-8").splitlines()
    assert lines[0] == "azimuth,elevation,watt,count"
    assert len(lines) == 3
    assert not Path(hass.config.path("spot_of_shade", "exports")).exists()


async def test_csv_downloads_use_a_simple_name_and_retire_the_old_link(
    hass: HomeAssistant, freezer
) -> None:
    """A second export keeps the simple name; the client resolves collisions."""
    freezer.move_to(NOON)
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data

    first_name, first_url = await runtime.async_export_csv()
    second_name, second_url = await runtime.async_export_csv()
    assert first_name == second_name == "ost-heatmap.csv"
    assert runtime.export_ticket(first_url.split("token=", 1)[1]) is None
    assert runtime.export_ticket(second_url.split("token=", 1)[1]) is not None


async def test_reset_clears_data(hass: HomeAssistant, freezer) -> None:
    freezer.move_to(NOON)
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    freezer.tick(timedelta(seconds=1))
    hass.states.async_set("sensor.pv", "500", _power(500))
    await hass.async_block_till_done()
    assert runtime.data.heatmap.filled_cells == 1

    assert runtime.reset() is True
    assert runtime.data.heatmap.filled_cells == 0
    assert runtime.data.heatmap.reference == -1


async def test_regrid_on_configuration_change(
    hass: HomeAssistant, freezer
) -> None:
    freezer.move_to(NOON)
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    freezer.tick(timedelta(seconds=1))
    hass.states.async_set("sensor.pv", "700", _power(700))
    await hass.async_block_till_done()
    await runtime.data.async_save()

    new_data = dict(ENTRY_DATA)
    new_data[CONF_CELL_SIZE] = 3
    hass.config_entries.async_update_entry(entry, data=new_data)
    await hass.async_block_till_done()

    for _ in range(50):
        current = entry.runtime_data
        if current is not None and current.data.heatmap.grid.cell_size == 3:
            break
        await hass.async_block_till_done()

    runtime = entry.runtime_data
    assert entry.state is ConfigEntryState.LOADED
    assert runtime.data.heatmap.grid.cell_size == 3
    assert runtime.data.heatmap.filled_cells == 1
    assert runtime.data.heatmap.reference == 700


async def test_wrapping_bounds(hass: HomeAssistant) -> None:
    data = dict(ENTRY_DATA)
    data[CONF_AZIMUTH_MIN] = 300
    data[CONF_AZIMUTH_MAX] = 60
    entry = await _setup_entry(hass, data)
    runtime = entry.runtime_data
    assert runtime.data.heatmap.grid.columns == 120

    # a sample outside the arc must not be recorded
    runtime.add_measurement(180, 30, 500)
    assert runtime.data.heatmap.filled_cells == 0

    runtime.add_measurement(10, 30, 500)  # inside, after the wrap
    assert runtime.data.heatmap.filled_cells == 1


async def test_deep_elevation_window(hass: HomeAssistant) -> None:
    data = dict(ENTRY_DATA)
    data[CONF_ELEVATION_MIN] = -90
    entry = await _setup_entry(hass, data)
    grid = entry.runtime_data.data.heatmap.grid
    assert grid.rows == 181
    assert grid.size == 360 * 181
