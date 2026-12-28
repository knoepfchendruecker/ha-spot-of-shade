"""Flow, placeholder and translation copy contracts."""

from __future__ import annotations

import re
from datetime import UTC, datetime

import pytest

pytest.importorskip(
    "pytest_homeassistant_custom_component",
    reason="install pytest-homeassistant-custom-component (see README)",
)

from homeassistant.core import HomeAssistant
from homeassistant.helpers.selector import EntitySelector
from homeassistant.util import dt as dt_util

from custom_components.spot_of_shade import font, messages
from custom_components.spot_of_shade.config_flow import (
    _cell_options,
    _format_memory,
    _retention_placeholders,
    recommended_scale,
)
from custom_components.spot_of_shade.const import (
    CONF_CELL_SIZE,
    CONF_IMAGE_SCALE,
    CONF_MAX_POWER,
    CONF_NAME,
    CONF_POWER_SENSOR,
    DEFAULT_ELEVATION_MIN,
    DOMAIN,
)
from custom_components.spot_of_shade.heatmap import Grid
from custom_components.spot_of_shade.png import image_size


@pytest.fixture(autouse=True)
def _enable_custom_integrations(enable_custom_integrations):
    yield



PLACEHOLDER_PATTERNS = (
    re.compile(r"^[a-z_]+\.[a-z0-9_]+$"),  # entity id
    re.compile(r"^-?\d+([.,]\d+)?$"),  # plain number
    re.compile(r"^-?\d+([.,]\d+)?°$"),  # degrees
    re.compile(r"^\d+×\d+$"),  # pixel size
    re.compile(r"^\d{4}-\d{2}-\d{2}$"),  # ISO date
    re.compile(r"^\d{4}-\d{2}-\d{2}T[\d:+.]+$"),  # ISO datetime
    re.compile(r"^-$"),  # unknown
    # download link: absolute in the dialog, relative without a known url
    re.compile(r"^\[[^\]]+\]\((https?://[^)\s]+)?/api/[^)]+\)$"),
    re.compile(r"^-?\d+\.\d+$"),  # coordinate
    # the compass letters the instance renders: the German or the English table
    re.compile(r"^(?:N, NO, O, SO, S, SW, W, NW|N, NE, E, SE, S, SW, W, NW)$"),
)



def _assert_data_only(placeholders: dict[str, object], step: str) -> None:
    for key, value in placeholders.items():
        text = str(value)
        assert any(
            pattern.match(text) for pattern in PLACEHOLDER_PATTERNS
        ), f"{step}: placeholder {key}={text!r} looks like prose"



