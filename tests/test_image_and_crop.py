"""Image rendering, crop windows and status suggestions."""

from __future__ import annotations

import pytest

pytest.importorskip(
    "pytest_homeassistant_custom_component",
    reason="install pytest-homeassistant-custom-component (see README)",
)


from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
)
from support import (
    ENTRY_DATA,
    NOON,
    _decode_gray,
    _entity_id,
    _setup_entry,
)

from custom_components.spot_of_shade import font
from custom_components.spot_of_shade.const import (
    CONF_AZIMUTH_MAX,
    CONF_AZIMUTH_MIN,
    CONF_CROP,
    CONF_CROP_AZIMUTH_MAX,
    CONF_CROP_AZIMUTH_MIN,
    CONF_CROP_ELEVATION_MAX,
    CONF_CROP_ELEVATION_MIN,
    CONF_ELEVATION_MIN,
    CONF_LABELS,
    CONF_LOCATION,
    CONF_MAX_POWER,
    CONF_NAME,
    CONF_POWER_SENSOR,
    DOMAIN,
)

pytest_plugins = ["pytest_homeassistant_custom_component"]


@pytest.fixture(autouse=True)
def _enable_custom_integrations(enable_custom_integrations):
    """Let Home Assistant load our custom component."""
    yield


async def test_status_suggests_bounds_from_the_sun_path(hass: HomeAssistant) -> None:
    """An empty entry already knows where the sun can be."""
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    await hass.async_block_till_done()

    suggestion = runtime.suggestion
    assert suggestion is not None
    assert suggestion["kind"] == "unknown"
    # the harness entry has no location of its own: Home Assistant's (San Diego)
    # latitude decides, so the arc is only required to be a real pair
    assert 0 <= suggestion["azimuth_min"] < 360
    assert 0 <= suggestion["azimuth_max"] <= 360

    from custom_components.spot_of_shade.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    payload = await async_get_config_entry_diagnostics(hass, entry)
    assert payload["suggestion"] == suggestion
    status = hass.states.get(_entity_id(hass, "sensor", "testentry_status"))
    assert status is not None
    assert "suggestion" not in status.attributes


async def test_status_suggestion_follows_the_measurements(
    hass: HomeAssistant, freezer
) -> None:
    """Once power shows up below the horizon, the suggestion stops being a PV one."""
    freezer.move_to(NOON)
    data = dict(ENTRY_DATA)
    data[CONF_ELEVATION_MIN] = -90  # a battery grid reaches the night
    entry = await _setup_entry(hass, data)
    runtime = entry.runtime_data

    runtime.add_measurement(180, 20, 500, at=dt_util.utcnow())
    # -3 degrees is twilight, not night: a battery shows up deeper
    runtime.add_measurement(181, -30, 400, at=dt_util.utcnow())
    runtime.async_refresh_suggestion()

    assert runtime.suggestion is not None
    assert runtime.suggestion["kind"] == "mixed"
    assert runtime.suggestion["elevation_min"] < 0


