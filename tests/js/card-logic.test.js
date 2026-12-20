// The card's DOM-free logic, run with `deno test --no-lock tests/js`.
// Canvas, tooltip and editor stay a browser check; this pins the arithmetic
// that decides what the card reads and where.

import {
  apiVersionState,
  brightnessOf,
  cellAt,
  cellReading,
  entityOptionLabel,
  entitySignature,
  labelsMode,
  readingFromState,
  sourceAge,
} from "../../custom_components/spot_of_shade/www/spot-of-shade-card.js";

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

Deno.test("brightnessOf applies linear, sqrt and the sqrt fallback", () => {
  equal(brightnessOf(0.25, "linear"), 0.25, "linear");
  equal(brightnessOf(0.25, "sqrt"), 0.5, "sqrt");
  equal(brightnessOf(0.25, "gamma"), 0.5, "unknown mode falls back to sqrt");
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
  equal(apiVersionState(2), "ok", "version 2");
  equal(apiVersionState(1), "old", "older than this card");
  equal(apiVersionState(0), "old", "missing/old");
  equal(apiVersionState(undefined), "old", "undefined");
  equal(apiVersionState(3), "new", "newer than this card");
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
