// User-facing card texts and config normalisation, run with
// `deno test --no-lock tests/js`. These decisions do not touch the DOM.

import {
  agoParts,
  cardConfig,
  channelLabels,
  duoGridMismatchText,
  errorText,
  latestMarkerTitle,
  latestReadingText,
  maxReadingText,
  statusEntities,
  trioGridMismatchText
} from "../../custom_components/spot_of_shade/www/src/logic.js";
import {
  STRINGS
} from "../../custom_components/spot_of_shade/www/src/strings.js";

function equal(actual, expected, message) {
  if (JSON.stringify(actual) !== JSON.stringify(expected)) {
    throw new Error(
      `${message}: expected ${JSON.stringify(expected)}, got ${JSON.stringify(actual)}`,
    );
  }
}

function throws(run, expected, message) {
  try {
    run();
  } catch (error) {
    if (error.message !== expected) {
      throw new Error(
        `${message}: expected ${JSON.stringify(expected)}, got ${
          JSON.stringify(error.message)
        }`,
      );
    }
    return;
  }
  throw new Error(`${message}: expected the call to throw`);
}

const s = STRINGS.en;
const formatter = { format: (value) => `[${value}]` };

Deno.test("cardConfig fills defaults and validates each card kind", () => {
  equal(
    cardConfig({ entity: "sensor.a", title: "Roof" }, "single"),
    {
      palette: "solar",
      brightness: "linear",
      crop: "auto",
      labels: "auto",
      show_sun: true,
      show_solstice: true,
      show_legend: true,
      show_stats: true,
      readings: "both",
      entity: "sensor.a",
      title: "Roof",
    },
    "single defaults",
  );
  equal(
    cardConfig(
      {
        entity: "sensor.a",
        palette: "unknown",
        labels: "unknown",
        readings: "unknown",
      },
      "single",
    ).palette,
    "solar",
    "unknown palette falls back",
  );
  equal(
    cardConfig({ entity: "sensor.a", labels: "unknown" }, "single").labels,
    "auto",
    "unknown labels fall back",
  );
  equal(
    cardConfig({ entity: "sensor.a", readings: "unknown" }, "single").readings,
    "both",
    "unknown readings fall back",
  );

  equal(
    cardConfig({ entity: "sensor.a" }, "duo"),
    {
      entity_second: "",
      colors: "teal-amber",
      brightness: "linear",
      crop: "auto",
      labels: "auto",
      scale: "channel",
      show_sun: true,
      show_solstice: true,
      show_legend: true,
      show_stats: true,
      readings: "both",
      entity: "sensor.a",
    },
    "duo defaults",
  );
  const duo = cardConfig(
    {
      entity: "sensor.a",
      entity_second: 4,
      colors: "unknown",
      scale: "unknown",
      labels: "unknown",
      brightness: "unknown",
      crop: "unknown",
      readings: "unknown",
    },
    "duo",
  );
  equal(
    [
      duo.entity_second,
      duo.colors,
      duo.scale,
      duo.labels,
      duo.brightness,
      duo.crop,
      duo.readings,
    ],
    ["", "teal-amber", "channel", "auto", "linear", "auto", "both"],
    "duo invalid values fall back",
  );
  equal(
    cardConfig({ entity: "sensor.a", entity_second: "sensor.b" }, "duo")
      .entity_second,
    "sensor.b",
    "duo keeps a valid second entity",
  );

  equal(
    cardConfig({ entity: "sensor.a" }, "trio"),
    {
      entity_second: "",
      entity_third: "",
      brightness: "linear",
      crop: "auto",
      labels: "auto",
      show_sun: true,
      show_solstice: true,
      show_legend: true,
      show_stats: false,
      readings: "both",
      entity: "sensor.a",
    },
    "trio defaults",
  );
  const trio = cardConfig(
    {
      entity: "sensor.a",
      entity_second: 2,
      entity_third: null,
      labels: "unknown",
      brightness: "unknown",
      crop: "unknown",
      readings: "unknown",
    },
    "trio",
  );
  equal(
    [
      trio.entity_second,
      trio.entity_third,
      trio.labels,
      trio.brightness,
      trio.crop,
      trio.readings,
    ],
    ["", "", "auto", "linear", "auto", "both"],
    "trio invalid values fall back",
  );
});

