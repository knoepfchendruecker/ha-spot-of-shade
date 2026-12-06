"""Sun paths for the card: the day's arc and both solstice profiles."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest

pytest.importorskip("astral", reason="astral ships with Home Assistant")

from custom_components.spot_of_shade.sunpos import SunPositioner


def _start(day: date) -> datetime:
    return datetime(day.year, day.month, day.day, tzinfo=UTC)


def _profile(sun: SunPositioner, day: date) -> list[float | None]:
    return sun.azimuth_profile(_start(day), _start(day) + timedelta(days=1))


def test_the_day_path_has_a_point_every_five_minutes() -> None:
    sun = SunPositioner(49.02, 8.39)
    start = _start(date(2026, 6, 21))
    points = sun.path(start, start + timedelta(days=1), 5)

    assert len(points) == 288
    assert all(0 <= azimuth < 360 for azimuth, _ in points)
    assert all(-90 <= elevation <= 90 for _, elevation in points)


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
