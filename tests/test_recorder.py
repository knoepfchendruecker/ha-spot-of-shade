"""Unit tests for the recorder helpers.

The integration tests reach these through the harness; these call them directly
so the error branches (damaged rows, missing units, a recorder that is not
loaded) are covered without a database.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

pytest.importorskip(
    "pytest_homeassistant_custom_component",
    reason="install pytest-homeassistant-custom-component (see README)",
)


from custom_components.spot_of_shade import recorder
from custom_components.spot_of_shade.const import RECORDER_DOMAIN
from custom_components.spot_of_shade.errors import BackfillError

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)


def _hass(recorder_loaded: bool = True) -> SimpleNamespace:
    """Only the two attributes these helpers touch."""
    components = {RECORDER_DOMAIN} if recorder_loaded else set()
    return SimpleNamespace(config=SimpleNamespace(components=components))


class _Instance:
    """The slice of the recorder instance the helpers use."""

    def __init__(self, keep_days=None, statistics=None) -> None:
        self.keep_days = keep_days
        self.statistics = statistics

    async def async_add_executor_job(self, function, *args):
        return function(*args)


def test_recorder_available_reads_the_components() -> None:
    assert recorder.recorder_available(_hass()) is True
    assert recorder.recorder_available(_hass(False)) is False


def test_validate_import_window_refuses_without_a_recorder() -> None:
    with pytest.raises(BackfillError) as caught:
        recorder.validate_import_window(_hass(False), NOW)
    assert caught.value.translation_key == "recorder_unavailable"


def test_validate_import_window_clamps_and_rejects(freezer) -> None:
    freezer.move_to(NOW)
    start, end = recorder.validate_import_window(
        _hass(), NOW - timedelta(days=1)
    )
    assert start == NOW - timedelta(days=1)
    assert end == NOW

    clamped, _ = recorder.validate_import_window(
        _hass(), NOW - timedelta(days=recorder.MAX_HISTORY_DAYS + 10)
    )
    assert clamped == NOW - timedelta(days=recorder.MAX_HISTORY_DAYS)

    with pytest.raises(BackfillError) as caught:
        recorder.validate_import_window(_hass(), NOW, NOW)
    assert caught.value.translation_key == "invalid_range"


def test_purge_keep_days_variants(monkeypatch) -> None:
    import homeassistant.components.recorder as ha_recorder

    assert recorder.purge_keep_days(_hass(False)) is None

    for keep_days, expected in ((10, 10), ("7", 7), (None, None), ("x", None)):
        monkeypatch.setattr(
            ha_recorder,
            "get_instance",
            lambda hass, value=keep_days: _Instance(keep_days=value),
        )
        assert recorder.purge_keep_days(_hass()) == expected


def test_as_datetime_takes_every_recorded_shape() -> None:
    assert recorder._as_datetime(None) is None
    assert recorder._as_datetime(NOW) == NOW
    assert recorder._as_datetime(datetime(2026, 11, 29, 12, 0)) == NOW
    assert recorder._as_datetime(int(NOW.timestamp())) == NOW
    assert recorder._as_datetime(int(NOW.timestamp() * 1000)) == NOW
    assert recorder._as_datetime(NOW.isoformat()) == NOW
    assert recorder._as_datetime("not a date") is None
    assert recorder._as_datetime(["2026-11-29"]) is None


def test_statistics_point_places_the_value_in_the_middle() -> None:
    middle = recorder.statistics_point(
        {"start": NOW, "end": NOW + timedelta(hours=1), "max": 500}
    )
    assert middle == (NOW + timedelta(minutes=30), 500.0)

    # no end: the bucket is still placed at the middle of the hour
    assert recorder.statistics_point({"start": NOW, "mean": 250}) == (
        NOW + timedelta(minutes=30),
        250.0,
    )
    # max wins over mean
    assert recorder.statistics_point({"start": NOW, "max": 1, "mean": 2})[1] == 1.0
    # epoch in milliseconds, as the recorder stores it
    assert recorder.statistics_point(
        {"start": int(NOW.timestamp() * 1000), "max": 1}
    )[0] == NOW + timedelta(minutes=30)
    assert recorder.statistics_point({"start": NOW, "max": math.inf}) is None
    assert recorder.statistics_point({"start": NOW, "max": "many"}) is None
    assert recorder.statistics_point({"start": NOW}) is None
    assert recorder.statistics_point({"max": 1}) is None


def test_chunk_ranges_cuts_days() -> None:
    end = NOW + timedelta(days=2, hours=5)
    chunks = list(recorder.chunk_ranges(NOW, end))
    assert chunks[0] == (NOW, NOW + timedelta(days=1))
    assert chunks[-1][1] == end
    assert chunks[-1][0] < end
    assert list(recorder.chunk_ranges(NOW, NOW)) == []


def test_query_raw_states_uses_the_entity_key_or_the_first_bucket(
    monkeypatch,
) -> None:
    import homeassistant.components.recorder.history as history

    def answer(result):
        monkeypatch.setattr(
            history, "state_changes_during_period", lambda *args, **kwargs: result
        )
        return recorder._query_raw_states(_hass(), "sensor.pv", NOW, NOW)

    assert answer({"sensor.pv": [1, 2]}) == [1, 2]
    assert answer({"SENSOR.PV": [3]}) == [3]
    assert answer({"other": [4]}) == [4]
    assert answer({}) == []
    assert answer(None) == []


def test_query_statistics_copies_rows(monkeypatch) -> None:
    import homeassistant.components.recorder.statistics as statistics

    row = {"start": NOW, "max": 4}
    monkeypatch.setattr(
        statistics,
        "statistics_during_period",
        lambda *args, **kwargs: {"sensor.pv": [row]},
    )
    copied = recorder._query_statistics(_hass(), "sensor.pv", NOW, NOW)
    assert copied == [row]
    assert copied[0] is not row

    monkeypatch.setattr(
        statistics, "statistics_during_period", lambda *args, **kwargs: {}
    )
    assert recorder._query_statistics(_hass(), "sensor.pv", NOW, NOW) == []


def test_query_statistic_unit_reads_the_metadata(monkeypatch) -> None:
    import homeassistant.components.recorder.statistics as statistics

    def answer(metadata):
        monkeypatch.setattr(
            statistics, "get_metadata", lambda *args, **kwargs: metadata
        )
        return recorder._query_statistic_unit(_hass(), "sensor.pv")

    assert answer({"sensor.pv": (object(), {"unit_of_measurement": "kW"})}) == "kW"
    assert answer({"sensor.pv": (object(), {})}) is None
    assert answer({}) is None


async def test_async_unit_factor_prefers_the_state(monkeypatch) -> None:
    def hass_with(unit):
        return SimpleNamespace(
            states=SimpleNamespace(
                get=lambda entity_id: SimpleNamespace(
                    attributes={"unit_of_measurement": unit}
                )
            )
        )

    assert await recorder.async_unit_factor(hass_with("W"), "sensor.pv") == 1.0
    assert await recorder.async_unit_factor(hass_with("kW"), "sensor.pv") == 1000.0

    with pytest.raises(BackfillError) as caught:
        await recorder.async_unit_factor(hass_with("MW"), "sensor.pv")
    assert caught.value.translation_key == "unit_unknown"

    def state_with(state, unit):
        attributes = {} if unit is None else {"unit_of_measurement": unit}
        return SimpleNamespace(
            states=SimpleNamespace(
                get=lambda entity_id: SimpleNamespace(
                    state=state, attributes=attributes
                )
            )
        )

    # An available unitless sensor is watts by definition, no metadata needed.
    assert await recorder.async_unit_factor(state_with("42", None), "sensor.pv") == 1.0


async def test_async_unit_factor_prefers_the_statistics_metadata(monkeypatch) -> None:
    """Statistics keep their metadata unit when the live sensor changes units."""
    import homeassistant.components.recorder as ha_recorder

    monkeypatch.setattr(ha_recorder, "get_instance", lambda hass: _Instance())
    monkeypatch.setattr(recorder, "_query_statistic_unit", lambda hass, entity_id: "W")
    live_kw = SimpleNamespace(
        states=SimpleNamespace(
            get=lambda entity_id: SimpleNamespace(
                state="1.2", attributes={"unit_of_measurement": "kW"}
            )
        )
    )
    assert await recorder.async_unit_factor(live_kw, "sensor.pv") == 1.0


async def test_async_unit_factor_falls_back_to_the_metadata(monkeypatch) -> None:
    import homeassistant.components.recorder as ha_recorder

    monkeypatch.setattr(
        ha_recorder, "get_instance", lambda hass: _Instance()
    )
    monkeypatch.setattr(
        recorder, "_query_statistic_unit", lambda hass, entity_id: "kW"
    )
    no_state = SimpleNamespace(states=SimpleNamespace(get=lambda entity_id: None))
    assert await recorder.async_unit_factor(no_state, "sensor.pv") == 1000.0

    monkeypatch.setattr(
        recorder, "_query_statistic_unit", lambda hass, entity_id: None
    )
    with pytest.raises(BackfillError) as caught:
        await recorder.async_unit_factor(no_state, "sensor.pv")
    assert caught.value.translation_key == "unit_unknown"

    # An unavailable sensor without a unit falls back to metadata, never guesses.
    unavailable = SimpleNamespace(
        states=SimpleNamespace(
            get=lambda entity_id: SimpleNamespace(
                state="unavailable", attributes={}
            )
        )
    )
    with pytest.raises(BackfillError) as caught:
        await recorder.async_unit_factor(unavailable, "sensor.pv")
    assert caught.value.translation_key == "unit_unknown"
    monkeypatch.setattr(
        recorder, "_query_statistic_unit", lambda hass, entity_id: "kW"
    )
    assert await recorder.async_unit_factor(unavailable, "sensor.pv") == 1000.0


async def test_async_queries_run_on_the_executor(monkeypatch) -> None:
    import homeassistant.components.recorder as ha_recorder

    monkeypatch.setattr(
        ha_recorder, "get_instance", lambda hass: _Instance()
    )
    monkeypatch.setattr(
        recorder, "_query_raw_states", lambda *args: ["raw"]
    )
    monkeypatch.setattr(
        recorder, "_query_statistics", lambda *args: [{"max": 1}]
    )
    assert await recorder.async_raw_states(
        _hass(), "sensor.pv", NOW, NOW
    ) == ["raw"]
    assert await recorder.async_statistics(
        _hass(), "sensor.pv", NOW, NOW
    ) == [{"max": 1}]


async def test_collect_timestamps_filters_and_downsamples(monkeypatch) -> None:
    rows = [
        {"state": "unavailable", "last_changed": NOW},
        {"state": "none", "last_changed": NOW},
        {"state": "", "last_changed": NOW},
        {"state": "nan", "last_changed": NOW},
        {"state": "many", "last_changed": NOW},
        {"state": "10", "last_changed": NOW},
        {"state": "20", "last_changed": NOW + timedelta(minutes=1)},
        {"state": "30", "last_changed": NOW + timedelta(minutes=2)},
        {"state": "40"},
    ]

    async def raw_states(hass, entity_id, start, end, **kwargs):
        return rows

    monkeypatch.setattr(recorder, "async_raw_states", raw_states)
    stamps = await recorder.async_collect_timestamps(
        _hass(), "sensor.pv", days=1, max_rows=0
    )
    assert stamps == [
        NOW,
        NOW + timedelta(minutes=1),
        NOW + timedelta(minutes=2),
    ]

    trimmed = await recorder.async_collect_timestamps(
        _hass(), "sensor.pv", days=1, max_rows=2
    )
    assert trimmed == [NOW, NOW + timedelta(minutes=2)]

    assert (
        await recorder.async_collect_timestamps(
            _hass(False), "sensor.pv", days=1, max_rows=0
        )
        == []
    )


def test_state_watts_reads_the_unit_of_the_row() -> None:
    def row(state: str, unit: str | None = "W") -> dict[str, object]:
        return {"state": state, "attributes": {"unit_of_measurement": unit}}

    assert recorder.state_watts(row("1.5")) == 1.5
    assert recorder.state_watts(row("1.5", "kW")) == 1500.0
    assert recorder.state_watts(row("1.5", "MW")) is None
    assert recorder.state_watts(row("1.5", "kilowatt")) is None
    assert recorder.state_watts(row("nan")) is None
    assert recorder.state_watts(row("x")) is None
    # no attributes at all or no recorded unit: unitless is watts
    assert recorder.state_watts({"state": "2"}) == 2.0
    assert recorder.state_watts({"state": "2", "attributes": None}) == 2.0
    assert recorder.state_watts(row("2", None)) == 2.0