Deno.test("cardConfig refuses a missing status sensor", () => {
  for (const [kind, name] of [
    ["single", "Spot of Shade"],
    ["duo", "Spot of Shade Duo"],
    ["trio", "Spot of Shade Trio"],
  ]) {
    const expected = `${name}: 'entity' must be a status sensor`;
    for (const raw of [null, undefined, {}, { entity: "" }, { entity: 4 }]) {
      throws(
        () => cardConfig(raw, kind),
        expected,
        `${kind} rejects ${JSON.stringify(raw)}`,
      );
    }
  }
});

Deno.test("agoParts picks minutes, hours or days", () => {
  equal(agoParts(0), [-1, "minute"], "under a minute stays one minute");
  equal(agoParts(60), [-1, "minute"], "one minute");
  equal(agoParts(5399), [-90, "minute"], "just under the hour limit");
  equal(agoParts(5400), [-2, "hour"], "hour limit");
  equal(agoParts(86399), [-24, "hour"], "just under a day");
  equal(agoParts(86400), [-24, "hour"], "one day still counts in hours");
  equal(agoParts(172799), [-48, "hour"], "just under two days");
  equal(agoParts(172800), [-2, "day"], "two days");
});

Deno.test("latestReadingText formats values, limits and stale ages", () => {
  equal(
    latestReadingText(
      { watt: 312, age: null, stale: false },
      1000,
      formatter,
      s,
      () => "OLDER",
    ),
    { text: `${s.latest} [312] W`, value: "[312] W", over: false },
    "current reading",
  );
  equal(
    latestReadingText(
      { watt: 1500, age: null, stale: false },
      1000,
      formatter,
      s,
      () => "OLDER",
    ),
    {
      text: `${s.latest} [1500] W ${s.overLimit("[1000]")}`,
      value: "[1500] W",
      over: true,
    },
    "over the source limit",
  );
  equal(
    latestReadingText(
      { watt: 311.6, age: null, stale: false },
      0,
      formatter,
      s,
      () => "OLDER",
    ).text,
    `${s.latest} [312] W`,
    "rounds the watt value and ignores a zero limit",
  );
  equal(
    latestReadingText(
      { watt: null, age: 3600, stale: true },
      1000,
      formatter,
      s,
      (age) => `AGO ${age}`,
    ),
    { text: `${s.latest} – (AGO 3600)`, value: null, over: false },
    "stale reading shows its age",
  );
  equal(
    latestReadingText(
      { watt: null, age: 3600, stale: false },
      1000,
      formatter,
      s,
      () => "OLDER",
    ).text,
    `${s.latest} –`,
    "unavailable reading without a stale age",
  );
  equal(
    latestReadingText(
      { watt: null, age: null, stale: true },
      1000,
      formatter,
      s,
      () => "OLDER",
    ).text,
    `${s.latest} –`,
    "stale reading without an age",
  );
});

Deno.test("maxReadingText and the marker title use the same text", () => {
  equal(
    maxReadingText(null, formatter, s),
    { text: `${s.maxHere} –`, value: null, title: null },
    "no measured cell",
  );
  equal(
    maxReadingText({ watt: 500, count: 3 }, formatter, s),
    {
      text: `${s.maxHere} [500] W`,
      value: "[500] W",
      title: s.maxTitle("[500] W", s.samples("[3]")),
    },
    "measured cell",
  );
  equal(
    latestMarkerTitle("[500] W", null, s),
    `${s.latest} [500] W`,
    "title without an age",
  );
  equal(
    latestMarkerTitle("[500] W", "2 minutes ago", s),
    s.nowTitle("[500] W", "2 minutes ago"),
    "title with an age",
  );
});