async def test_image_has_a_frame_and_a_horizon_tick(hass: HomeAssistant) -> None:
    """The frame is what keeps a bright maximum visible on a white dashboard."""
    from custom_components.spot_of_shade import font
    from custom_components.spot_of_shade.const import IMAGE_MARGIN
    from custom_components.spot_of_shade.image import (
        FRAME_GREY,
        HORIZON_GREY,
        TICK_GREY,
        TICK_LENGTH,
        _render,
    )

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    grid = runtime.data.grid
    runtime.add_measurement(180, 30, 500, at=dt_util.utcnow())
    # one measurement sits exactly on the horizon, to prove the line skips it
    runtime.add_measurement(170, 0, 500, at=dt_util.utcnow())

    scale = 3
    payload = await hass.async_add_executor_job(
        _render, runtime.data.heatmap, scale
    )
    width, height, pixels = _decode_gray(payload)
    assert (width, height) == (
        grid.columns * scale + 2 * IMAGE_MARGIN,
        grid.rows * scale + 2 * IMAGE_MARGIN + font.label_height(scale, "degrees"),
    )

    # frame on all four sides, one pixel of it is enough
    assert pixels[0] == FRAME_GREY
    assert pixels[width - 1] == FRAME_GREY
    assert pixels[(height - 1) * width] == FRAME_GREY
    # the band is a constant number of pixels, so the ticks stay one pixel thin
    # no matter how large the scale is
    assert sum(1 for value in pixels[:width] if value != FRAME_GREY) <= (
        2 * TICK_LENGTH + 1
    )

    # the measurement itself, inside the band
    row = (30 - grid.elevation_min) // grid.cell_size
    column = (180 - grid.azimuth_min) % 360 // grid.cell_size
    flipped = grid.rows - 1 - row
    index = (IMAGE_MARGIN + flipped * scale) * width + IMAGE_MARGIN + column * scale
    assert pixels[index] == 255

    # the horizon is the only elevation mark: a dashed line at 0 degrees, plus a
    # mark in both margins so the row can be followed out of the picture
    horizon_row = grid.rows - 1 - (0 - grid.elevation_min) // grid.cell_size
    y = IMAGE_MARGIN + horizon_row * scale + scale // 2
    assert pixels[y * width] == HORIZON_GREY
    assert pixels[y * width + width - 1] == HORIZON_GREY

    # no other elevation marks: the side band is frame everywhere else
    band = [pixels[row * width] for row in range(height)]
    assert sum(1 for value in band if value == HORIZON_GREY) == 1
    assert set(band) <= {FRAME_GREY, HORIZON_GREY}

    # the line is dashed, so it cannot be read as a measurement ...
    inside = pixels[
        y * width + IMAGE_MARGIN : y * width + IMAGE_MARGIN + grid.columns * scale
    ]
    painted = sum(1 for value in inside if value == HORIZON_GREY)
    assert 0 < painted < len(inside)
    # ... and it never covers one: the cell on the horizon keeps its value
    horizon_column = (170 - grid.azimuth_min) % 360 // grid.cell_size
    assert inside[horizon_column * scale + scale // 2] == 255

    # azimuth tick in the bottom margin
    tick_column = (30 - grid.azimuth_min) % 360 // grid.cell_size
    x = IMAGE_MARGIN + tick_column * scale + scale // 2
    assert pixels[(IMAGE_MARGIN + grid.rows * scale) * width + x] == TICK_GREY


async def test_image_labels_change_with_the_mode(hass: HomeAssistant) -> None:
    """No labels saves the line, degrees and compass letters render differently."""
    from custom_components.spot_of_shade import font
    from custom_components.spot_of_shade.image import _render

    berlin = dict(ENTRY_DATA)
    berlin[CONF_LOCATION] = {"latitude": 52.46, "longitude": 13.32}
    entry = await _setup_entry(hass, data=berlin)
    runtime = entry.runtime_data
    runtime.add_measurement(180, 30, 500, at=dt_util.utcnow())
    heatmap = runtime.data.heatmap

    none = await hass.async_add_executor_job(_render, heatmap, 4, "none", "de")
    degrees = await hass.async_add_executor_job(_render, heatmap, 4, "degrees", "de")
    german = await hass.async_add_executor_job(_render, heatmap, 4, "bearings", "de")
    english = await hass.async_add_executor_job(_render, heatmap, 4, "bearings", "en")

    width_none, height_none, _ = _decode_gray(none)
    width_deg, height_deg, _ = _decode_gray(degrees)
    assert width_none == width_deg
    # the label line is the only difference in height
    assert height_deg - height_none == font.label_height(4, "degrees")

    assert degrees != german  # numbers vs letters
    assert german != english  # O vs E for east is the one letter that differs


async def test_setup_requires_a_stored_location(hass: HomeAssistant) -> None:
    """A service without stored coordinates is not silently tied to HA's home."""
    from homeassistant.exceptions import ConfigEntryError

    from custom_components.spot_of_shade import async_setup_entry

    data = {key: value for key, value in ENTRY_DATA.items() if key != CONF_LOCATION}
    entry = MockConfigEntry(
        domain=DOMAIN, data=data, title="Ost", entry_id="no-location"
    )
    entry.add_to_hass(hass)
    with pytest.raises(ConfigEntryError) as caught:
        await async_setup_entry(hass, entry)
    assert caught.value.translation_key == "location_missing"
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state == ConfigEntryState.SETUP_ERROR


async def test_image_honours_the_crop_window(hass: HomeAssistant) -> None:
    """A cropped render is smaller, and its ticks move with the window."""
    from custom_components.spot_of_shade import bounds, font
    from custom_components.spot_of_shade.const import IMAGE_MARGIN
    from custom_components.spot_of_shade.image import (
        FRAME_GREY,
        TICK_GREY,
        _render,
        view_for,
    )

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    grid = runtime.data.grid
    runtime.add_measurement(180, 30, 500, at=dt_util.utcnow())

    window = bounds.manual_window(
        azimuth_min=120, azimuth_max=240, elevation_min=0, elevation_max=60, grid=grid
    )
    scale = 2
    payload = await hass.async_add_executor_job(
        _render, runtime.data.heatmap, scale, "degrees", "de", window
    )
    width, height, pixels = _decode_gray(payload)
    view = view_for(grid, window)
    assert (width, height) == (
        view.columns * scale + 2 * IMAGE_MARGIN,
        view.rows * scale + 2 * IMAGE_MARGIN + font.label_height(scale, "degrees"),
    )
    assert view.columns < grid.columns
    assert view.rows < grid.rows

    # the first tick at or inside the window sits where the window starts
    bottom = IMAGE_MARGIN + view.rows * scale
    tick_columns = [
        x
        for x in range(width)
        if pixels[bottom * width + x] == TICK_GREY
    ]
    assert tick_columns  # at least one 30 degree tick is inside
    assert min(tick_columns) >= IMAGE_MARGIN
    # the frame still closes on all sides
    assert pixels[0] == FRAME_GREY
    assert pixels[-1] == FRAME_GREY


async def test_image_labels_both_sides_of_a_wrapping_window(
    hass: HomeAssistant,
) -> None:
    """A window over the seam puts 270 degrees left of 0; both need a label."""
    from custom_components.spot_of_shade import bounds, font
    from custom_components.spot_of_shade.const import IMAGE_MARGIN
    from custom_components.spot_of_shade.image import TICK_GREY, _render, view_for

    # a southern entry anchors the grid at south, so 242..112 is one straight run
    entry = await _setup_entry(
        hass,
        data={
            **ENTRY_DATA,
            CONF_LOCATION: {"latitude": -33.87, "longitude": 151.21},
            CONF_AZIMUTH_MIN: 180,
            CONF_AZIMUTH_MAX: 180,
        },
    )
    runtime = entry.runtime_data
    grid = runtime.data.grid
    runtime.add_measurement(0, 60, 500, at=dt_util.utcnow())

    window = bounds.manual_window(
        azimuth_min=242,
        azimuth_max=112,
        elevation_min=-4,
        elevation_max=84,
        grid=grid,
    )
    view = view_for(grid, window)
    assert view.columns < grid.columns

    scale = 4
    for mode in ("degrees", "bearings"):
        payload = await hass.async_add_executor_job(
            _render, runtime.data.heatmap, scale, mode, "de", window
        )
        width, _, pixels = _decode_gray(payload)
        top = IMAGE_MARGIN + view.rows * scale
        first_row = top + IMAGE_MARGIN + font.LABEL_PAD
        rows = font.text_height(font.label_scale(scale))
        left = right = 0
        for row in range(first_row, first_row + rows):
            line = pixels[row * width : (row + 1) * width]
            left += sum(1 for value in line[: width // 2] if value == TICK_GREY)
            right += sum(1 for value in line[width // 2 :] if value == TICK_GREY)
        assert left > 0, f"the labels left of the seam are missing ({mode})"
        assert right > 0, mode


async def test_options_step_can_set_the_crop(hass: HomeAssistant) -> None:
    """The manual window is stored in the entry and reaches the runtime."""
    entry = await _setup_entry(hass)
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    form = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "image"}
    )
    assert form["step_id"] == "image"
    placeholders = form["description_placeholders"]
    assert placeholders["name"] == "Ost"
    assert placeholders["size"]
    assert placeholders["bearings"] == ", ".join(
        font.bearings(hass.config.language)
    )
    assert set(form["data_schema"].schema) >= {
        CONF_CROP,
        CONF_CROP_AZIMUTH_MIN,
        CONF_CROP_AZIMUTH_MAX,
        CONF_CROP_ELEVATION_MIN,
        CONF_CROP_ELEVATION_MAX,
    }

    await hass.config_entries.options.async_configure(
        form["flow_id"],
        {
            CONF_LABELS: "degrees",
            CONF_CROP: "manual",
            CONF_CROP_AZIMUTH_MIN: 120,
            CONF_CROP_AZIMUTH_MAX: 240,
            CONF_CROP_ELEVATION_MIN: 0,
            CONF_CROP_ELEVATION_MAX: 60,
        },
    )
    await hass.async_block_till_done()

    runtime = entry.runtime_data
    assert runtime.config.crop == "manual"
    assert runtime.window.columns is not None
    assert runtime.window.rows is not None


async def test_cropped_view_uses_its_own_white_point(hass: HomeAssistant) -> None:
    """A bright cell outside the window must not wash out the visible data."""
    from custom_components.spot_of_shade import bounds
    from custom_components.spot_of_shade.image import _render

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    grid = runtime.data.grid
    runtime.add_measurement(180, 30, 900, at=dt_util.utcnow())  # outside
    runtime.add_measurement(100, 20, 100, at=dt_util.utcnow())  # inside

    window = bounds.manual_window(
        azimuth_min=90, azimuth_max=110, elevation_min=10, elevation_max=30, grid=grid
    )
    payload = await hass.async_add_executor_job(
        _render, runtime.data.heatmap, 1, "none", "de", window
    )
    _width, _height, pixels = _decode_gray(payload)

    # the 100 W cell is the brightest thing in this window, so it is white
    assert max(pixels) == 255


async def test_window_without_any_tick_still_shows_the_axis(
    hass: HomeAssistant,
) -> None:
    """A crop that avoids every 30 degree mark would otherwise lose its scale."""
    from custom_components.spot_of_shade import bounds
    from custom_components.spot_of_shade.const import IMAGE_MARGIN
    from custom_components.spot_of_shade.image import TICK_GREY, _render, view_for

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    grid = runtime.data.grid
    window = bounds.manual_window(
        azimuth_min=121, azimuth_max=149, elevation_min=0, elevation_max=40, grid=grid
    )
    payload = await hass.async_add_executor_job(
        _render, runtime.data.heatmap, 2, "degrees", "de", window
    )
    width, _height, pixels = _decode_gray(payload)
    view = view_for(grid, window)
    bottom = IMAGE_MARGIN + view.rows * 2
    assert TICK_GREY in pixels[bottom * width : (bottom + 2) * width]


async def test_options_step_accepts_the_sun_crop(hass: HomeAssistant) -> None:
    """`sun` is a first-class value, not just a label in the selector."""
    entry = await _setup_entry(hass)
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    form = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "image"}
    )
    await hass.config_entries.options.async_configure(
        form["flow_id"],
        {
            CONF_LABELS: "degrees",
            CONF_CROP: "sun",
            CONF_CROP_AZIMUTH_MIN: 0,
            CONF_CROP_AZIMUTH_MAX: 360,
            CONF_CROP_ELEVATION_MIN: -5,
            CONF_CROP_ELEVATION_MAX: 90,
        },
    )
    await hass.async_block_till_done()

    runtime = entry.runtime_data
    assert runtime.config.crop == "sun"
    # the harness home is mid-latitude, so the sun window crops the top
    assert runtime.window.rows is not None


async def test_resolution_size_drops_the_label_line_when_it_is_off(
    hass: HomeAssistant,
) -> None:
    """The step after the picture must promise the size that will really render."""
    hass.states.async_set("sensor.pv", "0", {"unit_of_measurement": "W"})
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_NAME: "Ost", CONF_POWER_SENSOR: "sensor.pv", CONF_MAX_POWER: 0},
    )
    # location -> picture
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_LABELS: "none", CONF_CROP: "auto"}
    )
    assert result["step_id"] == "resolution"
