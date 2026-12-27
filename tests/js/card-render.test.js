// Layout and colour decisions of the card, run with
// `deno test --no-lock tests/js`. These pin the pure functions behind crop,
// plot coordinates, palettes, cell colours and tooltip text.

import {
  PALETTES,
  SUN_MARKER,
  TRIO_COLORS
} from "../../custom_components/spot_of_shade/www/src/constants.js";
import {
  azimuthX,
  buildLut,
  cellRgb,
  channelTooltipText,
  contrastRatio,
  duoCellRgb,
  elevationY,
  paletteGradient,
  paletteStops,
  plotCell,
  relativeLuminance,
  sunMarkerTone,
  scaleReference,
  singleTooltipText,
  trioCellRgb,
  viewSpan,
  windowFor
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

const SENTINEL = 0xffffffff;
const GRID = {
  azimuth_min: 300,
  azimuth_span: 120,
  cell_size: 2,
  elevation_min: -10,
  elevation_max: 90,
  columns: 60,
  rows: 50,
};

Deno.test("windowFor takes the stored window or the whole grid", () => {
  const window = { columns: 10, rows: 5, column0: 2, row0: 1 };
  const data = {
    grid: GRID,
    window,
    reference: 1000,
    window_reference: 500,
  };
  const auto = windowFor({ crop: "auto" }, data);
  if (auto !== window) throw new Error("auto crop must keep the stored window");
  equal(
    windowFor({ crop: "full" }, data),
    {
      azimuth_min: 300,
      azimuth_max: 60,
      elevation_min: -10,
      elevation_max: 90,
      column0: 0,
      row0: 0,
      columns: 60,
      rows: 50,
      cropped: false,
    },
    "full grid window",
  );
  equal(
    windowFor({ crop: "full" }, {
      ...data,
      grid: { ...GRID, azimuth_min: 0, azimuth_span: 360 },
    }).azimuth_max,
    360,
    "a full circle keeps 360 as its upper bound",
  );
  equal(windowFor({ crop: "auto" }, null), null, "missing data");
  equal(
    scaleReference({ crop: "auto" }, data),
    500,
    "auto crop uses the window reference",
  );
  equal(
    scaleReference({ crop: "full" }, data),
    1000,
    "full crop uses the grid reference",
  );
  equal(
    scaleReference({ crop: "auto" }, { ...data, window_reference: -1 }),
    1000,
    "a missing window reference falls back to the grid reference",
  );
  equal(scaleReference({ crop: "auto" }, null), -1, "no data has no reference");
});

Deno.test("viewSpan counts an arc across north", () => {
  equal(viewSpan({ azimuth_min: 300, azimuth_max: 60 }), 120, "wrapped arc");
  equal(viewSpan({ azimuth_min: 0, azimuth_max: 360 }), 360, "full circle");
  equal(viewSpan({ azimuth_min: 100, azimuth_max: 100 }), 360, "equal bounds");
});

Deno.test("elevationY and azimuthX place plot coordinates", () => {
  const view = {
    azimuth_min: 300,
    azimuth_max: 60,
    elevation_min: 0,
    elevation_max: 90,
  };
  equal(elevationY(90, 10, 90, view), 10, "top elevation");
  equal(elevationY(0, 10, 90, view), 100, "horizon");
  equal(elevationY(45, 10, 90, view), 55, "middle elevation");
  equal(
    elevationY(5, 10, 90, { elevation_min: 5, elevation_max: 5 }),
    10,
    "a zero elevation span does not divide by zero",
  );
  equal(azimuthX(300, 0, 120, view), 0, "arc start");
  equal(azimuthX(350, 0, 120, view), 50, "inside the arc");
  equal(azimuthX(10, 0, 120, view), 70, "across north");
  equal(azimuthX(60, 0, 120, view), 120, "arc end");
  equal(azimuthX(100, 0, 120, view), null, "outside the arc");
  const full = { ...view, azimuth_min: 0, azimuth_max: 360 };
  equal(azimuthX(90, 10, 360, full), 100, "quarter of a full circle");
  equal(azimuthX(-90, 10, 360, full), 280, "negative azimuths wrap");
});

Deno.test("plotCell maps pixels to the stored cell and rounds coordinates", () => {
  const grid = {
    columns: 10,
    cell_size: 3,
    azimuth_min: 350,
    elevation_min: -3,
  };
  const plot = {
    x: 10,
    y: 20,
    w: 40,
    h: 30,
    cell: 10,
    window: { columns: 4, rows: 3, column0: 1, row0: 2 },
  };
  equal(plotCell(plot, grid, 9.9, 20), null, "left of the plot");
  equal(plotCell(plot, grid, 10, 50), null, "below the plot");
  equal(plotCell(plot, grid, 50, 20), null, "right edge is outside");
  equal(
    plotCell(plot, grid, 10, 20),
    { col: 0, storageRow: 4, index: 41, azimuth: 354, elevation: 10 },
    "top-left pixel",
  );
  equal(
    plotCell(plot, grid, 49.9, 49.9),
    { col: 3, storageRow: 2, index: 24, azimuth: 3, elevation: 4 },
    "bottom-right pixel wraps across north",
  );
  equal(plotCell(null, grid, 10, 20), null, "no plot");
  const rounded = plotCell(
    { x: 0, y: 0, w: 10, h: 10, cell: 10, window: { columns: 1, rows: 1, column0: 0, row0: 0 } },
    { columns: 1, cell_size: 2, azimuth_min: 0, elevation_min: -1 },
    0,
    0,
  );
  equal(
    rounded,
    { col: 0, storageRow: 0, index: 0, azimuth: 1, elevation: -1 },
    "cell centres round half away from zero",
  );
});

Deno.test("palette gradients and lookups follow the stops", () => {
  equal(paletteStops("gray"), PALETTES.gray, "known palette");
  equal(paletteStops("unknown"), PALETTES.solar, "unknown palette falls back");
  equal(
    paletteGradient(PALETTES.gray, "linear", 2),
    "linear-gradient(to right, rgb(0,0,0) 0%," +
      "rgb(128,128,128) 50%,rgb(255,255,255) 100%)",
    "linear gray ramp",
  );
  equal(
    paletteGradient(PALETTES.gray, "sqrt", 2),
    "linear-gradient(to right, rgb(0,0,0) 0%," +
      "rgb(180,180,180) 50%,rgb(255,255,255) 100%)",
    "sqrt gray ramp",
  );
  equal(
    paletteGradient(PALETTES.solar, "unknown", 2),
    paletteGradient(PALETTES.solar, "linear", 2),
    "unknown brightness falls back to linear",
  );
  const stops = paletteGradient(PALETTES.solar, "linear").split("rgb(").length - 1;
  equal(stops, 13, "default gradient has 13 stops");

  const lut = buildLut(PALETTES.gray);
  equal(lut.length, 256 * 3, "lut has one triple per slot");
  equal([...lut.slice(0, 3)], [0, 0, 0], "lowest slot");
  equal([...lut.slice(255 * 3)], [255, 255, 255], "highest slot");
  equal(lut[127 * 3], 127, "slot 127");
  equal(lut[128 * 3], 128, "slot 128");
  for (const palette of Object.values(PALETTES)) {
    const built = buildLut(palette);
    equal(
      [...built.slice(0, 3)],
      palette[0],
      "first palette stop",
    );
    equal(
      [...built.slice(255 * 3)],
      palette[palette.length - 1],
      "last palette stop",
    );
  }
});

Deno.test("cellRgb keeps a measured zero and drops unseen cells", () => {
  const lut = buildLut(PALETTES.gray);
  const values = {
    maxima: Uint32Array.from([0, 100, SENTINEL, 50, 200, 25]),
    counts: Uint16Array.from([2, 0, 1, 1, 1, 1]),
    sentinel: SENTINEL,
  };
  equal(cellRgb(lut, values, 0, 100, "linear"), [0, 0, 0], "measured zero");
  equal(cellRgb(lut, values, 1, 100, "linear"), null, "zero count");
  equal(cellRgb(lut, values, 2, 100, "linear"), null, "sentinel");
  equal(cellRgb(lut, values, 3, 100, "linear"), [128, 128, 128], "half");
  equal(cellRgb(lut, values, 4, 100, "linear"), [255, 255, 255], "clamped");
  equal(cellRgb(lut, values, 5, 100, "sqrt"), [128, 128, 128], "sqrt curve");
  equal(cellRgb(lut, values, 5, 100, "unknown"), [64, 64, 64], "unknown curve");

  equal(cellRgb(lut, values, 3, 0, "linear"), [0, 0, 0], "zero reference");
});

Deno.test("duoCellRgb mixes both channel contributions", () => {
  const colors = [[0, 100, 0], [200, 0, 0]];
  const first = {
    maxima: Uint32Array.from([100, 0, 50, SENTINEL, 200, 25]),
    counts: Uint16Array.from([1, 1, 1, 1, 1, 1]),
    sentinel: SENTINEL,
  };
  const second = {
    maxima: Uint32Array.from([100, 0, SENTINEL, 100, 100, 100]),
    counts: Uint16Array.from([1, 1, 1, 0, 1, 1]),
    sentinel: SENTINEL,
  };
  const references = [100, 100];
  equal(
    duoCellRgb(colors, first, second, references, 0, "linear"),
    [200, 100, 0],
    "both channels add up",
  );
  equal(
    duoCellRgb(colors, first, second, references, 1, "linear"),
    null,
    "measured zeros contribute nothing",
  );
  equal(
    duoCellRgb(colors, first, second, references, 2, "linear"),
    [0, 50, 0],
    "one channel only",
  );
  equal(
    duoCellRgb(colors, first, second, references, 3, "linear"),
    null,
    "unseen cells stay transparent",
  );
  equal(
    duoCellRgb(colors, first, second, references, 4, "linear"),
    [200, 100, 0],
    "shares clamp at one",
  );
  equal(
    duoCellRgb(colors, first, second, references, 5, "sqrt"),
    [200, 50, 0],
    "the brightness curve applies to each channel",
  );
  equal(
    duoCellRgb(colors, first, second, [0, 100], 0, "linear"),
    [200, 0, 0],
    "a zero reference contributes nothing",
  );
  equal(
    duoCellRgb([[200, 0, 0], [200, 0, 0]], first, second, references, 0, "linear"),
    [255, 0, 0],
    "the sum clamps at 255",
  );
});

Deno.test("trioCellRgb paints the dominant channel only", () => {
  const channels = [
    {
      maxima: Uint32Array.from([100, 20, 0, 100, SENTINEL, 0]),
      counts: Uint16Array.from([1, 1, 1, 1, 1, 1]),
      sentinel: SENTINEL,
    },
    {
      maxima: Uint32Array.from([50, 90, 0, 0, 100, 0]),
      counts: Uint16Array.from([1, 1, 1, 1, 1, 0]),
      sentinel: SENTINEL,
    },
    {
      maxima: Uint32Array.from([0, 40, 0, 0, 100, SENTINEL]),
      counts: Uint16Array.from([1, 1, 1, 1, 1, 1]),
      sentinel: SENTINEL,
    },
  ];
  const references = [100, 100, 100];
  equal(
    trioCellRgb(channels, references, 0, "linear"),
    TRIO_COLORS[0],
    "first channel wins at full share",
  );
  equal(
    trioCellRgb(channels, references, 1, "linear"),
    TRIO_COLORS[1].map((value) => Math.round(value * 0.9)),
    "second channel wins",
  );
  equal(
    trioCellRgb(channels, references, 1, "sqrt"),
    TRIO_COLORS[1].map((value) => Math.round(value * Math.sqrt(0.9))),
    "brightness follows the dominant share",
  );
  equal(
    trioCellRgb(channels, references, 2, "linear"),
    null,
    "all-zero cells stay transparent",
  );
  equal(
    trioCellRgb(channels, references, 3, "linear"),
    TRIO_COLORS[0],
    "a zero contribution cannot win",
  );
  equal(
    trioCellRgb(channels, references, 4, "linear"),
    TRIO_COLORS[1],
    "a sentinel does not count as a value",
  );
  equal(
    trioCellRgb(channels, references, 5, "linear"),
    null,
    "zero counts stay transparent",
  );
  equal(
    trioCellRgb(channels, [0, 0, 0], 0, "linear"),
    null,
    "zero references contribute nothing",
  );
});

Deno.test("sun marker tone picks a readable warm ring with hysteresis", () => {
  const close = (actual, expected, message) => {
    if (Math.abs(actual - expected) > 1e-9) {
      throw new Error(`${message}: expected ${expected}, got ${actual}`);
    }
  };
  const lum = (rgb) => relativeLuminance(rgb);
  close(relativeLuminance([0, 0, 0]), 0, "black luminance");
  close(relativeLuminance([255, 255, 255]), 1, "white luminance");
  close(contrastRatio(1, 0), 21, "black against white");
  close(contrastRatio(0, 1), 21, "contrast is symmetric");

  // Uniform backgrounds: brown on white, yellow and orange; gold on red,
  // violet and dark discharge; amber is only needed for mixed backgrounds.
  for (const rgb of [[250, 250, 250], [255, 231, 166], [245, 156, 60]]) {
    if (sunMarkerTone([lum(rgb)]) !== "brown") {
      throw new Error(`expected brown ring on ${rgb}`);
    }
  }
  for (const rgb of [[190, 54, 62], [118, 34, 94], [86, 41, 9]]) {
    if (sunMarkerTone([lum(rgb)]) !== "gold") {
      throw new Error(`expected gold ring on ${rgb}`);
    }
  }

  // A half-dark, half-white boundary has no single extreme tone readable on
  // both sides; amber wins at its weakest part, while orange and white still
  // prefer brown and a small light sliver is ignored by the percentile.
  const halfMixed = [
    ...Array(5).fill(lum([149, 42, 80])),
    ...Array(5).fill(lum([250, 250, 250])),
  ];
  if (sunMarkerTone(halfMixed) !== "amber") {
    throw new Error("expected amber ring on a dark/white boundary");
  }
  if (sunMarkerTone(halfMixed, "gold") !== "amber") {
    throw new Error("a clear amber preference must switch from gold");
  }
  const orangeWhite = [
    ...Array(5).fill(lum([240, 130, 38])),
    ...Array(5).fill(lum([250, 250, 250])),
  ];
  if (sunMarkerTone(orangeWhite) !== "brown") {
    throw new Error("expected brown ring on an orange/white boundary");
  }
  const sliver = [
    ...Array(9).fill(lum([149, 42, 80])),
    lum([250, 250, 250]),
  ];
  if (sunMarkerTone(sliver) !== "gold") {
    throw new Error("a small light sliver must not change the gold ring");
  }

  // Near a crossover the previous tone wins unless the alternative is a
  // quarter better, so a cell border does not flip the ring back and forth.
  if (sunMarkerTone([0.18]) !== "brown") {
    throw new Error("no previous tone picks the best score");
  }
  if (sunMarkerTone([0.18], "gold") !== "gold") {
    throw new Error("gold ring must hold through a small preference");
  }
  if (sunMarkerTone([0.15], "brown") !== "brown") {
    throw new Error("brown ring must hold through a small preference");
  }
  if (sunMarkerTone([0.4], "gold") !== "brown") {
    throw new Error("a clear brown preference must switch");
  }
  if (sunMarkerTone([0.05], "brown") !== "gold") {
    throw new Error("a clear gold preference must switch");
  }
  if (sunMarkerTone([], "amber") !== "amber") {
    throw new Error("unknown background keeps the previous tone");
  }
  if (sunMarkerTone([Number.NaN], null) !== "gold") {
    throw new Error("unknown background without history falls back to gold");
  }

  equal(SUN_MARKER.rings.up, { radius: 5.2, width: 2.4 }, "day ring");
  equal(SUN_MARKER.rings.down, { radius: 4, width: 2 }, "night ring");
  equal(SUN_MARKER.tones.gold, [255, 211, 90], "gold marker tone");
  equal(SUN_MARKER.tones.amber, [199, 128, 0], "amber marker tone");
  equal(SUN_MARKER.tones.brown, [58, 28, 10], "brown marker tone");
  equal(SUN_MARKER.contrastPercentile, 0.2, "weak-spot percentile");
});

Deno.test("tooltip texts show readings, samples and coordinates", () => {
  const s = STRINGS.en;
  const formatter = { format: (value) => `[${value}]` };
  const cell = { azimuth: 354, elevation: 10 };
  equal(
    singleTooltipText(null, cell, formatter, s),
    s.noMeasurement,
    "never measured");
  equal(
    singleTooltipText({ watt: 0, count: 2 }, cell, formatter, s),
    `[0] W · ${s.samples("[2]")} · 354° / 10°`,
    "measured zero",
  );
  equal(
    channelTooltipText(
      [null, { watt: 1200, count: 5 }],
      ["Charge", "Discharge"],
      cell,
      formatter,
      s,
    ),
    `Charge: ${s.noMeasurement}\n` +
      `Discharge: [1200] W · ${s.samples("[5]")}\n354° / 10°`,
    "channel lines and coordinates",
  );
});