Deno.test("channelLabels prefers configured labels over channel titles", () => {
  const config = { label: "  Roof  ", label_second: 7, label_third: "   " };
  const channels = [{ title: "First" }, { title: "Second" }, { title: "Third" }];
  equal(
    channelLabels(config, channels, ["label", "label_second", "label_third"]),
    ["Roof", "Second", "Third"],
    "trimmed label, non-string and blank label fall back",
  );
  equal(
    channelLabels({}, null, ["label"]),
    [""],
    "missing channel gives an empty label",
  );
});

Deno.test("errorText maps codes for each card kind", () => {
  equal(errorText({ code: "not_loaded" }, s), s.notLoaded, "not loaded");
  equal(errorText({ code: "not_found" }, s), s.notFound, "not found");
  equal(errorText({ code: "unauthorized" }, s), s.unauthorized, "unauthorized");
  equal(errorText({ message: "boom" }, s), s.loadFailed("boom"), "message");
  equal(errorText("plain", s), s.loadFailed("plain"), "raw value");
  equal(
    errorText({ code: "grid_mismatch" }, s),
    s.loadFailed("grid_mismatch"),
    "single card has no grid mismatch text",
  );
  equal(
    errorText({ code: "location_mismatch" }, s, "duo"),
    s.locationMismatch,
    "duo location mismatch",
  );
  equal(
    errorText({ code: "same_entry" }, s, "duo"),
    s.sameEntry,
    "duo same entry",
  );
  equal(
    errorText({ code: "location_mismatch" }, s, "trio"),
    s.trioLocationMismatch,
    "trio location mismatch",
  );
  equal(
    errorText({ code: "same_entry" }, s, "trio"),
    s.trioSameEntry,
    "trio same entry",
  );
  equal(
    errorText({ code: "grid_mismatch" }, s, "duo", () => "MISMATCH"),
    "MISMATCH",
    "duo grid mismatch uses the hint",
  );
  equal(
    errorText({ code: "grid_mismatch" }, s, "trio", () => "TRIO MISMATCH"),
    "TRIO MISMATCH",
    "trio grid mismatch uses the hint",
  );
});

Deno.test("duoGridMismatchText names services and suggests aligned bounds", () => {
  const charge = {
    cell_size: 3,
    azimuth_min: 40,
    azimuth_span: 280,
    elevation_min: -12,
  };
  const discharge = {
    cell_size: 3,
    azimuth_min: 0,
    azimuth_span: 360,
    elevation_min: -90,
  };
  const states = (first, second) => ({
    states: {
      "sensor.a": { attributes: { friendly_name: "Friendly A", grid: first } },
      "sensor.b": { attributes: { grid: second } },
    },
  });
  const config = {
    entity: "sensor.a",
    entity_second: "sensor.b",
    label: "  Charge  ",
    label_second: "",
  };
  equal(
    duoGridMismatchText(config, states(null, null), s),
    s.gridMismatch,
    "missing grids fall back to the general mismatch",
  );
  equal(
    duoGridMismatchText(
      config,
      states(charge, { ...discharge, cell_size: 2 }),
      s,
    ),
    s.duoGridSize("Charge", 3, "sensor.b", 2),
    "cell size mismatch uses configured, friendly or entity names",
  );
  equal(
    duoGridMismatchText(config, states(charge, discharge), s),
    [
      s.duoGridAlignIntro(3),
      s.duoGridAlignAzimuth("Charge", 39, 320),
      s.duoGridAlignFooter,
    ].join(" "),
    "azimuth start is rounded down",
  );
  const full = { ...charge, azimuth_span: 360 };
  equal(
    duoGridMismatchText(config, states(full, discharge), s),
    [
      s.duoGridAlignIntro(3),
      s.duoGridAlignAzimuthFull("Charge", 40, 39),
      s.duoGridAlignFooter,
    ].join(" "),
    "a full circle moves both bounds together",
  );
  const aligned = { ...discharge, elevation_min: -90 };
  equal(
    duoGridMismatchText(config, states(aligned, aligned), s),
    s.gridMismatch,
    "aligned grids have no hint",
  );
  const de = STRINGS.de;
  equal(
    duoGridMismatchText(config, states(charge, discharge), de),
    [
      de.duoGridAlignIntro(3),
      de.duoGridAlignAzimuth("Charge", 39, 320),
      de.duoGridAlignFooter,
    ].join(" "),
    "German hints",
  );
});

