"""Sun paths for the card: the day's arc and both solstice profiles."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest

pytest.importorskip("astral", reason="astral ships with Home Assistant")

from custom_components.spot_of_shade.sunpos import SunPositioner


def _start(day: date) -> datetime:
    return datetime(day.year, day.month, day.day, tzinfo=UTC)


def _profile(sun: SunPositioner, day: date) -> list[float | None]:
    return sun.azimuth_profile(day)


def test_at_matches_astral_and_computes_the_position_once(monkeypatch) -> None:
    import astral.sun

    sun = SunPositioner(52.46, 13.32, 40)
    moment = datetime(2026, 6, 21, 10, 0, tzinfo=UTC)
    expected = (
        astral.sun.azimuth(sun.observer, moment),
        astral.sun.elevation(sun.observer, moment),
    )

    calls = 0
    original = astral.sun.zenith_and_azimuth

    def counting(observer, when, *args, **kwargs):
        nonlocal calls
        calls += 1
        return original(observer, when, *args, **kwargs)

    monkeypatch.setattr(astral.sun, "zenith_and_azimuth", counting)
    assert sun.at(moment) == expected
    assert calls == 1


def test_the_day_path_has_a_point_every_five_minutes() -> None:
    sun = SunPositioner(49.02, 8.39)
    start = _start(date(2026, 6, 21))
    points = sun.path(start, start + timedelta(days=1), 5)

    assert len(points) == 288
    assert all(0 <= azimuth < 360 for azimuth, _ in points)
    assert all(-90 <= elevation <= 90 for _, elevation in points)


@pytest.mark.parametrize(
    ("day", "points"),
    [(date(2026, 3, 29), 276), (date(2026, 10, 25), 300)],
)
def test_the_path_follows_utc_across_a_dst_transition(
    day: date, points: int
) -> None:
    """Local midnight boundaries, but five real minutes per step."""
    from zoneinfo import ZoneInfo

    zone = ZoneInfo("Europe/Berlin")
    start = datetime(day.year, day.month, day.day, tzinfo=zone)
    end = datetime(day.year, day.month, day.day, tzinfo=zone) + timedelta(days=1)
    path = SunPositioner(52.46, 13.32).path(start, end, 5)

    assert len(path) == points


def test_the_june_profile_is_higher_than_december_at_mid_latitude() -> None:
    sun = SunPositioner(49.02, 8.39)
    june = [value for value in _profile(sun, date(2026, 6, 21)) if value is not None]
    december = [
        value for value in _profile(sun, date(2026, 12, 21)) if value is not None
    ]

    assert len(june) > 200
    assert len(december) > 80
    assert min(june) >= 0
    assert max(june) > 60
    assert max(december) < 25


def test_the_southern_hemisphere_has_its_high_sun_in_december() -> None:
    sun = SunPositioner(-33.87, 151.21)
    june = [value for value in _profile(sun, date(2026, 6, 21)) if value is not None]
    december = [
        value for value in _profile(sun, date(2026, 12, 21)) if value is not None
    ]

    assert max(december) > 70
    assert max(june) < 40


def test_a_tropical_profile_has_no_false_holes_near_the_zenith() -> None:
    """The declination formula fills slots a sampling series would skip."""
    profile = _profile(SunPositioner(20.0, 8.39), date(2026, 6, 21))
    reached = [index for index, value in enumerate(profile) if value is not None]

    # The arc crosses north, so it wraps around index 0. Inside it there must
    # be no gap; the one gap in the sorted slots is the sky the sun never
    # reaches above the horizon.
    assert reached
    gaps = [
        (a, b)
        for a, b in zip(reached, reached[1:], strict=False)
        if b - a > 1
    ]
    assert len(gaps) == 1
    assert max(value for value in profile if value is not None) > 85


@pytest.mark.parametrize("latitude", [70.0, 80.0])
def test_a_polar_summer_fills_every_azimuth_and_the_winter_stays_empty(
    latitude: float,
) -> None:
    sun = SunPositioner(latitude, 8.39)
    june = _profile(sun, date(2026, 6, 21))
    december = _profile(sun, date(2026, 12, 21))

    assert all(value is not None for value in june)
    assert all(value is None for value in december)
    assert min(value for value in june if value is not None) > 0
