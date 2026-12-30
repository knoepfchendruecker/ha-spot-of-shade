// The card's DOM-free logic, run with `deno test --no-lock tests/js`.
// Canvas, tooltip and editor stay a browser check; this pins the arithmetic
// that decides what the card reads and where.

import {
  DUO_COLORS,
  DUO_SCALES,
  TRIO_COLORS
} from "../../custom_components/spot_of_shade/www/src/constants.js";
import {
  apiMismatchWarning,
  apiVersionState,
  azimuthLabel,
  azimuthLabels,
  brightnessOf,
  cellAt,
  cellReading,
  entityOptionLabel,
  entitySignature,
  gridAlignment,
  gridAlignmentMany,
  labelsMode,
  duoColor,
  duoGradient,
  duoReferences,
  readingFromState,
  roundDegrees,
  sourceAge,
  sunTickSeconds,
  trioColor,
  trioReferences
} from "../../custom_components/spot_of_shade/www/src/logic.js";
import {
  uiLanguage
} from "../../custom_components/spot_of_shade/www/src/strings.js";

function deepEqual(a, b) {
  if (a === b) return true;
  if (typeof a !== "object" || typeof b !== "object" || !a || !b) return false;
  const keys = Object.keys(a);
  if (keys.length !== Object.keys(b).length) return false;
  return keys.every((key) => deepEqual(a[key], b[key]));
}

function equal(actual, expected, message) {
  if (!deepEqual(actual, expected)) {
    throw new Error(
      `${message}: expected ${JSON.stringify(expected)}, got ${JSON.stringify(actual)}`,
    );
  }
}

const GRID = {
  azimuth_min: 0,
  azimuth_span: 360,
  cell_size: 2,
  elevation_min: -10,
  elevation_max: 90,
  rows: 51,
  columns: 180,
};

Deno.test("brightnessOf applies linear, sqrt and the linear fallback", () => {
  equal(brightnessOf(0.25, "linear"), 0.25, "linear");
  equal(brightnessOf(0.25, "sqrt"), 0.5, "sqrt");
  equal(brightnessOf(0.25, "gamma"), 0.25, "unknown mode falls back to linear");
});

Deno.test("cellAt maps azimuth and elevation to a row-major index", () => {
  equal(cellAt(GRID, 10, 10), 10 * 180 + 5, "10° / 10°");
  equal(cellAt(GRID, 0, -10), 0, "first cell");
});

Deno.test("cellAt wraps an arc that runs over north", () => {
  const grid = {
    ...GRID,
    azimuth_min: 300,
    azimuth_span: 120,
    columns: 60,
    rows: 46,
    elevation_min: 0,
  };
  equal(cellAt(grid, 350, 20), 10 * 60 + 25, "350° is 50° into the arc");
  equal(cellAt(grid, 10, 20), 10 * 60 + 35, "10° is 70° into the arc");
});

Deno.test("cellAt rounds half away from zero, like the grid does", () => {
  equal(cellAt(GRID, 359.5, 10.5), 10 * 180, "359.5° wraps to 0°, 10.5° rounds up");
  equal(cellAt(GRID, 0, -0.5), 4 * 180, "-0.5° rounds down to -1°");
});

Deno.test("cellAt refuses what the grid does not cover", () => {
  equal(cellAt(GRID, 0, 91), null, "above the top");
  equal(cellAt(GRID, 0, -11), null, "below the bottom");
  const arc = { ...GRID, azimuth_span: 90 };
  equal(cellAt(arc, 100, 10), null, "outside the azimuth arc");
  equal(cellAt(GRID, 0, 90), 50 * 180, "the top elevation is the last row");
  // a truncated row count cannot come from the backend; the guard is defensive
  equal(cellAt({ ...GRID, rows: 50 }, 0, 90), null, "row past the stored rows");
  equal(cellAt(GRID, Number.NaN, 10), null, "no azimuth");
  equal(cellAt(GRID, 0, Number.POSITIVE_INFINITY), null, "no elevation");
});

Deno.test("readingFromState converts watts and kilowatts", () => {
  equal(
    readingFromState({ state: "312", attributes: { unit_of_measurement: "W" } }, null),
    { watt: 312, age: null, stale: false },
    "watts",
  );
  equal(
    readingFromState({ state: "1.2", attributes: { unit_of_measurement: "kW" } }, null),
    { watt: 1200, age: null, stale: false },
    "kilowatts",
  );
  equal(
    readingFromState({ state: "500", attributes: {} }, null),
    { watt: 500, age: null, stale: false },
    "no unit means watts",
  );
});