async def test_power_sensor_filter_is_configured(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    selector = next(
        value
        for value in result["data_schema"].schema.values()
        if isinstance(value, EntitySelector)
    )
    filters = selector.config["filter"]
    assert any(item.get("device_class") == ["power"] for item in filters)
    assert any(item.get("unit_of_measurement") == ["W", "kW"] for item in filters)


def test_recommended_scale() -> None:
    # the longer side aims at 720 px, whatever the bin: no size inversion
    assert recommended_scale(120, 32) == 6
    assert recommended_scale(360, 96) == 2
    assert recommended_scale(72, 20) == 10
    assert recommended_scale(20, 5) == 20  # clamped
    assert recommended_scale(360, 181) == 2
    # a narrow arc reaches the cap before the target
    assert recommended_scale(24, 19) == 20
    # exact halves round up, not to even (720 / 160 = 4.5 -> 5)
    assert recommended_scale(160, 32) == 5


def test_every_bin_renders_about_the_same_width() -> None:
    """A coarser bin must not render smaller - that would invite finer bins."""
    widths = []
    for cell_size in range(1, 6):
        grid = Grid.from_bounds(
            azimuth_min=0,
            azimuth_max=350,
            elevation_min=-5,
            cell_size=cell_size,
        )
        factor = recommended_scale(grid.columns, grid.rows)
        widths.append(image_size(grid.columns, grid.rows, factor)[0])
    assert all(700 <= width <= 730 for width in widths)
    assert max(widths) - min(widths) <= 10


def test_selector_labels_carry_size_and_memory() -> None:
    """The label shows what the choice will really produce, factor included."""
    grid = Grid.from_bounds(
        azimuth_min=0,
        azimuth_max=360,
        elevation_min=DEFAULT_ELEVATION_MIN,
        cell_size=1,
    )
    bins = {option["value"]: option["label"] for option in _cell_options(grid)}
    # 360 columns need a factor of 2 to reach the target side
    assert bins["1"] == "1° – 726×380 px · 652 KB"
    # 120 columns need 6 - the factor is not the user's choice any more
    assert bins["3"] == "3° – 726×398 px · 73 KB"
    # labels change the line below the picture, and the label says so
    none = {option["value"]: option["label"] for option in _cell_options(grid, "none")}
    assert none["1"] == "1° – 726×368 px · 652 KB"
    # the label no longer depends on a decimal separator
    assert bins["5"] == "5° – 726×416 px · 27 KB"
    assert _format_memory(0.9996) == "1 MB"
    assert _format_memory(0.527) == "527 KB"


def test_retention_placeholders(monkeypatch) -> None:
    from custom_components.spot_of_shade import config_flow

    fixed = datetime(2026, 12, 19, 12, 0, tzinfo=UTC)
    monkeypatch.setattr(config_flow.dt_util, "now", lambda: fixed)
    monkeypatch.setattr(config_flow, "purge_keep_days", lambda _hass: 10)
    placeholders = _retention_placeholders(None)
    assert placeholders["retention_days"] == "10"
    assert placeholders["retention_date"] == "2026-12-09"

    monkeypatch.setattr(config_flow, "purge_keep_days", lambda _hass: None)
    unknown = _retention_placeholders(None)
    assert unknown["retention_days"] == "-"
    assert unknown["retention_date"] == "-"


def test_last_import_timestamp_is_local() -> None:
    from zoneinfo import ZoneInfo

    from custom_components.spot_of_shade import config_flow

    previous = dt_util.DEFAULT_TIME_ZONE
    dt_util.set_default_time_zone(ZoneInfo("Europe/Berlin"))
    try:
        finished = "2026-12-19T09:52:06.822951+00:00"
        assert config_flow._format_finished(finished) == "2026-12-19, 10:52"
        assert config_flow._format_finished(None) == "-"
        assert config_flow._format_finished("not a timestamp") == "-"
    finally:
        dt_util.set_default_time_zone(previous)


async def test_flow_placeholders_carry_data_only(hass: HomeAssistant) -> None:
    hass.states.async_set("sensor.pv", "0", {"unit_of_measurement": "W"})

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    _assert_data_only(
        result.get("description_placeholders") or {}, result["step_id"]
    )  # no placeholders on the first form

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_NAME: "Ost", CONF_POWER_SENSOR: "sensor.pv", CONF_MAX_POWER: 0},
    )
    _assert_data_only(result["description_placeholders"], result["step_id"])

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "image"
    _assert_data_only(result["description_placeholders"] or {}, result["step_id"])

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "resolution"
    _assert_data_only(result["description_placeholders"], result["step_id"])

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_CELL_SIZE: "3"}
    )
    assert result["step_id"] == "history"
    _assert_data_only(result["description_placeholders"], result["step_id"])

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"import_now": False}
    )
    assert result["type"] == "create_entry"
    assert result["data"][CONF_CELL_SIZE] == 3
    # the factor follows from the grid: 120 columns at 3 degrees
    assert result["data"][CONF_IMAGE_SCALE] == 6


async def test_image_step_shows_the_letters_the_instance_renders(
    hass: HomeAssistant,
) -> None:
    hass.states.async_set("sensor.pv", "0", {"unit_of_measurement": "W"})
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_NAME: "Ost", CONF_POWER_SENSOR: "sensor.pv", CONF_MAX_POWER: 0},
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "image"
    assert result["description_placeholders"]["bearings"] == ", ".join(
        font.bearings(hass.config.language)
    )


async def test_resolution_defaults_follow_the_recommendation(
    hass: HomeAssistant,
) -> None:
    hass.states.async_set("sensor.pv", "0", {"unit_of_measurement": "W"})
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_NAME: "Ost", CONF_POWER_SENSOR: "sensor.pv", CONF_MAX_POWER: 0},
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    # the picture step: keep the defaults
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"import_now": False}
    )

    # 1° grid without recorder data, factor 2 for a 360 column image
    assert result["data"][CONF_CELL_SIZE] == 1
    assert result["data"][CONF_IMAGE_SCALE] == 2