Deno.test("trioGridMismatchText names three services and suggests bounds", () => {
  const first = {
    cell_size: 3,
    azimuth_min: 40,
    azimuth_span: 280,
    elevation_min: -9,
  };
  const second = {
    cell_size: 3,
    azimuth_min: 0,
    azimuth_span: 360,
    elevation_min: -12,
  };
  const third = {
    cell_size: 3,
    azimuth_min: 39,
    azimuth_span: 360,
    elevation_min: -12,
  };
  const states = (grids) => ({
    states: Object.fromEntries(
      grids.map((grid, index) => [
        `sensor.${index}`,
        { attributes: { friendly_name: `Service ${index}`, grid } },
      ]),
    ),
  });
  const config = {
    entity: "sensor.0",
    entity_second: "sensor.1",
    entity_third: "sensor.2",
    label: "First",
  };
  equal(
    trioGridMismatchText(config, states([first, null, third]), s),
    s.trioGridMismatch,
    "missing grid falls back to the general mismatch",
  );
  equal(
    trioGridMismatchText(
      config,
      states([first, { ...second, cell_size: 2 }, third]),
      s,
    ),
    s.trioGridSize("First", 3, "Service 1", 2, "Service 2", 3),
    "cell size mismatch names all three",
  );
  equal(
    trioGridMismatchText(config, states([first, second, third]), s),
    [
      s.trioGridAlignIntro(3),
      s.duoGridAlignAzimuth("First", 39, 320),
      s.duoGridAlignFooter,
    ].join(" "),
    "only the unaligned grid needs a hint",
  );
  const full = { ...first, azimuth_span: 360 };
  equal(
    trioGridMismatchText(config, states([full, second, third]), s),
    [
      s.trioGridAlignIntro(3),
      s.duoGridAlignAzimuthFull("First", 40, 39),
      s.duoGridAlignFooter,
    ].join(" "),
    "a full circle moves both bounds together",
  );
  equal(
    trioGridMismatchText(
      config,
      states([second, second, second]),
      s,
    ),
    s.trioGridMismatch,
    "aligned grids have no hint",
  );
});

Deno.test("statusEntities lists active Spot of Shade status sensors", () => {
  const hass = {
    entities: {
      "sensor.z": {
        platform: "spot_of_shade",
        translation_key: "status",
      },
      "sensor.a": {
        platform: "spot_of_shade",
        translation_key: "status",
        disabled_by: null,
        hidden_by: null,
      },
      "sensor.other_platform": {
        platform: "template",
        translation_key: "status",
      },
      "sensor.other_key": {
        platform: "spot_of_shade",
        translation_key: "image",
      },
      "sensor.disabled": {
        platform: "spot_of_shade",
        translation_key: "status",
        disabled_by: "user",
      },
      "sensor.hidden": {
        platform: "spot_of_shade",
        translation_key: "status",
        hidden_by: "user",
      },
    },
  };
  equal(statusEntities(hass), ["sensor.a", "sensor.z"], "sorted active list");
  equal(statusEntities({}), [], "no entity registry");
  equal(statusEntities(null), [], "no hass");
});