Deno.test("readingFromState refuses units it cannot read", () => {
  equal(
    readingFromState({ state: "1.2", attributes: { unit_of_measurement: "MW" } }, null),
    { watt: null, age: null, stale: false },
    "megawatts are not converted",
  );
  equal(
    readingFromState(
      { state: "1.2", attributes: { unit_of_measurement: "kilowatt" } },
      null,
    ),
    { watt: null, age: null, stale: false },
    "long unit names are not converted",
  );
  equal(
    readingFromState(
      { state: "500", attributes: { unit_of_measurement: "watt" } },
      null,
    ),
    { watt: null, age: null, stale: false },
    "long watt spelling is not converted",
  );
  equal(
    readingFromState({ state: "unavailable", attributes: {} }, null),
    { watt: null, age: null, stale: false },
    "unavailable",
  );
  equal(
    readingFromState({ state: "unknown", attributes: {} }, null),
    { watt: null, age: null, stale: false },
    "unknown",
  );
});

Deno.test("readingFromState clamps a negative value to zero", () => {
  equal(
    readingFromState({ state: "-5", attributes: { unit_of_measurement: "W" } }, null),
    { watt: 0, age: null, stale: false },
    "negative",
  );
});

Deno.test("readingFromState hides a value the source stopped reporting", () => {
  const state = { state: "312", attributes: { unit_of_measurement: "W" } };
  equal(readingFromState(state, 1800), { watt: 312, age: 1800, stale: false }, "at the limit");
  equal(readingFromState(state, 1801), { watt: null, age: 1801, stale: true }, "past the limit");
  equal(readingFromState(state, null), { watt: 312, age: null, stale: false }, "no age known");
  equal(
    readingFromState({ state: "unavailable", attributes: {} }, 1801),
    { watt: null, age: 1801, stale: false },
    "an unusable state keeps the age and is not called stale",
  );
});

Deno.test("labelsMode follows the integration unless the card overrides it", () => {
  equal(labelsMode({ labels: "auto" }, { labels: "bearings" }), "bearings", "payload wins");
  equal(labelsMode({ labels: "auto" }, null), "none", "no data means no labels");
  equal(labelsMode({ labels: "degrees" }, { labels: "bearings" }), "degrees", "card wins");
});

Deno.test("sourceAge turns the report time into seconds", () => {
  const reported = "2026-01-01T00:00:00+00:00";
  const at = Date.parse(reported);
  equal(sourceAge(reported, at + 60_000), 60, "one minute");
  equal(sourceAge(reported, at - 10_000), 0, "a future stamp does not go negative");
  equal(sourceAge("not a date", at), null, "unparsable");
  equal(sourceAge(null, at), null, "missing");
});

Deno.test("entityOptionLabel uses the service device name", () => {
  const hass = {
    entities: {
      "sensor.a": { device_id: "dev-a" },
      "sensor.b": { device_id: "dev-b" },
      "sensor.c": { device_id: "dev-c" },
      "sensor.d": { device_id: "dev-missing" },
    },
    devices: {
      "dev-a": { name: "BKW Solar Input" },
      "dev-b": { name: "BKW Solar Input", name_by_user: "Balcony" },
      "dev-c": { name: "Test Spec", name_by_user: "   " },
    },
    states: {
      "sensor.a": { attributes: { friendly_name: "BKW Solar Input Status" } },
      "sensor.b": { attributes: { friendly_name: "BKW Solar Input Status" } },
      "sensor.c": { attributes: { friendly_name: "Test Spec Status" } },
      "sensor.d": { attributes: { friendly_name: "Fallback Name" } },
    },
  };
  equal(entityOptionLabel("sensor.a", hass), "BKW Solar Input", "device name");
  equal(entityOptionLabel("sensor.b", hass), "Balcony", "user device name");
  equal(
    entityOptionLabel("sensor.c", hass),
    "Test Spec",
    "blank user name falls back to device name",
  );
  equal(
    entityOptionLabel("sensor.d", hass),
    "Fallback Name",
    "missing device falls back to friendly name",
  );
  equal(
    entityOptionLabel("sensor.missing", hass),
    "sensor.missing",
    "missing entity falls back to id",
  );
  equal(
    entityOptionLabel("sensor.x", {
      states: { "sensor.x": { attributes: { friendly_name: "  " } } },
    }),
    "sensor.x",
    "blank friendly name falls back to id",
  );
});