async def test_notifications_follow_the_instance_language(
    hass: HomeAssistant,
) -> None:
    hass.config.language = "de"
    german = await messages.message(
        hass,
        "import_finished_csv",
        name="BKW",
        csv_rows=1000,
        csv_derived=20,
        csv_cells=800,
        csv_spread=50,
        csv_outside=200,
        csv_limit=0,
        csv_unusable=0,
        duration=3,
    )
    assert "Zeilen gelesen" in german
    assert "1000" in german

    hass.config.language = "en"
    english = await messages.message(
        hass,
        "import_finished_csv",
        name="BKW",
        csv_rows=1000,
        csv_derived=20,
        csv_cells=800,
        csv_spread=50,
        csv_outside=200,
        csv_limit=0,
        csv_unusable=0,
        duration=3,
    )
    assert "rows read" in english
    assert (
        await messages.title(hass, "import_finished_csv", name="Charge")
        == "Spot of Shade CSV import finished for Charge"
    )


def test_notification_and_exception_placeholders_match_across_languages() -> None:
    import json
    import pathlib

    base = pathlib.Path("custom_components/spot_of_shade")
    files = ["strings.json", "translations/en.json", "translations/de.json"]
    loaded = {
        name: json.loads((base / name).read_text(encoding="utf-8")) for name in files
    }
    notification_files = ["notifications/en.json", "notifications/de.json"]
    notifications = {
        name: json.loads((base / name).read_text(encoding="utf-8"))
        for name in notification_files
    }

    def fields(text: str) -> set[str]:
        return {
            name
            for _, name, _, _ in __import__("string").Formatter().parse(text)
            if name is not None
        }

    notification_keys = set(notifications[notification_files[0]])
    for name in notification_files:
        assert set(notifications[name]) == notification_keys, name
    for key in notification_keys:
        parts = set(notifications[notification_files[0]][key])
        for name in notification_files:
            assert set(notifications[name][key]) == parts, (key, name)
        for part in parts:
            texts = {
                name: data[key][part] for name, data in notifications.items()
            }
            reference = fields(next(iter(texts.values())))
            for name, text in texts.items():
                assert fields(text) == reference, f"{key}.{part} in {name}"

    for section in ("exceptions",):
        keys = set(loaded["strings.json"][section])
        for name in files:
            assert set(loaded[name][section]) == keys, (section, name)
        for key in keys:
            texts = {
                name: data[section][key].get("message")
                for name, data in loaded.items()
                if data[section][key].get("message") is not None
            }
            if len(texts) < 2:
                continue
            reference = fields(next(iter(texts.values())))
            for name, text in texts.items():
                assert fields(text) == reference, (f"{section}.{key}", name)

    # the abort texts of the config flow are not part of either section above
    abort_keys = set(loaded["strings.json"]["config"]["abort"])
    for name in files:
        assert set(loaded[name]["config"]["abort"]) == abort_keys, name


def test_services_yaml_matches_the_service_schemas() -> None:
    import pathlib

    import probatio as vol
    import yaml

    from custom_components.spot_of_shade import services
    from custom_components.spot_of_shade.const import (
        SERVICE_EXPORT_CSV,
        SERVICE_EXPORT_HORIZON,
        SERVICE_IMPORT_HISTORY,
    )

    schema = yaml.safe_load(
        (pathlib.Path("custom_components/spot_of_shade") / "services.yaml").read_text(
            encoding="utf-8"
        )
    )
    declared = {
        "import_history": services.SERVICE_SCHEMA_IMPORT_HISTORY,
        "export_csv": services.SERVICE_SCHEMA_EXPORT_CSV,
        "export_horizon": services.SERVICE_SCHEMA_HORIZON,
    }
    assert set(schema) == {
        SERVICE_IMPORT_HISTORY,
        SERVICE_EXPORT_CSV,
        SERVICE_EXPORT_HORIZON,
    }
    for name, service_schema in declared.items():
        fields = set(schema[name].get("fields") or {})
        expected = {
            str(getattr(key, "schema", key))
            for key in service_schema.schema
            if str(getattr(key, "schema", key)) != "entry_id"
        }
        missing = expected - fields
        assert not missing, f"{name}: services.yaml misses {sorted(missing)}"
        # a default declared twice drifts: the schema decides what a direct call
        # gets (it injects the value before the handler sees the call), the yaml
        # is what the UI prefills. The share default was wrong in the schema for
        # exactly that reason.
        for marker in service_schema.schema:
            key = str(getattr(marker, "schema", marker))
            default = getattr(marker, "default", vol.UNDEFINED)
            if key == "entry_id" or default is vol.UNDEFINED:
                continue
            if callable(default):
                # probatio hands defaults out as factories
                default = default()
            given = (schema[name]["fields"][key] or {}).get("default")
            assert given == default, (
                f"{name}.{key}: services.yaml says {given}, schema {default}"
            )