Deno.test("entitySignature moves only when the list, a name or the selection does", () => {
  const hass = {
    states: {
      "sensor.a": { attributes: { friendly_name: "East" } },
      "sensor.b": { attributes: { friendly_name: "West" } },
    },
  };
  const base = entitySignature("sensor.a", ["sensor.a", "sensor.b"], hass);

  if (base !== entitySignature("sensor.a", ["sensor.a", "sensor.b"], hass)) {
    throw new Error("identical inputs must give the same signature");
  }
  if (
    entitySignature("sensor.a", ["sensor.a", "sensor.b"], {
      ...hass,
      states: {
        ...hass.states,
        "sensor.a": { attributes: { friendly_name: "East roof" } },
      },
    }) === base
  ) {
    throw new Error("a renamed entity must change the signature");
  }
  if (
    entitySignature("sensor.a", ["sensor.a", "sensor.b"], {
      ...hass,
      entities: { "sensor.a": { device_id: "dev-a" } },
      devices: { "dev-a": { name: "East", name_by_user: "Balcony" } },
    }) === base
  ) {
    throw new Error("a renamed device must change the signature");
  }
  if (entitySignature("sensor.a", ["sensor.a"], hass) === base) {
    throw new Error("a removed entity must change the signature");
  }
  if (entitySignature("sensor.b", ["sensor.a", "sensor.b"], hass) === base) {
    throw new Error("a different selection must change the signature");
  }

  const missing = entitySignature("sensor.a", ["sensor.a", "sensor.c"], hass);
  const appeared = entitySignature("sensor.a", ["sensor.a", "sensor.c"], {
    ...hass,
    states: {
      ...hass.states,
      "sensor.c": { attributes: { friendly_name: "North" } },
    },
  });
  if (missing === appeared) {
    throw new Error("a name that appears later must change the signature");
  }
});

Deno.test("apiVersionState accepts only the known card API version", () => {
  equal(apiVersionState(4), "ok", "version 4");
  equal(apiVersionState(3), "old", "older than this card");
  equal(apiVersionState(0), "old", "missing/old");
  equal(apiVersionState(undefined), "old", "undefined");
  equal(apiVersionState(5), "new", "newer than this card");
});

Deno.test("apiMismatchWarning names the versions and the next step", () => {
  equal(apiMismatchWarning("ok", 4, 4), null, "matching versions");
  equal(apiMismatchWarning("other", 4, 9), null, "unknown state");
  equal(
    apiMismatchWarning("old", 4, 3),
    "Spot of Shade card: integration reports API 3, card requires API 4. " +
      "Update the integration.",
    "older integration",
  );
  equal(
    apiMismatchWarning("old", 4, undefined),
    "Spot of Shade card: integration reports no valid API version, " +
      "card requires API 4. Update the integration.",
    "missing integration API",
  );
  equal(
    apiMismatchWarning("new", 4, 5),
    "Spot of Shade card: card script supports API 4, integration reports " +
      "API 5. Hard-reload the page to load the current card script.",
    "newer integration",
  );
});

Deno.test("cellReading keeps a measured zero and drops never-measured cells", () => {
  const values = {
    maxima: new Uint32Array([0, 5, 0xffffffff]),
    counts: new Uint16Array([2, 0, 1]),
    sentinel: 0xffffffff,
  };
  equal(cellReading(values, 0), { watt: 0, count: 2 }, "measured zero");
  equal(cellReading(values, 1), null, "zero count");
  equal(cellReading(values, 2), null, "sentinel");
});

Deno.test("duoColor adds the two channel shares over black", () => {
  const colors = DUO_COLORS["teal-amber"];
  equal(duoColor(0, 0, colors, "linear"), [0, 0, 0], "nothing stays black");
  equal(duoColor(1, 0, colors, "linear"), colors[0], "first only");
  equal(duoColor(0, 1, colors, "linear"), colors[1], "second only");
  equal(
    duoColor(1, 1, colors, "linear"),
    colors[0].map((value, index) => Math.min(255, value + colors[1][index])),
    "both add up and clamp at 255"
  );
  equal(
    duoColor(0.25, 0, colors, "sqrt"),
    colors[0].map((value) => Math.round(value * 0.5)),
    "the brightness curve applies to each channel"
  );
  equal(
    duoColor(-1, 2, colors, "linear"),
    [0, 1, 2].map((index) =>
      Math.min(255, colors[0][index] * 0 + colors[1][index] * 1)
    ),
    "shares are clamped to 0..1"
  );
});