def test_step_placeholders_match_the_code() -> None:
    """Every step's placeholders are data only - lock the set in."""
    import json
    import pathlib
    import string

    base = pathlib.Path("custom_components/spot_of_shade")
    languages = ["strings.json", "translations/en.json", "translations/de.json"]
    loaded = {
        name: json.loads((base / name).read_text(encoding="utf-8"))
        for name in languages
    }

    def fields(text: str) -> set[str]:
        return {
            name
            for _, name, _, _ in string.Formatter().parse(text)
            if name is not None
        }

    reference = loaded["strings.json"]
    assert "cadence" not in reference["config"]["step"]
    expected = {
        "config": {
            "user": set(),
            "location": {"latitude", "longitude"},
            "reconfigure_location": {"latitude", "longitude"},
            "bounds": {"azimuth", "elevation_min"},
            "reconfigure_bounds": {"azimuth", "elevation_min"},
            "resolution": {
                "days",
                "values",
                "min_values",
                "median",
                "jump",
                "recommendation",
                "target_px",
                "max_scale",
            },
            "image": set(),
            "reconfigure_resolution": {
                "sensor",
                "days",
                "values",
                "min_values",
                "median",
                "jump",
                "recommendation",
                "stored_cell_size",
                "target_px",
                "max_scale",
            },
            "history": {"retention_days", "retention_date"},
        },
        "options": {
            "init": {"name"},
            "import_history": {"name", "last", "retention_days", "retention_date"},
            "import_csv": {"name"},
            "export_horizon": {"name"},
            "reset": {"filled", "name"},
            "image": {"size"},
        },
    }
    # placeholders in a field hint; nothing else may carry any
    expected_fields = {
        ("config", "user"): {"max_power": {"max_stored"}},
        ("config", "image"): {"labels": {"bearings"}},
        ("options", "image"): {"labels": {"bearings"}},
        ("options", "import_history"): {"reset_first": {"name"}},
        ("options", "import_csv"): {"reset_first": {"name"}},
        ("options", "reset"): {"confirm": {"name"}},
    }

    for section, steps in expected.items():
        assert set(reference[section]["step"]) == set(steps), section
        for step, wanted in steps.items():
            for name in languages:
                node = loaded[name][section]["step"][step]
                assert fields(node.get("description", "")) == wanted, f"{name}: {step}"
                actual = {
                    key: fields(value)
                    for key, value in node.get("data_description", {}).items()
                    if fields(value)
                }
                assert (
                    actual == expected_fields.get((section, step), {})
                ), f"{name}: {step}"


def test_german_copy_uses_clear_terms() -> None:
    """The settled German terms stay out of translated user strings."""
    import json
    import pathlib

    data = json.loads(
        (
            pathlib.Path("custom_components/spot_of_shade")
            / "translations"
            / "de.json"
        ).read_text(encoding="utf-8")
    )

    def strings(value):
        if isinstance(value, str):
            yield value
        elif isinstance(value, dict):
            for item in value.values():
                yield from strings(item)
        elif isinstance(value, list):
            for item in value:
                yield from strings(item)

    text = "\n".join(strings(data))
    explanation = "logische Bildpunkt der Heatmap"
    assert explanation in text
    assert "Bildpunkt" not in text.replace(explanation, "")
    assert "produzierend" not in text
    assert data["entity"]["sensor"]["status"]["state"]["importing"] == "Import läuft"