Deno.test("every colour pair has a mixed colour of its own", () => {
  for (const [name, colors] of Object.entries(DUO_COLORS)) {
    const mixed = duoColor(1, 1, colors, "linear");
    const first = duoColor(1, 0, colors, "linear");
    const second = duoColor(0, 1, colors, "linear");
    if (deepEqual(mixed, first) || deepEqual(mixed, second)) {
      throw new Error(`${name}: mixed colour is not distinct`);
    }
  }
});

Deno.test("duoReferences follows crop and scale", () => {
  const data = {
    reference: 1000,
    window_reference: 500,
    channels: [
      { reference: 1000, window_reference: 500 },
      { reference: 200, window_reference: 100 },
    ],
  };
  equal(duoReferences(data, "auto", "channel"), [500, 100], "own maxima in the window");
  equal(duoReferences(data, "full", "channel"), [1000, 200], "own maxima in the grid");
  equal(duoReferences(data, "auto", "shared"), [500, 500], "shared window maximum");
  equal(duoReferences(data, "full", "shared"), [1000, 1000], "shared grid maximum");
  equal(duoReferences(data, "auto", "other"), [500, 100], "unknown scale falls back to channel");
  equal(duoReferences(null, "auto", "channel"), [-1, -1], "no data");
  equal(
    duoReferences({ reference: 10, window_reference: 5, channels: [] }, "auto", "channel"),
    [-1, -1],
    "missing channels"
  );
  equal(DUO_SCALES, ["channel", "shared"], "settled scale values");
});

Deno.test("duoGradient builds a ramp matching the brightness curve", () => {
  const color = [0, 179, 134];
  const linear = duoGradient(color, "linear", 4);
  equal(
    linear,
    "linear-gradient(to right, " +
      "rgb(0,0,0) 0%,rgb(0,45,34) 25%,rgb(0,90,67) 50%," +
      "rgb(0,134,101) 75%,rgb(0,179,134) 100%)",
    "linear ramp"
  );
  const sqrt = duoGradient(color, "sqrt", 4);
  if (!sqrt.includes("rgb(0,90,67) 25%")) {
    throw new Error(`sqrt ramp does not follow sqrt: ${sqrt}`);
  }
  if (!sqrt.includes("rgb(0,179,134) 100%")) {
    throw new Error(`sqrt ramp does not end at full colour: ${sqrt}`);
  }
  if (!sqrt.startsWith("linear-gradient(to right, rgb(0,0,0) 0%,")) {
    throw new Error(`sqrt ramp must start dark: ${sqrt}`);
  }
  const fallback = duoGradient(color, "unknown", 4);
  if (fallback !== linear) {
    throw new Error("unknown brightness mode must fall back to linear");
  }
  const stops = duoGradient(color, "sqrt").split("rgb(").length - 1;
  if (stops !== 13) {
    throw new Error(`default ramp must have 13 stops, got ${stops}`);
  }
});

Deno.test("gridAlignment suggests lower starts without cutting upper bounds", () => {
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
  equal(
    gridAlignment(charge, discharge),
    {
      cellSize: 3,
      cellSizes: [3, 3],
      azimuth: [{ index: 0, from: 40, to: 39, max: 320, full: false }],
      elevation: [],
    },
    "azimuth start rounds down, upper bound stays"
  );
  equal(
    gridAlignment(
      { ...charge, azimuth_min: 39, elevation_min: -10 },
      discharge
    ),
    {
      cellSize: 3,
      cellSizes: [3, 3],
      azimuth: [],
      elevation: [{ index: 0, from: -10, to: -12 }],
    },
    "negative elevation start rounds down"
  );
  equal(
    gridAlignment({ ...charge, azimuth_min: 39 }, discharge),
    { cellSize: 3, cellSizes: [3, 3], azimuth: [], elevation: [] },
    "aligned grids need no change"
  );
  equal(
    gridAlignment(
      { ...charge, azimuth_min: 40, azimuth_span: 360 },
      { ...discharge, azimuth_min: 0, azimuth_span: 360 }
    ),
    {
      cellSize: 3,
      cellSizes: [3, 3],
      azimuth: [{ index: 0, from: 40, to: 39, max: 39, full: true }],
      elevation: [],
    },
    "a full circle moves both bounds together"
  );
  equal(
    gridAlignment({ ...charge, cell_size: 2 }, discharge),
    { cellSize: null, cellSizes: [2, 3], azimuth: [], elevation: [] },
    "cell size mismatch reports both sizes"
  );
  equal(gridAlignment(null, discharge), null, "missing grid");
});

Deno.test("azimuthLabels thins degree labels to the card width", () => {
  const measure = (text) => text.length * 7;
  const wide = azimuthLabels({
    labels: "degrees",
    bearings: ["N", "NE", "E", "SE", "S", "SW", "W", "NW"],
    span: 360,
    azimuthMin: 0,
    plotW: 900,
    measureText: measure,
  });
  equal(wide.length, 12, "wide full circle keeps 30-degree labels");
  equal(wide[0], { azimuth: 0, label: "0°" }, "first wide label");
  const narrow = azimuthLabels({
    labels: "degrees",
    bearings: ["N", "NE", "E", "SE", "S", "SW", "W", "NW"],
    span: 360,
    azimuthMin: 0,
    plotW: 300,
    measureText: measure,
  });
  equal(
    narrow.map((item) => item.azimuth),
    [0, 45, 90, 135, 180, 225, 270, 315],
    "narrow full circle steps up to 45 degrees"
  );
  const tiny = azimuthLabels({
    labels: "degrees",
    bearings: ["N", "NE", "E", "SE", "S", "SW", "W", "NW"],
    span: 360,
    azimuthMin: 0,
    plotW: 150,
    measureText: measure,
  });
  equal(tiny.length, 4, "very narrow full circle keeps four degree labels");
});

Deno.test("azimuthLabels shows all compass directions when they fit", () => {
  const measure = () => 18;
  const wide = azimuthLabels({
    labels: "bearings",
    bearings: ["N", "NO", "O", "SO", "S", "SW", "W", "NW"],
    span: 360,
    azimuthMin: 0,
    plotW: 300,
    measureText: measure,
  });
  equal(
    wide.map((item) => item.label),
    ["N", "NO", "O", "SO", "S", "SW", "W", "NW"],
    "eight German compass letters"
  );
  const narrow = azimuthLabels({
    labels: "bearings",
    bearings: ["N", "NE", "E", "SE", "S", "SW", "W", "NW"],
    span: 360,
    azimuthMin: 0,
    plotW: 180,
    measureText: measure,
  });
  equal(
    narrow.map((item) => item.label),
    ["N", "E", "S", "W"],
    "narrow circle falls back to four cardinal directions"
  );
  equal(
    azimuthLabels({
      labels: "bearings",
      bearings: ["N", "NE", "E", "SE", "S", "SW", "W", "NW"],
      span: 360,
      azimuthMin: 0,
      plotW: 300,
      measureText: measure,
    })[1],
    { azimuth: 45, label: "NE" },
    "intermediate directions appear between the cardinals"
  );
});

Deno.test("azimuthLabels follows a wrapped partial arc", () => {
  const list = azimuthLabels({
    labels: "bearings",
    bearings: ["N", "NE", "E", "SE", "S", "SW", "W", "NW"],
    span: 120,
    azimuthMin: 300,
    plotW: 300,
    measureText: () => 10,
  });
  equal(
    list.map((item) => item.label),
    ["NW", "N", "NE"],
    "wrapped arc labels in order"
  );
  equal(
    azimuthLabels({
      labels: "none",
      bearings: ["N", "NE", "E", "SE", "S", "SW", "W", "NW"],
      span: 360,
      azimuthMin: 0,
      plotW: 900,
      measureText: () => 10,
    }),
    [],
    "none draws no labels"
  );
});

Deno.test("uiLanguage falls back to English only for unknown languages", () => {
  equal(uiLanguage({ language: "de" }), "de", "plain German");
  equal(uiLanguage({ language: "de-DE" }), "de", "German regional tag");
  equal(uiLanguage({ language: "en-GB" }), "en", "English regional tag");
  equal(uiLanguage({ language: "fr-FR" }), "en", "unsupported language falls back");
  equal(uiLanguage(null), "en", "missing hass");
});