def test_every_field_has_a_description() -> None:
    """HA shows data_description under the field; missing ones read like a bug."""
    import json
    import pathlib

    base = pathlib.Path("custom_components/spot_of_shade")
    loaded = {
        name: json.loads((base / name).read_text(encoding="utf-8"))
        for name in ("strings.json", "translations/en.json", "translations/de.json")
    }

    for name, data in loaded.items():
        for section in ("config", "options"):
            for step_id, step in data[section]["step"].items():
                fields = set(step.get("data") or {})
                described = set(step.get("data_description") or {})
                missing = fields - described
                assert not missing, f"{name} {section}.{step_id}: {sorted(missing)}"


def test_translations_carry_no_markup() -> None:
    """Flow texts and labels are rendered as HTML: "<name>" becomes UNCLOSED_TAG."""
    import json
    import pathlib

    def strings(value):
        if isinstance(value, str):
            yield value
        elif isinstance(value, dict):
            for item in value.values():
                yield from strings(item)

    base = pathlib.Path("custom_components/spot_of_shade")
    for name in ("strings.json", "translations/en.json", "translations/de.json"):
        data = json.loads((base / name).read_text(encoding="utf-8"))
        for section in ("config", "options", "services"):
            for text in strings(data[section]):
                assert "<" not in text, (name, section, text[:60])


def test_crop_help_mentions_measured_zero_in_every_language() -> None:
    """The wizard and options crop help explain the 0 W exception in EN and DE."""
    import json
    import pathlib
    import re

    base = pathlib.Path("custom_components/spot_of_shade")
    for name in ("strings.json", "translations/en.json", "translations/de.json"):
        data = json.loads((base / name).read_text(encoding="utf-8"))
        for section in ("config", "options"):
            text = data[section]["step"]["image"]["data_description"]["crop"]
            assert re.search(r"0[ -]W", text), (name, section)


def test_reconfigure_dialogs_reuse_the_base_fields_and_add_the_name() -> None:
    """Only the title differs; copied fields must stay the source wording."""
    import json
    import pathlib

    base = pathlib.Path("custom_components/spot_of_shade")
    for name in ("strings.json", "translations/en.json", "translations/de.json"):
        steps = json.loads((base / name).read_text(encoding="utf-8"))["config"]["step"]
        for variant, source in (
            ("reconfigure_location", "location"),
            ("reconfigure_bounds", "bounds"),
        ):
            assert steps[variant]["title"] == f"{{name}}: {steps[source]['title']}", (
                name,
                variant,
            )
            for key in ("description", "data", "data_description"):
                assert steps[variant][key] == steps[source][key], (name, variant, key)
        assert steps["reconfigure_resolution"]["title"] == (
            f"{{name}}: {steps['resolution']['title']}"
        ), name


def test_every_options_dialog_and_outcome_uses_the_service_name() -> None:
    """Every settings dialog and outcome names the service it applies to."""
    import json
    import pathlib
    import string

    base = pathlib.Path("custom_components/spot_of_shade")

    def fields(text: str) -> set[str]:
        return {
            value
            for _, value, _, _ in string.Formatter().parse(text)
            if value is not None
        }

    for name in ("strings.json", "translations/en.json", "translations/de.json"):
        data = json.loads((base / name).read_text(encoding="utf-8"))
        options = data["options"]
        init = options["step"]["init"]
        # Home Assistant's options menu does not interpolate its title, but it
        # does render placeholders in the description.
        assert "{" not in init["title"], name
        assert fields(init["description"]) == {"name"}, name
        for step_id, step in options["step"].items():
            if step_id == "init":
                continue
            assert fields(step["title"]) == {"name"}, (name, step_id)
        for reason, message in options["abort"].items():
            assert "{name}" in message, (name, reason)
        for step_id in ("import_history", "import_csv"):
            assert "{name}" in options["step"][step_id]["data_description"][
                "reset_first"
            ], (name, step_id)
        reset = options["step"]["reset"]
        assert "{name}" in reset["description"], name
        assert "{name}" in reset["data_description"]["confirm"], name
        assert fields(reset["description"]) == {"filled", "name"}, name