Deno.test("roundDegrees rounds halves away from zero", () => {
  equal(roundDegrees(0.5), 1, "positive half");
  equal(roundDegrees(-0.5), -1, "negative half");
  equal(roundDegrees(-89.5), -90, "cell centre below the horizon");
  equal(roundDegrees(359.5), 360, "wraps like the grid");
  equal(roundDegrees(181.4), 181, "below half");
});

Deno.test("azimuthLabel wraps 360 degrees back to 0", () => {
  const en = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"];
  equal(azimuthLabel("degrees", en, 359.5), "0°", "whole degrees wrap");
  equal(azimuthLabel("degrees", en, -0.5), "0°", "negative half wraps");
  equal(azimuthLabel("bearings", en, 359.9), "N", "north at the seam");
});

Deno.test("gridAlignmentMany suggests the same alignment for three grids", () => {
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
  const alignment = gridAlignmentMany([first, second, third]);
  equal(
    alignment,
    {
      cellSize: 3,
      cellSizes: [3, 3, 3],
      azimuth: [{ index: 0, from: 40, to: 39, max: 320, full: false }],
      elevation: [],
    },
    "only the unaligned grid needs a hint"
  );
  equal(
    gridAlignmentMany([first, { ...second, cell_size: 2 }, third]),
    {
      cellSize: null,
      cellSizes: [3, 2, 3],
      azimuth: [],
      elevation: [],
    },
    "cell size mismatch reports all three sizes"
  );
  equal(gridAlignmentMany([first, second, null]), null, "missing grid");
});

Deno.test("trioColor paints only the dominant channel", () => {
  equal(trioColor([0, 0, 0], "linear"), [0, 0, 0], "nothing stays black");
  equal(
    trioColor([1, 0, 0], "linear"),
    TRIO_COLORS[0],
    "first channel only"
  );
  equal(
    trioColor([0.2, 0.9, 0.4], "linear"),
    TRIO_COLORS[1].map((value) => Math.round(value * 0.9)),
    "second channel wins"
  );
  equal(
    trioColor([0.2, 0.9, 0.4], "sqrt"),
    TRIO_COLORS[1].map((value) => Math.round(value * Math.sqrt(0.9))),
    "brightness follows the dominant share"
  );
  equal(
    trioColor([1, 1, 0], "linear"),
    TRIO_COLORS[0],
    "a tie keeps the earlier channel"
  );
  equal(
    trioColor([0, 2, 0], "linear"),
    TRIO_COLORS[1],
    "a share above one is clamped to the full colour"
  );
  equal(
    trioColor([-1, -2, -3], "linear"),
    [0, 0, 0],
    "negative shares paint nothing"
  );
});

Deno.test("trioReferences follows the crop and falls back to -1", () => {
  const data = {
    reference: 1000,
    window_reference: 500,
    channels: [
      { reference: 1000, window_reference: 500 },
      { reference: 800, window_reference: 300 },
      { reference: 600, window_reference: 400 },
    ],
  };
  equal(trioReferences(data, "auto"), [500, 300, 400], "window references");
  equal(trioReferences(data, "full"), [1000, 800, 600], "grid references");
  equal(trioReferences(null, "auto"), [-1, -1, -1], "no data");
  equal(
    trioReferences({ channels: [] }, "full"),
    [-1, -1, -1],
    "missing channels"
  );
});

Deno.test("sunTickSeconds targets about one pixel of marker movement", () => {
  equal(sunTickSeconds(2), 100, "250-degree wide card at 500 px");
  equal(sunTickSeconds(1.667), 120, "300-degree wide card at 500 px");
  equal(sunTickSeconds(4.17), 60, "narrow winter arc stays at the floor");
  equal(sunTickSeconds(1), 200, "small card slows down");
  equal(sunTickSeconds(0.5), 300, "very small card hits the ceiling");
  equal(sunTickSeconds(2, 0.25), 120, "slower sun waits longer");
  equal(sunTickSeconds(0), 60, "missing resolution stays at one minute");
  equal(sunTickSeconds(undefined), 60, "undefined resolution");
  equal(sunTickSeconds(2, 0), 60, "invalid speed stays at one minute");
});
