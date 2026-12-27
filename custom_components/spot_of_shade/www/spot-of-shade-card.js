/**
 * Spot of Shade — an interactive heatmap card.
 *
 * One entry per card. The card reads the stored arrays through the
 * integration's WebSocket API and draws them on a canvas; the PNG stays the
 * picture for notifications, the app and the watch.
 */

// version of this card module, independent of the integration version
const CARD_VERSION = "0.1.1";
const API_VERSION = 4;
/** a "latest" reading older than this no longer claims to be current */
const READING_MAX_AGE = 30 * 60;
const READING_MODES = ["none", "latest", "max", "both"];
const LABEL_MODES = ["auto", "none", "degrees", "bearings"];
const BRIGHTNESS_MODES = ["linear", "sqrt"];
const CROP_MODES = ["auto", "full"];

const PALETTES = {
  solar: [
    [6, 9, 22],
    [40, 24, 78],
    [112, 32, 96],
    [190, 54, 62],
    [240, 130, 38],
    [255, 214, 110],
    [255, 250, 226],
  ],
  magma: [
    [0, 0, 4],
    [28, 16, 68],
    [79, 18, 123],
    [129, 37, 129],
    [181, 54, 122],
    [229, 80, 100],
    [251, 135, 97],
    [254, 194, 135],
    [252, 253, 191],
  ],
  viridis: [
    [68, 1, 84],
    [72, 36, 117],
    [65, 68, 135],
    [53, 95, 141],
    [42, 120, 142],
    [33, 145, 140],
    [34, 168, 132],
    [68, 191, 112],
    [122, 209, 81],
    [189, 223, 38],
    [253, 231, 37],
  ],
  gray: [
    [0, 0, 0],
    [255, 255, 255],
  ],
};

const DUO_COLORS = {
  "teal-amber": [[0, 179, 134], [255, 122, 26]],
  "blue-orange": [[40, 110, 255], [255, 140, 0]],
  "green-magenta": [[0, 190, 90], [215, 45, 190]],
};
const DUO_SCALES = ["channel", "shared"];
const TRIO_COLORS = [[0, 158, 115], [0, 114, 178], [213, 94, 0]];

// The sun marker is an open ring so the measured cell stays visible beneath
// it. Above the horizon it is larger and heavier than below the horizon; both
// pick a warm tone that contrasts with the weakest part of the ring's own
// background band.
const SUN_MARKER = {
  tones: {
    gold: [255, 211, 90],
    amber: [199, 128, 0],
    brown: [58, 28, 10],
  },
  rings: {
    up: { radius: 5.2, width: 2.4 },
    down: { radius: 4, width: 2 },
  },
  switchRatio: 1.25,
  contrastPercentile: 0.2,
};

const BEARINGS = {
  de: ["N", "NO", "O", "SO", "S", "SW", "W", "NW"],
  en: ["N", "NE", "E", "SE", "S", "SW", "W", "NW"],
};

const STRINGS = {
  en: {
    loading: "Loading heatmap …",
    noMarker: (entity) =>
      `The entity ${entity} carries no Spot of Shade marker.`,
    apiTooOld:
      "The integration is too old for this card (card API ≥ 4 required).",
    apiTooNew:
      "The installed integration uses a newer card API than the card script " +
      "loaded in your browser supports. Reload without cache: ⇧⌘R on macOS, " +
      "⌥⌘R in Safari, Ctrl+Shift+R on Windows/Linux.",
    uncompressable: "This browser cannot decompress the payload.",
    unknownFormat: "Unknown data format.",
    cellCount: "The cell count does not match the grid.",
    payloadLength: "The payload has the wrong length.",
    noMeasurement: "No measurement",
    samples: (count) => `${count} measurements`,
    stats: (cells, samples) => `${cells} cells · ${samples} measurements`,
    aria: (title, cells, samples) =>
      `${title}: ${cells} filled cells, ${samples} measurements`,
    notLoaded: "The service is not loaded.",
    notFound: "The service no longer exists.",
    unauthorized: "No read permission for this service.",
    loadFailed: (code) => `The heatmap could not be loaded: ${code}`,
    latest: "Latest",
    maxHere: "Maximum here",
    overLimit: (limit) => `(over the limit ${limit} W)`,
    nowTitle: (value, ago) => `Latest ${value} · reported ${ago}`,
    maxTitle: (value, samples) => `Maximum here ${value} · ${samples}`,
    duoDescription:
      "Two Spot of Shade services overlaid: one colour per service, mixed, " +
      "where both were measured at the same sun position.",
    gridMismatch:
      "The two services do not match: they need the same cell size and a shared " +
      "cell lattice.",
    locationMismatch:
      "The two services use different locations. Set the same location on " +
      "both under Reconfigure → Location.",
    sameEntry: "Choose two different services.",
    chooseSecond: "Choose a second status sensor.",
    duoGridSize: (first, firstSize, second, secondSize) =>
      `${first} uses ${firstSize}° cells, ${second} uses ${secondSize}° cells. ` +
      'Set the "Grid resolution" to the same value on both services under ' +
      "Reconfigure.",
    duoGridAlignIntro: (cellSize) =>
      "Both services need the same cell size and a shared cell lattice " +
      `(${cellSize}° cells).`,
    duoGridAlignAzimuth: (label, to, max) =>
      `${label}: set "Azimuth from" to ${to}° and keep "Azimuth to" at ` +
      `${max}°.`,
    duoGridAlignAzimuthFull: (label, from, to) =>
      `${label}: set both "Azimuth from" and "Azimuth to" from ${from}° ` +
      `to ${to}° (full circle).`,
    duoGridAlignElevation: (label, from, to) =>
      `${label}: set "Elevation down to" to ${to}° (currently ${from}°).`,
    duoGridAlignFooter:
      "A lower start expands the grid and drops no measurements.",
    duoAria: (title, first, second) =>
      `${title}: ${first} and ${second} overlaid`,
    trioDescription:
      "Experimental: three services overlaid, dominant channel only. The card " +
      "may change or be removed.",
    trioGridMismatch:
      "The three services do not match: they need the same cell size and a " +
      "shared cell lattice.",
    trioLocationMismatch:
      "The three services use different locations. Set the same location on " +
      "all three under Reconfigure → Location.",
    trioSameEntry: "Choose three different services.",
    chooseThird: "Choose a third status sensor.",
    trioGridSize: (first, firstSize, second, secondSize, third, thirdSize) =>
      `${first} uses ${firstSize}° cells, ${second} uses ${secondSize}° cells, ` +
      `${third} uses ${thirdSize}° cells. Set the "Grid resolution" to the ` +
      "same value on all three services under Reconfigure.",
    trioGridAlignIntro: (cellSize) =>
      "All three services need the same cell size and a shared cell lattice " +
      `(${cellSize}° cells).`,
    trioAria: (title, first, second, third) =>
      `${title}: ${first}, ${second} and ${third} overlaid`,
    description:
      "Heatmap: power per sun position, with measured values along the sun " +
      "paths.",
    editor: {
      entity: "Status sensor",
      title: "Title (optional)",
      palette: "Palette",
      brightness: "Brightness curve",
      sqrt: "Boost low values",
      linear: "Linear",
      crop: "Crop",
      auto: "As configured",
      full: "Full grid",
      labels: "Azimuth labels",
      none: "None",
      degrees: "Degrees",
      bearings: "Compass letters",
      showSun: "Sun path",
      showSolstice: "Solstice paths",
      showLegend: "Legend",
      showStats: "Statistics",
      readings: "Readings at the current sun position",
      readingsNone: "None",
      readingsLatest: "Latest value",
      readingsMax: "Maximum",
      readingsBoth: "Both",
      solar: "Solar (warm)",
      magma: "Magma (vivid)",
      viridis: "Viridis (green-yellow)",
      gray: "Greyscale",
    },
    duoEditor: {
      entity: "Status sensor (first channel)",
      entitySecond: "Status sensor (second channel)",
      label: "Name of the first channel (optional)",
      labelSecond: "Name of the second channel (optional)",
      colors: "Colour pair",
      colorTealAmber: "Teal and amber",
      colorBlueOrange: "Blue and orange",
      colorGreenMagenta: "Green and magenta",
      scale: "Brightness scale",
      scaleChannel: "Per channel",
      scaleShared: "Shared scale",
      cropAuto: "Service crops",
      labelsAuto: "Same as first service",
    },
    trioEditor: {
      lab: "Experiment",
      note:
        "Three services overlaid, dominant channel only. The card may change " +
        "or be removed.",
      entity: "Status sensor (first channel)",
      entitySecond: "Status sensor (second channel)",
      entityThird: "Status sensor (third channel)",
      label: "Name of the first channel (optional)",
      labelSecond: "Name of the second channel (optional)",
      labelThird: "Name of the third channel (optional)",
      cropAuto: "Service crops",
      labelsAuto: "Same as first service",
    },
  },
  de: {
    loading: "Lade Heatmap …",
    noMarker: (entity) =>
      `Die Entität ${entity} trägt keine Spot-of-Shade-Kennung.`,
    apiTooOld:
      "Die Integration ist zu alt für diese Karte (Karten-API ≥ 4 nötig).",
    apiTooNew:
      "Die installierte Integration nutzt eine neuere Karten-API, als das im " +
      "Browser geladene Kartenskript unterstützt. Lade die Seite ohne Cache " +
      "neu: ⇧⌘R unter macOS, ⌥⌘R in Safari, Strg+Umschalt+R unter Windows/Linux.",
    uncompressable: "Dieser Browser kann die Daten nicht entpacken.",
    unknownFormat: "Unbekanntes Datenformat.",
    cellCount: "Die Anzahl der Zellen passt nicht zum Raster.",
    payloadLength: "Die Nutzdaten haben die falsche Länge.",
    noMeasurement: "Keine Messung",
    samples: (count) => `${count} Messungen`,
    stats: (cells, samples) => `${cells} Zellen · ${samples} Messungen`,
    aria: (title, cells, samples) =>
      `${title}: ${cells} belegte Zellen, ${samples} Messungen`,
    notLoaded: "Der Dienst ist nicht geladen.",
    notFound: "Der Dienst existiert nicht mehr.",
    unauthorized: "Keine Leseberechtigung für diesen Dienst.",
    loadFailed: (code) => `Die Heatmap konnte nicht geladen werden: ${code}`,
    latest: "Zuletzt",
    maxHere: "Maximum hier",
    overLimit: (limit) => `(über dem Limit ${limit} W)`,
    nowTitle: (value, ago) => `Zuletzt ${value} · gemeldet ${ago}`,
    maxTitle: (value, samples) => `Maximum hier ${value} · ${samples}`,
    duoDescription:
      "Zwei Spot-of-Shade-Dienste überlagert: eine Farbe je Dienst, gemischt, " +
      "wo beide an derselben Sonnenposition gemessen haben.",
    gridMismatch:
      "Die beiden Dienste passen nicht zusammen: nötig sind dieselbe Zellgröße " +
      "und eine gemeinsame Rasterausrichtung.",
    locationMismatch:
      "Die beiden Dienste nutzen unterschiedliche Standorte. Stelle unter " +
      "Neu konfigurieren → Standort bei beiden denselben Standort ein.",
    sameEntry: "Wähle zwei verschiedene Dienste.",
    chooseSecond: "Wähle einen zweiten Status-Sensor.",
    duoGridSize: (first, firstSize, second, secondSize) =>
      `${first} nutzt ${firstSize}°-Zellen, ${second} nutzt ${secondSize}°-Zellen. ` +
      "Stelle bei beiden Diensten unter Neu konfigurieren die " +
      "„Raster-Auflösung“ gleich ein.",
    duoGridAlignIntro: (cellSize) =>
      "Beide Dienste brauchen dieselbe Zellgröße und eine gemeinsame " +
      `Rasterausrichtung (${cellSize}°-Zellen).`,
    duoGridAlignAzimuth: (label, to, max) =>
      `${label}: „Azimut von“ auf ${to}° setzen, „Azimut bis“ bleibt ${max}°.`,
    duoGridAlignAzimuthFull: (label, from, to) =>
      `${label}: „Azimut von“ und „Azimut bis“ von ${from}° auf ${to}° ` +
      "setzen (voller Kreis).",
    duoGridAlignElevation: (label, from, to) =>
      `${label}: „Höhenwinkel ab“ auf ${to}° setzen (statt ${from}°).`,
    duoGridAlignFooter:
      "Ein niedrigerer Beginn erweitert das Raster und schneidet keine " +
      "Messwerte ab.",
    duoAria: (title, first, second) =>
      `${title}: ${first} und ${second} überlagert`,
    trioDescription:
      "Experimentell: drei Dienste überlagert, nur der dominierende Kanal. Die " +
      "Karte kann sich ändern oder entfallen.",
    trioGridMismatch:
      "Die drei Dienste passen nicht zusammen: nötig sind dieselbe Zellgröße " +
      "und eine gemeinsame Rasterausrichtung.",
    trioLocationMismatch:
      "Die drei Dienste nutzen unterschiedliche Standorte. Stelle unter Neu " +
      "konfigurieren → Standort bei allen drei Diensten denselben Standort ein.",
    trioSameEntry: "Wähle drei verschiedene Dienste.",
    chooseThird: "Wähle einen dritten Status-Sensor.",
    trioGridSize: (first, firstSize, second, secondSize, third, thirdSize) =>
      `${first} nutzt ${firstSize}°-Zellen, ${second} nutzt ${secondSize}°-Zellen, ` +
      `${third} nutzt ${thirdSize}°-Zellen. Stelle bei allen drei Diensten ` +
      "unter Neu konfigurieren die „Raster-Auflösung“ gleich ein.",
    trioGridAlignIntro: (cellSize) =>
      "Alle drei Dienste brauchen dieselbe Zellgröße und eine gemeinsame " +
      `Rasterausrichtung (${cellSize}°-Zellen).`,
    trioAria: (title, first, second, third) =>
      `${title}: ${first}, ${second} und ${third} überlagert`,
    // not rendered: the card picker only knows the English description
    description:
      "Heatmap: Leistung je Sonnenposition, mit Messwerten entlang der " +
      "Sonnenbahnen.",
    editor: {
      entity: "Status-Sensor",
      title: "Titel (optional)",
      palette: "Palette",
      brightness: "Helligkeitskurve",
      sqrt: "Schwache Werte verstärken",
      linear: "Linear",
      crop: "Zuschnitt",
      auto: "Wie konfiguriert",
      full: "Volles Raster",
      labels: "Azimut-Beschriftung",
      none: "Keine",
      degrees: "Gradzahlen",
      bearings: "Himmelsrichtungen",
      showSun: "Sonnenbahn",
      showSolstice: "Sonnenwenden-Bahnen",
      showLegend: "Legende",
      showStats: "Statistik",
      readings: "Werte an der aktuellen Sonnenposition",
      readingsNone: "Keine",
      readingsLatest: "Letzter Wert",
      readingsMax: "Maximum",
      readingsBoth: "Beides",
      solar: "Solar (warm)",
      magma: "Magma (kräftig)",
      viridis: "Viridis (grün-gelb)",
      gray: "Graustufen",
    },
    duoEditor: {
      entity: "Status-Sensor (erster Kanal)",
      entitySecond: "Status-Sensor (zweiter Kanal)",
      label: "Name des ersten Kanals (optional)",
      labelSecond: "Name des zweiten Kanals (optional)",
      colors: "Farbpaar",
      colorTealAmber: "Türkis und Bernstein",
      colorBlueOrange: "Blau und Orange",
      colorGreenMagenta: "Grün und Magenta",
      scale: "Helligkeitsskala",
      scaleChannel: "Je Kanal",
      scaleShared: "Gemeinsame Skala",
      cropAuto: "Zuschnitt der Dienste",
      labelsAuto: "Wie beim ersten Dienst",
    },
    trioEditor: {
      lab: "Experiment",
      note:
        "Drei Dienste überlagert, nur der dominierende Kanal. Die Karte kann " +
        "sich ändern oder entfallen.",
      entity: "Status-Sensor (erster Kanal)",
      entitySecond: "Status-Sensor (zweiter Kanal)",
      entityThird: "Status-Sensor (dritter Kanal)",
      label: "Name des ersten Kanals (optional)",
      labelSecond: "Name des zweiten Kanals (optional)",
      labelThird: "Name des dritten Kanals (optional)",
      cropAuto: "Zuschnitt der Dienste",
      labelsAuto: "Wie beim ersten Dienst",
    },
  },
};

/** A language with its own entry in STRINGS, from the Home Assistant UI. */
function uiLanguage(hass) {
  const code = String(hass?.language || "en")
    .toLowerCase()
    .split(/[-_]/)[0];
  return Object.prototype.hasOwnProperty.call(STRINGS, code) ? code : "en";
}

function strings(hass) {
  return STRINGS[uiLanguage(hass)];
}

// Pure helpers: no DOM, no `this`, so `tests/js` can exercise them with deno.
// Everything that paints or listens stays on the element and is checked in a
// browser instead.

function brightnessOf(share, mode) {
  return mode === "sqrt" ? Math.sqrt(share) : share;
}

function linearChannel(value) {
  const channel = value / 255;
  return channel <= 0.04045
    ? channel / 12.92
    : Math.pow((channel + 0.055) / 1.055, 2.4);
}

/** WCAG relative luminance of an sRGB triple with channels in 0..255. */
function relativeLuminance(rgb) {
  return (
    0.2126 * linearChannel(rgb[0]) +
    0.7152 * linearChannel(rgb[1]) +
    0.0722 * linearChannel(rgb[2])
  );
}

function contrastRatio(first, second) {
  const brighter = Math.max(first, second);
  const darker = Math.min(first, second);
  return (brighter + 0.05) / (darker + 0.05);
}

const SUN_MARKER_LUMINANCE = {
  gold: relativeLuminance(SUN_MARKER.tones.gold),
  amber: relativeLuminance(SUN_MARKER.tones.amber),
  brown: relativeLuminance(SUN_MARKER.tones.brown),
};

/**
 * Lower-tail contrast of a tone against the ring band: the tone must contrast
 * with the weakest part of the band, not just with its average. A low
 * percentile ignores a thin path line or anti-aliased cell edge crossing the
 * ring while still seeing a half of the marker on a different surface.
 */
function sunMarkerScore(
  luminances,
  toneLuminance,
  percentile = SUN_MARKER.contrastPercentile
) {
  if (!luminances || !luminances.length) return null;
  const contrasts = luminances
    .map((luminance) => contrastRatio(toneLuminance, luminance))
    .sort((first, second) => first - second);
  const index = Math.min(
    contrasts.length - 1,
    Math.floor((contrasts.length - 1) * percentile)
  );
  return contrasts[index];
}

/**
 * Pick the sun marker tone for the ring band. A previous tone stays until
 * another candidate is clearly better at the band's weak spot, so cell edges
 * do not make the ring flicker between the warm tones.
 */
function sunMarkerTone(
  luminances,
  previous = null,
  switchRatio = SUN_MARKER.switchRatio
) {
  const valid = (luminances || []).filter(Number.isFinite);
  if (!valid.length) return previous || "gold";
  let preferred = null;
  let best = -Infinity;
  for (const tone of Object.keys(SUN_MARKER_LUMINANCE)) {
    const score = sunMarkerScore(valid, SUN_MARKER_LUMINANCE[tone]);
    if (score > best) {
      best = score;
      preferred = tone;
    }
  }
  if (
    !previous ||
    previous === preferred ||
    SUN_MARKER_LUMINANCE[previous] === undefined
  ) {
    return preferred || "gold";
  }
  const current = sunMarkerScore(valid, SUN_MARKER_LUMINANCE[previous]);
  return best >= current * switchRatio ? preferred : previous;
}

/** Round to whole degrees, halves away from zero like the Python grid. */
function roundDegrees(value) {
  return value >= 0 ? Math.floor(value + 0.5) : Math.ceil(value - 0.5);
}

/**
 * Seconds between sun marker updates so it moves about one pixel per step.
 * Clamped to one to five minutes; degrades to one minute without a plot.
 */
function sunTickSeconds(pixelsPerDegree, degreesPerMinute = 0.3) {
  if (
    !Number.isFinite(pixelsPerDegree) ||
    pixelsPerDegree <= 0 ||
    !Number.isFinite(degreesPerMinute) ||
    degreesPerMinute <= 0
  ) {
    return 60;
  }
  const seconds = 60 / (pixelsPerDegree * degreesPerMinute);
  return Math.max(60, Math.min(300, Math.round(seconds / 10) * 10));
}

function cellAt(grid, azimuth, elevation) {
  if (!Number.isFinite(azimuth) || !Number.isFinite(elevation)) return null;
  const el = roundDegrees(elevation);
  if (el < grid.elevation_min || el > grid.elevation_max) return null;
  const az = ((roundDegrees(azimuth) % 360) + 360) % 360;
  const offset = ((az - grid.azimuth_min) % 360 + 360) % 360;
  if (offset >= grid.azimuth_span) return null;
  const column = Math.floor(offset / grid.cell_size);
  const row = Math.floor((el - grid.elevation_min) / grid.cell_size);
  if (row >= grid.rows) return null;
  return row * grid.columns + column;
}

function cellReading(values, index) {
  const maximum = values.maxima[index];
  const count = values.counts[index];
  if (maximum === values.sentinel || !count) return null;
  return { watt: maximum, count };
}

function duoColor(shareFirst, shareSecond, colors, brightnessMode) {
  const scheme = colors || DUO_COLORS["teal-amber"];
  const first = brightnessOf(Math.max(0, Math.min(1, shareFirst)), brightnessMode);
  const second = brightnessOf(Math.max(0, Math.min(1, shareSecond)), brightnessMode);
  return [0, 1, 2].map((channel) =>
    Math.min(
      255,
      Math.round(scheme[0][channel] * first + scheme[1][channel] * second)
    )
  );
}

function duoReferences(data, crop, scale) {
  if (!data) return [-1, -1];
  const full = crop === "full";
  if (scale === "shared") {
    const shared = full ? data.reference : data.window_reference;
    return [shared, shared];
  }
  const channels = data.channels || [];
  return [0, 1].map((index) => {
    const channel = channels[index];
    if (!channel) return -1;
    return full ? channel.reference : channel.window_reference;
  });
}

function trioReferences(data, crop) {
  if (!data) return [-1, -1, -1];
  const full = crop === "full";
  const channels = data.channels || [];
  return [0, 1, 2].map((index) => {
    const channel = channels[index];
    if (!channel) return -1;
    return full ? channel.reference : channel.window_reference;
  });
}

function trioColor(shares, brightnessMode, colors = TRIO_COLORS) {
  let dominant = -1;
  let best = 0;
  for (let channel = 0; channel < 3; channel += 1) {
    const share = Number(shares?.[channel] ?? 0);
    if (share > best) {
      best = share;
      dominant = channel;
    }
  }
  if (dominant < 0) return [0, 0, 0];
  const factor = brightnessOf(Math.max(0, Math.min(1, best)), brightnessMode);
  return colors[dominant].map((value) => Math.round(value * factor));
}

function duoGradient(color, brightnessMode, steps = 12) {
  const parts = [];
  for (let step = 0; step <= steps; step += 1) {
    const share = step / steps;
    const factor = brightnessOf(share, brightnessMode);
    const rgb = color.map((value) => Math.round(value * factor));
    parts.push(
      `rgb(${rgb.join(",")}) ${Math.round(share * 100)}%`
    );
  }
  return `linear-gradient(to right, ${parts.join(",")})`;
}

function gridAlignmentMany(grids) {
  if (!Array.isArray(grids) || !grids.length) return null;
  if (grids.some((grid) => !grid)) return null;
  const sizes = grids.map((grid) => Number(grid.cell_size));
  if (sizes.some((size) => !Number.isFinite(size))) return null;
  const size = sizes[0];
  if (sizes.some((item) => item !== size)) {
    return { cellSize: null, cellSizes: sizes, azimuth: [], elevation: [] };
  }
  const azimuth = [];
  const elevation = [];
  grids.forEach((grid, index) => {
    const start = Number(grid.azimuth_min);
    const span = Number(grid.azimuth_span);
    if (Number.isFinite(start) && Number.isFinite(span)) {
      const aligned = Math.floor(start / size) * size;
      if (aligned !== start) {
        // a full circle keeps its shape only when both bounds move together
        const full = span === 360;
        const upper = full ? aligned : (start + span) % 360 || 360;
        azimuth.push({ index, from: start, to: aligned, max: upper, full });
      }
    }
    const floor = Number(grid.elevation_min);
    if (Number.isFinite(floor)) {
      const aligned = Math.floor(floor / size) * size;
      if (aligned !== floor) {
        elevation.push({ index, from: floor, to: aligned });
      }
    }
  });
  return { cellSize: size, cellSizes: sizes, azimuth, elevation };
}

function gridAlignment(first, second) {
  return gridAlignmentMany([first, second]);
}

function azimuthLabel(labels, bearings, azimuth) {
  const value = ((azimuth % 360) + 360) % 360;
  if (labels === "bearings") {
    return bearings[Math.round(value / 45) % 8];
  }
  const rounded = ((roundDegrees(value) % 360) + 360) % 360;
  return `${rounded}°`;
}

function azimuthLabels({
  labels,
  bearings,
  span,
  azimuthMin,
  plotW,
  measureText,
  gap = 8,
}) {
  if (labels === "none" || !(span > 0) || !(plotW > 0)) return [];
  const labelAt = (azimuth) => ({
    azimuth: ((azimuth % 360) + 360) % 360,
    label: azimuthLabel(labels, bearings, azimuth),
  });
  const candidates = (step) => {
    const result = [];
    for (let azimuth = Math.ceil(azimuthMin / step) * step;
         azimuth < azimuthMin + span; azimuth += step) {
      result.push(labelAt(azimuth));
    }
    return result;
  };
  const base = span <= 60 ? 10 : span <= 120 ? 15 : 30;
  const steps =
    labels === "bearings"
      ? [45, 90]
      : [10, 15, 30, 45, 60, 90, 120, 180].filter((step) => step >= base);
  for (const step of steps) {
    const list = candidates(step);
    if (!list.length) continue;
    const width = Math.max(...list.map((item) => measureText(item.label)));
    if ((plotW * step) / span >= width + gap) return list;
  }
  return [];
}

function readingFromState(state, age) {
  const raw =
    state.state === "unavailable" || state.state === "unknown"
      ? NaN
      : Number(state.state);
  if (!Number.isFinite(raw)) return { watt: null, age, stale: false };
  const unit = state.attributes?.unit_of_measurement;
  let watt;
  if (unit === "kW") watt = raw * 1000;
  else if (!unit || unit === "W") watt = raw;
  else return { watt: null, age, stale: false };
  if (age !== null && age > READING_MAX_AGE) {
    return { watt: null, age, stale: true };
  }
  return { watt: Math.max(0, watt), age, stale: false };
}

function labelsMode(config, data) {
  return config.labels === "auto" ? data?.labels ?? "none" : config.labels;
}

function apiVersionState(version) {
  if (!Number.isFinite(version) || version < API_VERSION) return "old";
  if (version > API_VERSION) return "new";
  return "ok";
}

function sourceAge(reported, now = Date.now()) {
  if (!reported) return null;
  const at = Date.parse(reported);
  if (!Number.isFinite(at)) return null;
  return Math.max(0, (now - at) / 1000);
}

function entityOptionLabel(entity, hass) {
  const entry = hass?.entities?.[entity];
  const device = entry?.device_id ? hass?.devices?.[entry.device_id] : null;
  const deviceName = device?.name_by_user?.trim() || device?.name?.trim();
  if (deviceName) return deviceName;
  const friendly = hass?.states?.[entity]?.attributes?.friendly_name?.trim();
  return friendly || entity;
}

function entitySignature(current, entities, hass) {
  const names = entities.map((entity) => entityOptionLabel(entity, hass));
  return [current || "", ...entities, ...names].join("\u0000");
}

function cardConfig(raw, kind) {
  const name =
    kind === "duo"
      ? "Spot of Shade Duo"
      : kind === "trio"
      ? "Spot of Shade Trio"
      : "Spot of Shade";
  if (!raw || typeof raw.entity !== "string" || !raw.entity) {
    throw new Error(`${name}: 'entity' must be a status sensor`);
  }
  if (kind === "duo") {
    const config = {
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
      ...raw,
    };
    if (typeof config.entity_second !== "string") config.entity_second = "";
    if (!DUO_COLORS[config.colors]) config.colors = "teal-amber";
    if (!DUO_SCALES.includes(config.scale)) config.scale = "channel";
    if (!LABEL_MODES.includes(config.labels)) config.labels = "auto";
    if (!BRIGHTNESS_MODES.includes(config.brightness)) {
      config.brightness = "linear";
    }
    if (!CROP_MODES.includes(config.crop)) config.crop = "auto";
    if (!READING_MODES.includes(config.readings)) config.readings = "both";
    return config;
  }
  if (kind === "trio") {
    const config = {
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
      ...raw,
    };
    if (typeof config.entity_second !== "string") config.entity_second = "";
    if (typeof config.entity_third !== "string") config.entity_third = "";
    if (!LABEL_MODES.includes(config.labels)) config.labels = "auto";
    if (!BRIGHTNESS_MODES.includes(config.brightness)) {
      config.brightness = "linear";
    }
    if (!CROP_MODES.includes(config.crop)) config.crop = "auto";
    if (!READING_MODES.includes(config.readings)) config.readings = "both";
    return config;
  }
  const config = {
    palette: "solar",
    brightness: "linear",
    crop: "auto",
    labels: "auto",
    show_sun: true,
    show_solstice: true,
    show_legend: true,
    show_stats: true,
    readings: "both",
    ...raw,
  };
  if (!PALETTES[config.palette]) config.palette = "solar";
  if (!LABEL_MODES.includes(config.labels)) config.labels = "auto";
  if (!READING_MODES.includes(config.readings)) config.readings = "both";
  return config;
}

function statusEntities(hass) {
  if (!hass?.entities) return [];
  return Object.entries(hass.entities)
    .filter(
      ([, entry]) =>
        entry.platform === "spot_of_shade" &&
        entry.translation_key === "status" &&
        !entry.disabled_by &&
        !entry.hidden_by,
    )
    .map(([entity]) => entity)
    .sort();
}

function agoParts(seconds) {
  if (seconds < 5400) {
    return [-Math.max(1, Math.round(seconds / 60)), "minute"];
  }
  if (seconds < 172800) {
    return [-Math.round(seconds / 3600), "hour"];
  }
  return [-Math.round(seconds / 86400), "day"];
}

function latestReadingText(reading, limit, formatter, s, ago) {
  const over = reading.watt !== null && limit > 0 && reading.watt > limit;
  const value =
    reading.watt === null
      ? null
      : `${formatter.format(Math.round(reading.watt))} W`;
  let text = `${s.latest} `;
  if (value === null) {
    text += "–";
    if (reading.stale && reading.age !== null) {
      text += ` (${ago(reading.age)})`;
    }
  } else {
    text += value;
    if (over) text += ` ${s.overLimit(formatter.format(limit))}`;
  }
  return { text, value, over };
}

function maxReadingText(cell, formatter, s) {
  if (cell === null) return { text: `${s.maxHere} –`, value: null, title: null };
  const value = `${formatter.format(cell.watt)} W`;
  return {
    text: `${s.maxHere} ${value}`,
    value,
    title: s.maxTitle(value, s.samples(formatter.format(cell.count))),
  };
}

function latestMarkerTitle(value, ago, s) {
  return ago === null ? `${s.latest} ${value}` : s.nowTitle(value, ago);
}

function duoGridMismatchText(config, hass, s) {
  const first = hass?.states?.[config.entity];
  const second = hass?.states?.[config.entity_second];
  const alignment = gridAlignment(
    first?.attributes?.grid,
    second?.attributes?.grid,
  );
  if (!alignment) return s.gridMismatch;
  const configured = [config.label, config.label_second];
  const entities = [config.entity, config.entity_second];
  const names = [first, second].map((state, index) => {
    const text =
      typeof configured[index] === "string" ? configured[index].trim() : "";
    return text || state?.attributes?.friendly_name || entities[index];
  });
  if (alignment.cellSize === null) {
    return s.duoGridSize(
      names[0],
      alignment.cellSizes[0],
      names[1],
      alignment.cellSizes[1],
    );
  }
  if (!alignment.azimuth.length && !alignment.elevation.length) {
    return s.gridMismatch;
  }
  const parts = [s.duoGridAlignIntro(alignment.cellSize)];
  for (const item of alignment.azimuth) {
    parts.push(
      item.full
        ? s.duoGridAlignAzimuthFull(names[item.index], item.from, item.to)
        : s.duoGridAlignAzimuth(names[item.index], item.to, item.max),
    );
  }
  for (const item of alignment.elevation) {
    parts.push(s.duoGridAlignElevation(names[item.index], item.from, item.to));
  }
  parts.push(s.duoGridAlignFooter);
  return parts.join(" ");
}

function trioGridMismatchText(config, hass, s) {
  const configured = [
    config.label,
    config.label_second,
    config.label_third,
  ];
  const entities = [
    config.entity,
    config.entity_second,
    config.entity_third,
  ];
  const states = entities.map((entity) => hass?.states?.[entity]);
  const alignment = gridAlignmentMany(
    states.map((state) => state?.attributes?.grid),
  );
  if (!alignment) return s.trioGridMismatch;
  const names = states.map((state, index) => {
    const text =
      typeof configured[index] === "string" ? configured[index].trim() : "";
    return text || state?.attributes?.friendly_name || entities[index];
  });
  if (alignment.cellSize === null) {
    return s.trioGridSize(
      names[0],
      alignment.cellSizes[0],
      names[1],
      alignment.cellSizes[1],
      names[2],
      alignment.cellSizes[2],
    );
  }
  if (!alignment.azimuth.length && !alignment.elevation.length) {
    return s.trioGridMismatch;
  }
  const parts = [s.trioGridAlignIntro(alignment.cellSize)];
  for (const item of alignment.azimuth) {
    parts.push(
      item.full
        ? s.duoGridAlignAzimuthFull(names[item.index], item.from, item.to)
        : s.duoGridAlignAzimuth(names[item.index], item.to, item.max),
    );
  }
  for (const item of alignment.elevation) {
    parts.push(s.duoGridAlignElevation(names[item.index], item.from, item.to));
  }
  parts.push(s.duoGridAlignFooter);
  return parts.join(" ");
}

function errorText(error, s, card = "single", gridMismatch = null) {
  const code = error?.code || error?.message || String(error);
  if (code === "grid_mismatch" && (card === "duo" || card === "trio")) {
    return gridMismatch();
  }
  if (
    code === "location_mismatch" && (card === "duo" || card === "trio")
  ) {
    return card === "trio" ? s.trioLocationMismatch : s.locationMismatch;
  }
  if (code === "same_entry" && (card === "duo" || card === "trio")) {
    return card === "trio" ? s.trioSameEntry : s.sameEntry;
  }
  if (code === "not_loaded") return s.notLoaded;
  if (code === "not_found") return s.notFound;
  if (code === "unauthorized") return s.unauthorized;
  return s.loadFailed(code);
}

function channelLabels(config, channels, keys) {
  const list = channels || [];
  return keys.map((key, index) => {
    const value = config?.[key];
    const text = typeof value === "string" ? value.trim() : "";
    return text || list[index]?.title || "";
  });
}

function retryDelay(attempt) {
  return Math.min(60_000, 5_000 * attempt);
}

async function sunBatchOrFallback(callWS, entryIds) {
  try {
    const sun = await callWS({
      type: "spot_of_shade/sun",
      entry_ids: entryIds,
    });
    if (sun && Array.isArray(sun.source_reported)) {
      return { sun, reported: sun.source_reported };
    }
  } catch {
    /* an integration before the batch field answers the old way below */
  }
  const results = await Promise.allSettled(
    entryIds.map((entryId) =>
      callWS({ type: "spot_of_shade/sun", entry_id: entryId })
    ),
  );
  const suns = results.map((result) =>
    result.status === "fulfilled" ? result.value : null
  );
  const sun = suns.find(Boolean) ?? null;
  if (!sun) return null;
  return {
    sun,
    reported: suns.map((item) => item?.source_reported ?? null),
  };
}

function nextImageTokens(entities, states, lastTokens) {
  let changed = false;
  const tokens = entities.map((entity, index) => {
    const token = entity ? states?.[entity]?.state : null;
    if (token && token !== lastTokens[index]) {
      changed = true;
      return token;
    }
    return lastTokens[index];
  });
  return { changed, tokens };
}

function imageTokenChanged(token, last) {
  return Boolean(token && token !== last);
}

function duoMissingMessage(config, hass, s) {
  const first = hass?.states?.[config.entity]?.attributes?.entry_id;
  if (!first) return s.noMarker(config.entity);
  if (!config.entity_second) return s.chooseSecond;
  return s.noMarker(config.entity_second);
}

function trioMissingMessage(config, hass, s) {
  const id = (entity) => hass?.states?.[entity]?.attributes?.entry_id;
  const first = id(config.entity);
  const second = id(config.entity_second);
  if (!first) return s.noMarker(config.entity);
  if (!config.entity_second) return s.chooseSecond;
  if (!second) return s.noMarker(config.entity_second);
  if (!config.entity_third) return s.chooseThird;
  return s.noMarker(config.entity_third);
}

function windowFor(config, data) {
  if (!data) return null;
  if (config?.crop === "full") {
    const grid = data.grid;
    return {
      azimuth_min: grid.azimuth_min,
      azimuth_max: (grid.azimuth_min + grid.azimuth_span) % 360 || 360,
      elevation_min: grid.elevation_min,
      elevation_max: grid.elevation_max,
      column0: 0,
      row0: 0,
      columns: grid.columns,
      rows: grid.rows,
      cropped: false,
    };
  }
  return data.window;
}

function viewSpan(view) {
  return ((view.azimuth_max - view.azimuth_min + 360) % 360) || 360;
}

function scaleReference(config, data) {
  if (!data) return -1;
  if (config?.crop === "full" || data.window_reference < 0) {
    return data.reference;
  }
  return data.window_reference;
}

function elevationY(elevation, y0, height, view) {
  const span = view.elevation_max - view.elevation_min || 1;
  return y0 + ((view.elevation_max - elevation) / span) * height;
}

function azimuthX(azimuth, x0, width, view) {
  const span = viewSpan(view);
  const delta = (azimuth - view.azimuth_min + 360) % 360;
  if (span < 360 && delta > span) return null;
  return x0 + (delta / span) * width;
}

function plotCell(plot, grid, px, py) {
  if (!plot) return null;
  if (
    px < plot.x ||
    py < plot.y ||
    px >= plot.x + plot.w ||
    py >= plot.y + plot.h
  ) {
    return null;
  }
  const col = Math.min(
    plot.window.columns - 1,
    Math.floor((px - plot.x) / plot.cell),
  );
  const displayRow = Math.min(
    plot.window.rows - 1,
    Math.floor((py - plot.y) / plot.cell),
  );
  const storageRow = plot.window.row0 + (plot.window.rows - 1 - displayRow);
  const index = storageRow * grid.columns + plot.window.column0 + col;
  const offset = (grid.cell_size - 1) / 2;
  const azimuth =
    (grid.azimuth_min +
      (plot.window.column0 + col) * grid.cell_size +
      offset) %
    360;
  const elevation = grid.elevation_min + storageRow * grid.cell_size + offset;
  return {
    col,
    storageRow,
    index,
    azimuth: ((roundDegrees(azimuth) % 360) + 360) % 360,
    elevation: roundDegrees(elevation),
  };
}

function singleTooltipText(reading, cell, formatter, s) {
  if (reading === null) return s.noMeasurement;
  return `${formatter.format(reading.watt)} W · ` +
    `${s.samples(formatter.format(reading.count))} · ` +
    `${cell.azimuth}° / ${cell.elevation}°`;
}

function channelTooltipText(readings, labels, cell, formatter, s) {
  const lines = readings.map((reading, index) =>
    reading === null
      ? `${labels[index]}: ${s.noMeasurement}`
      : `${labels[index]}: ${formatter.format(reading.watt)} W · ` +
        s.samples(formatter.format(reading.count))
  );
  lines.push(`${cell.azimuth}° / ${cell.elevation}°`);
  return lines.join("\n");
}

function paletteStops(name) {
  return PALETTES[name] || PALETTES.solar;
}

function paletteGradient(stops, brightnessMode, steps = 12) {
  // the bar has to show the same mapping the cells use: a value at x of the
  // curve is painted at x (linear, the default) or sqrt(x)
  const parts = [];
  for (let step = 0; step <= steps; step += 1) {
    const share = step / steps;
    const scaled = brightnessOf(share, brightnessMode) * (stops.length - 1);
    const index = Math.min(stops.length - 2, Math.floor(scaled));
    const fraction = scaled - index;
    const rgb = [0, 1, 2].map((channel) =>
      Math.round(
        stops[index][channel] * (1 - fraction) +
          stops[index + 1][channel] * fraction,
      )
    );
    parts.push(`rgb(${rgb.join(",")}) ${Math.round(share * 100)}%`);
  }
  return `linear-gradient(to right, ${parts.join(",")})`;
}

function buildLut(stops) {
  const lut = new Uint8ClampedArray(256 * 3);
  for (let value = 0; value < 256; value += 1) {
    const t = value / 255;
    const scaled = t * (stops.length - 1);
    const index = Math.min(stops.length - 2, Math.floor(scaled));
    const fraction = scaled - index;
    for (let channel = 0; channel < 3; channel += 1) {
      lut[value * 3 + channel] = Math.round(
        stops[index][channel] * (1 - fraction) +
          stops[index + 1][channel] * fraction,
      );
    }
  }
  return lut;
}

function cellRgb(lut, values, index, reference, brightnessMode) {
  const maximum = values.maxima[index];
  const count = values.counts[index];
  if (maximum === values.sentinel || count === 0) return null;
  // A measured 0 W cell is a real value: it gets the palette's lowest
  // shade, opaque, while "never measured" stays transparent.
  const share = reference > 0 ? Math.min(1, maximum / reference) : 0;
  const t = brightnessOf(share, brightnessMode);
  const slot = Math.min(255, Math.round(t * 255));
  return [lut[slot * 3], lut[slot * 3 + 1], lut[slot * 3 + 2]];
}

function duoCellRgb(colors, first, second, references, index, brightnessMode) {
  const contribution = (values, reference) => {
    const maximum = values.maxima[index];
    const count = values.counts[index];
    if (
      maximum === values.sentinel ||
      !count ||
      maximum <= 0 ||
      reference <= 0
    ) {
      return 0;
    }
    return brightnessOf(Math.min(1, maximum / reference), brightnessMode);
  };
  const firstShare = contribution(first, references[0]);
  const secondShare = contribution(second, references[1]);
  if (firstShare === 0 && secondShare === 0) return null;
  return [0, 1, 2].map((channel) =>
    Math.min(
      255,
      Math.round(
        colors[0][channel] * firstShare +
          colors[1][channel] * secondShare,
      ),
    )
  );
}

function trioCellRgb(
  channels,
  references,
  index,
  brightnessMode,
  colors = TRIO_COLORS,
) {
  const shareOf = (values, reference) => {
    const maximum = values.maxima[index];
    const count = values.counts[index];
    if (
      maximum === values.sentinel ||
      !count ||
      maximum <= 0 ||
      reference <= 0
    ) {
      return 0;
    }
    return Math.min(1, maximum / reference);
  };
  const shares = channels.map((values, channel) =>
    shareOf(values, references[channel])
  );
  if (!(shares[0] > 0 || shares[1] > 0 || shares[2] > 0)) return null;
  return trioColor(shares, brightnessMode, colors);
}

const HELPERS = `
  :host { display: block; }
  .card { display: flex; flex-direction: column; gap: 6px; }
  .head { display: flex; align-items: baseline; justify-content: space-between; gap: 12px; }
  .title { font-size: 1.05rem; font-weight: 600; }
  .stats { color: var(--secondary-text-color, #888); font-size: 0.78rem; text-align: right; }
  .drawing { position: relative; }
  canvas { display: block; width: 100%; height: auto; touch-action: manipulation; }
  .tip {
    position: absolute; pointer-events: none; z-index: 2;
    background: var(--card-background-color, #fff); color: var(--primary-text-color, #111);
    border: 1px solid var(--divider-color, #ccc); border-radius: 6px;
    padding: 4px 7px; font-size: 0.78rem; white-space: nowrap;
    box-shadow: 0 2px 8px rgba(0,0,0,.18); transform: translate(-50%, -120%);
  }
  .legend-block { position: relative; display: flex; flex-direction: column; gap: 2px; }
  .legend-block[hidden] { display: none; }
  .legend { display: flex; align-items: center; gap: 8px; font-size: 0.72rem;
            color: var(--secondary-text-color, #888); }
  .legend.has-max { padding-top: 9px; }
  .legend.has-latest { padding-bottom: 10px; }
  .legend[hidden] { display: none; }
  .bar { position: relative; flex: 1; height: 8px; border-radius: 4px; }
  .mk { position: absolute; width: 10px; height: 8px; display: none;
        transform: translateX(-50%); cursor: help; }
  .mk polygon { pointer-events: all; }
  .mk.max { top: -8px; }
  .mk.max polygon { fill: none; stroke: var(--secondary-text-color, #888);
                    stroke-width: 1.4; }
  .mk.now { bottom: -8px; }
  .mk.now polygon { fill: #ffd35a; }
  .mk.now.over polygon { fill: none; stroke: #ffd35a; stroke-width: 1.4; }
  .cap { font-size: 0.72rem; color: var(--secondary-text-color, #888); }
  .cap[hidden] { display: none; }
  .mtip {
    position: absolute; z-index: 3; pointer-events: none;
    background: var(--card-background-color, #fff); color: var(--primary-text-color, #111);
    border: 1px solid var(--divider-color, #ccc); border-radius: 6px;
    padding: 4px 7px; font-size: 0.78rem; white-space: nowrap;
    box-shadow: 0 2px 8px rgba(0,0,0,.18); transform: translate(-50%, -120%);
  }
  .mtip[hidden] { display: none; }
  .duo-legend, .trio-legend { display: flex; flex-direction: column; gap: 6px; font-size: 0.72rem;
                 color: var(--secondary-text-color, #888); }
  .duo-legend[hidden], .trio-legend[hidden] { display: none; }
  .duo-cap, .trio-cap { font-size: 0.72rem; color: var(--secondary-text-color, #888);
             line-height: 1.45; margin-bottom: 4px; white-space: pre-line; }
  .duo-cap[hidden], .trio-cap[hidden] { display: none; }
  .duo-scale, .trio-scale { display: flex; flex-direction: column; gap: 2px; }
  .duo-scale.has-max, .trio-scale.has-max { padding-top: 9px; }
  .duo-scale.has-latest, .trio-scale.has-latest { padding-bottom: 10px; }
  .duo-head, .trio-head { display: flex; justify-content: space-between; gap: 8px; line-height: 1.3; }
  .duo-name, .trio-name { color: var(--primary-text-color, #111); }
  .duo-value, .trio-value { font-variant-numeric: tabular-nums; }
  .duo-bar, .trio-bar { position: relative; height: 10px; border-radius: 3px; background: transparent; }
  .msg { color: var(--secondary-text-color, #888); font-size: 0.85rem; padding: 10px 0; }
  .msg.error { color: var(--error-color, #c62828); }
`;

/* ------------------------------------------------------------------ card -- */

const HTMLElementBase = globalThis.HTMLElement ?? class {};

class SpotOfShadeCard extends HTMLElementBase {
  static getConfigElement() {
    return document.createElement("spot-of-shade-card-editor");
  }

  static getStubConfig(hass) {
    const entity = statusEntities(hass)[0];
    return entity ? { entity } : { entity: "" };
  }

  constructor() {
    super();
    this._hass = null;
    this._config = null;
    this._entryId = null;
    this._data = null;
    this._values = null;
    this._sun = null;
    this._sourceReported = null;
    this._error = null;
    this._imageEntity = null;
    this._lastToken = null;
    this._fetchSeq = 0;
    this._debounce = null;
    this._sunTimer = null;
    this._refreshTimer = null;
    this._pinned = false;
    this._plot = null;
    this._luts = {};
    this._generation = 0;
    this._loading = false;
    this._retryTimer = null;
    this._retryAttempt = 0;
    this._retryPending = false;
    this._tipPoint = null;
    this._mtipPinned = false;
    this._mtipFor = null;
    this._formatter = null;
    this._formatterLang = null;
    this._relative = null;
    this._relativeLang = null;

    this.attachShadow({ mode: "open" }).innerHTML = `
      <style>${HELPERS}</style>
      <div class="card">
        <div class="head"><div class="title"></div><div class="stats"></div></div>
        <div class="drawing">
          <canvas role="img"></canvas>
          <div class="tip" hidden></div>
        </div>
        <div class="legend-block" hidden>
          <div class="cap" hidden></div>
          <div class="legend" hidden><span class="lo">0</span><div class="bar"><svg class="mk max" viewBox="0 0 10 8" aria-hidden="true"><title></title><polygon points="0,0 10,0 5,8"/></svg><svg class="mk now" viewBox="0 0 10 8" aria-hidden="true"><title></title><polygon points="5,0 10,8 0,8"/></svg></div><span class="hi"></span></div>
          <div class="mtip" hidden></div>
        </div>
        <div class="msg" hidden></div>
      </div>`;
    this._title = this.shadowRoot.querySelector(".title");
    this._stats = this.shadowRoot.querySelector(".stats");
    this._baseStats = "";
    this._sunOutside = false;
    this._drawing = this.shadowRoot.querySelector(".drawing");
    this._canvas = this.shadowRoot.querySelector("canvas");
    this._tip = this.shadowRoot.querySelector(".tip");
    this._legend = this.shadowRoot.querySelector(".legend");
    this._bar = this.shadowRoot.querySelector(".bar");
    this._hi = this.shadowRoot.querySelector(".hi");
    this._mkMax = this.shadowRoot.querySelector(".mk.max");
    this._mkNow = this.shadowRoot.querySelector(".mk.now");
    this._mkMaxTitle = this._mkMax.querySelector("title");
    this._mkNowTitle = this._mkNow.querySelector("title");
    this._cap = this.shadowRoot.querySelector(".cap");
    this._legendBlock = this.shadowRoot.querySelector(".legend-block");
    this._mtip = this.shadowRoot.querySelector(".mtip");
    this._msg = this.shadowRoot.querySelector(".msg");

    for (const [marker, title] of [
      [this._mkMax, this._mkMaxTitle],
      [this._mkNow, this._mkNowTitle],
    ]) {
      marker.addEventListener("pointerenter", (event) => {
        if (event.pointerType !== "touch" && !this._mtipPinned) {
          this._showMarkerTip(marker, title);
        }
      });
      marker.addEventListener("pointerleave", () => {
        if (this._mtipPinned) return;
        this._mtip.hidden = true;
        this._mtipFor = null;
      });
      marker.addEventListener("pointerdown", () => {
        this._mtipPinned = !this._mtipPinned;
        if (!this._mtipPinned) {
          this._mtip.hidden = true;
          this._mtipFor = null;
          return;
        }
        this._showMarkerTip(marker, title);
      });
      marker.addEventListener("pointercancel", () => {
        this._mtipPinned = false;
        this._mtip.hidden = true;
        this._mtipFor = null;
      });
    }

    this._canvas.addEventListener("pointermove", (event) => {
      if (event.pointerType !== "touch" && !this._pinned) this._showTip(event);
    });
    this._canvas.addEventListener("pointerleave", () => {
      if (!this._pinned) this._tip.hidden = true;
    });
    this._canvas.addEventListener("pointerdown", (event) => {
      this._pinned = !this._pinned;
      if (this._pinned) this._showTip(event);
      else this._tip.hidden = true;
    });
    this._resize = null;
    this._onDocPointer = (event) => {
      const path = event.composedPath();
      if (this._pinned && !path.includes(this._canvas)) {
        this._pinned = false;
        this._tip.hidden = true;
      }
      if (this._mtipPinned && !this._isMarkerPath(path)) {
        this._mtipPinned = false;
        this._mtip.hidden = true;
        this._mtipFor = null;
      }
    };
    this._onKey = (event) => {
      if (event.key !== "Escape") return;
      if (this._pinned) {
        this._pinned = false;
        this._tip.hidden = true;
      }
      if (this._mtipPinned) {
        this._mtipPinned = false;
        this._mtip.hidden = true;
        this._mtipFor = null;
      }
    };
    this._onVisibility = () => {
      if (document.visibilityState !== "visible") return;
      if (this._data) this._load(true);
      this._sunTick();
    };
    this._onColorScheme = () => {
      this._markerTone = null;
      if (this._data) this._draw();
    };
    this._background = null;
    this._markerTone = null;
    this._themeObserver = null;
  }

  connectedCallback() {
    if (!this._resize) {
      this._resize = new ResizeObserver(() => this._draw());
      this._resize.observe(this._drawing);
    }
    document.addEventListener("pointerdown", this._onDocPointer, true);
    document.addEventListener("keydown", this._onKey);
    document.addEventListener("visibilitychange", this._onVisibility);
    globalThis
      .matchMedia?.("(prefers-color-scheme: dark)")
      ?.addEventListener("change", this._onColorScheme);
    if (typeof MutationObserver !== "undefined") {
      this._themeObserver = new MutationObserver(() => this._syncTheme());
      for (const target of [document.documentElement, document.body]) {
        if (target) {
          this._themeObserver.observe(target, {
            attributes: true,
            attributeFilter: ["style", "class", "data-theme"],
          });
        }
      }
    }
    if (this._config && this._hass) {
      if (this._data) {
        this._updateChrome();
        this._draw();
        this._startTimers();
        this._sunTick();
        if (!this._loading) this._load(true);
      } else if (!this._entryId) {
        this._start();
      } else if (!this._loading) {
        this._load(true);
      }
    }
  }

  disconnectedCallback() {
    this._generation += 1;
    this._stopTimers();
    this._clearRetryTimer();
    this._retryPending = false;
    if (this._resize) {
      this._resize.disconnect();
      this._resize = null;
    }
    document.removeEventListener("pointerdown", this._onDocPointer, true);
    document.removeEventListener("keydown", this._onKey);
    document.removeEventListener("visibilitychange", this._onVisibility);
    globalThis
      .matchMedia?.("(prefers-color-scheme: dark)")
      ?.removeEventListener("change", this._onColorScheme);
    if (this._themeObserver) {
      this._themeObserver.disconnect();
      this._themeObserver = null;
    }
    this._pinned = false;
    this._tip.hidden = true;
    this._mtipPinned = false;
    this._mtip.hidden = true;
    this._mtipFor = null;
  }

  setConfig(config) {
    this._config = cardConfig(config, "single");
    this._start();
  }

  set hass(hass) {
    const first = this._hass === null;
    this._hass = hass;
    if (first) this._start();
    else this._onHass();
  }

  get hass() {
    return this._hass;
  }

  getCardSize() {
    return 6;
  }

  getGridOptions() {
    return { columns: "full", rows: "auto" };
  }

  _start() {
    if (!this._hass || !this._config) return;
    const entryId = this._resolveEntry();
    if (!entryId) {
      this._resetForEntry(null);
      this._showMessage(
        strings(this._hass).noMarker(this._config.entity),
        true
      );
      return;
    }
    if (entryId !== this._entryId) {
      this._resetForEntry(entryId);
    } else if (this._data) {
      this._updateChrome();
      this._draw();
      return;
    }
    if (!this._loading) this._load();
  }

  _resetForEntry(entryId) {
    this._generation += 1;
    this._fetchSeq += 1;
    this._stopTimers();
    this._clearRetryTimer();
    this._retryAttempt = 0;
    this._retryPending = false;
    this._loading = false;
    this._entryId = entryId;
    this._data = null;
    this._values = null;
    this._sun = null;
    this._markerTone = null;
    this._sourceReported = null;
    this._error = null;
    this._imageEntity = null;
    this._lastToken = null;
    this._pinned = false;
    this._tipPoint = null;
    this._tip.hidden = true;
    this._stats.textContent = "";
    this._title.textContent = this._config?.title || "";
    this._legend.hidden = true;
    this._legend.classList.remove("has-max", "has-latest");
    this._hi.textContent = "";
    this._bar.style.background = "";
    this._cap.hidden = true;
    this._cap.textContent = "";
    this._mkMax.style.display = "none";
    this._mkNow.style.display = "none";
    this._mtip.hidden = true;
    this._mtipPinned = false;
    this._mtipFor = null;
    this._syncLegendBlock();
    const context = this._canvas.getContext("2d");
    if (context) {
      context.clearRect(0, 0, this._canvas.width, this._canvas.height);
    }
  }

  _resolveEntry() {
    const state = this._hass?.states?.[this._config.entity];
    return state?.attributes?.entry_id || this._config.entry || null;
  }

  async _load(quiet = false) {
    if (!this._entryId || !this._hass || this._loading || !this.isConnected) {
      return;
    }
    const generation = this._generation;
    const entryId = this._entryId;
    const seq = ++this._fetchSeq;
    this._loading = true;
    if (!quiet) this._showMessage(strings(this._hass).loading);
    try {
      const data = await this._hass.callWS({
        type: "spot_of_shade/heatmap",
        entry_id: entryId,
      });
      if (generation !== this._generation || seq !== this._fetchSeq) return;
      if (!this.isConnected) return;
      const apiState = apiVersionState(data?.api_version);
      if (apiState === "old") {
        this._showMessage(strings(this._hass).apiTooOld, true);
        return;
      }
      if (apiState === "new") {
        this._showMessage(strings(this._hass).apiTooNew, true);
        return;
      }
      const values = await this._decode(data);
      if (generation !== this._generation || seq !== this._fetchSeq) return;
      if (!this.isConnected) return;
      // swap data and pixels together: a decode error must not pair a new
      // grid/window with old arrays or suppress its own error message
      this._data = data;
      this._imageEntity = data.image_entity;
      this._lastToken = this._imageEntity
        ? this._hass.states[this._imageEntity]?.state
        : null;
      this._values = values;
      this._error = null;
      this._clearRetryTimer();
      this._retryPending = false;
      this._retryAttempt = 0;
      this._hideMessage();
      this._updateChrome();
      this._draw();
      this._startTimers();
      this._sunTick();
    } catch (err) {
      if (generation !== this._generation || seq !== this._fetchSeq) return;
      const code = this._errorCode(err);
      if (code === "not_found" || code === "unauthorized") {
        this._resetForEntry(entryId);
        this._showMessage(this._errorText(err), true);
        this._scheduleRetry();
        return;
      }
      if (!this._data) this._showMessage(this._errorText(err), true);
      else this._hideMessage();
      this._scheduleRetry();
    } finally {
      this._loading = false;
      if (this._retryPending && this.isConnected && !this._retryTimer) {
        this._retryPending = false;
        this._load(true);
      }
    }
  }

  _decode(data) {
    return decodeValues(data.grid, data.values, strings(this._hass));
  }

  _errorCode(error) {
    return error?.code || error?.message || String(error);
  }

  _clearRetryTimer() {
    if (this._retryTimer) clearTimeout(this._retryTimer);
    this._retryTimer = null;
  }

  _scheduleRetry() {
    if (!this.isConnected || this._retryTimer) return;
    this._retryPending = false;
    this._retryAttempt += 1;
    const delay = retryDelay(this._retryAttempt);
    this._retryTimer = setTimeout(() => {
      this._retryTimer = null;
      if (!this.isConnected) return;
      if (this._loading) {
        this._retryPending = true;
        return;
      }
      this._load(true);
    }, delay);
  }

  _startTimers() {
    if (!this.isConnected) return;
    this._stopTimers();
    this._sunActive = true;
    this._scheduleSunTick();
    this._refreshTimer = setInterval(() => {
      if (document.visibilityState === "visible") this._load(true);
    }, 300_000);
  }

  _stopTimers() {
    this._sunActive = false;
    if (this._sunTimer) clearTimeout(this._sunTimer);
    if (this._refreshTimer) clearInterval(this._refreshTimer);
    if (this._debounce) clearTimeout(this._debounce);
    this._sunTimer = null;
    this._refreshTimer = null;
    this._debounce = null;
  }

  _sunDelayMs() {
    const grid = this._data?.grid;
    const plot = this._plot;
    if (!grid || !plot || !(grid.cell_size > 0) || !(plot.cell > 0)) {
      return 60_000;
    }
    return sunTickSeconds(plot.cell / grid.cell_size) * 1000;
  }

  _scheduleSunTick() {
    if (!this.isConnected || !this._sunActive) return;
    this._sunTimer = setTimeout(() => {
      this._sunTimer = null;
      Promise.resolve(this._sunTick()).finally(() => {
        if (this.isConnected && this._sunActive) this._scheduleSunTick();
      });
    }, this._sunDelayMs());
  }

  _onHass() {
    if (!this._data) {
      const entryId = this._resolveEntry();
      if (entryId && entryId !== this._entryId) this._start();
      return;
    }
    this._syncTheme();
    this._updateReadings();
    if (!this._imageEntity) return;
    const token = this._hass.states[this._imageEntity]?.state;
    if (imageTokenChanged(token, this._lastToken)) {
      this._lastToken = token;
      if (document.visibilityState !== "visible") return;
      if (this._debounce) clearTimeout(this._debounce);
      this._debounce = setTimeout(() => this._load(true), 2000);
    }
  }

  async _sunTick() {
    if (!this._entryId || !this._hass) return;
    if (document.visibilityState !== "visible") return;
    const generation = this._generation;
    const entryId = this._entryId;
    try {
      const sun = await this._hass.callWS({
        type: "spot_of_shade/sun",
        entry_id: entryId,
      });
      if (generation !== this._generation || entryId !== this._entryId) return;
      if (!this.isConnected) return;
      this._sun = sun;
      this._sourceReported = sun.source_reported ?? null;
      this._draw();
      this._updateReadings();
    } catch {
      /* the path and the stored data remain usable without the marker */
    }
  }

  _sunBatchOrFallback(entryIds) {
    return sunBatchOrFallback(
      (message) => this._hass.callWS(message),
      entryIds,
    );
  }

  async _sunTickMany(entryIds) {
    if (!this._entryId || !this._hass || !entryIds.length) return;
    if (document.visibilityState !== "visible") return;
    const generation = this._generation;
    const result = await this._sunBatchOrFallback(entryIds);
    if (generation !== this._generation || !this.isConnected || !result) {
      return;
    }
    this._sun = result.sun;
    this._sourceReported = result.reported;
    this._draw();
    this._updateReadings();
  }

  _updateChrome() {
    const data = this._data;
    if (!data) return;
    const s = strings(this._hass);
    this._title.textContent = this._config.title || data.title;
    if (!this._config.show_stats) {
      this._stats.textContent = "";
    } else {
      const samples = new Intl.NumberFormat(this._hass?.locale?.language).format(
        data.stats.samples
      );
      const cells = new Intl.NumberFormat(this._hass?.locale?.language).format(
        data.stats.filled_cells
      );
      this._baseStats = s.stats(cells, samples);
      this._stats.textContent = this._baseStats;
    }
    const reference = this._scaleReference();
    if (!this._config.show_legend || reference < 0) {
      this._legend.hidden = true;
    } else {
      this._legend.hidden = false;
      this._hi.textContent = `${new Intl.NumberFormat(
        this._hass?.locale?.language
      ).format(reference)} W`;
      this._bar.style.background = this._gradient(this._config.palette);
    }
    this._canvas.setAttribute(
      "aria-label",
      s.aria(data.title, data.stats.filled_cells, data.stats.samples)
    );
    this._updateReadings();
  }

  _scaleReference() {
    return scaleReference(this._config, this._data);
  }

  _labelsMode() {
    return labelsMode(this._config, this._data);
  }

  _readingsMode() {
    return READING_MODES.includes(this._config?.readings)
      ? this._config.readings
      : "both";
  }

  _updateReadings() {
    const data = this._data;
    const values = this._values;
    const mode = this._readingsMode();
    if (!data || !values || mode === "none") {
      this._legend.classList.remove("has-max", "has-latest");
      this._cap.hidden = true;
      this._cap.textContent = "";
      this._mkMax.style.display = "none";
      this._mkNow.style.display = "none";
      this._mtip.hidden = true;
      this._mtipPinned = false;
      this._mtipFor = null;
      this._syncLegendBlock();
      return;
    }
    this._legend.classList.toggle("has-max", mode === "max" || mode === "both");
    this._legend.classList.toggle("has-latest", mode === "latest" || mode === "both");
    const s = strings(this._hass);
    const formatter = this._numberFormatter();
    const reference = this._scaleReference();
    const scalable = reference > 0;
    const limit = this._maxPower();
    const parts = [];

    if (mode === "latest" || mode === "both") {
      const reading = this._latestReading();
      const latest = latestReadingText(
        reading,
        limit,
        formatter,
        s,
        (age) => this._ago(age),
      );
      parts.push(latest.text);
      if (latest.value !== null && scalable) {
        this._place(this._mkNow, reading.watt / reference);
        this._mkNow.classList.toggle("over", latest.over);
        this._mkNow.style.display = "block";
        const ago = reading.age === null ? null : this._ago(reading.age);
        this._mkNowTitle.textContent = latestMarkerTitle(latest.value, ago, s);
      } else {
        this._mkNow.style.display = "none";
      }
    } else {
      this._mkNow.style.display = "none";
    }

    if (mode === "max" || mode === "both") {
      const cell = this._maxReading();
      const max = maxReadingText(cell, formatter, s);
      parts.push(max.text);
      if (cell !== null && scalable) {
        this._place(this._mkMax, cell.watt / reference);
        this._mkMax.style.display = "block";
        this._mkMaxTitle.textContent = max.title;
      } else {
        this._mkMax.style.display = "none";
      }
    } else {
      this._mkMax.style.display = "none";
    }

    const caption = parts.join(" · ");
    const text = caption.charAt(0).toUpperCase() + caption.slice(1);
    if (this._cap.textContent !== text) this._cap.textContent = text;
    this._cap.hidden = false;
    this._syncLegendBlock();
    if (this._mtipFor) {
      const { marker, title } = this._mtipFor;
      const visible =
        marker.style.display !== "none" &&
        title.textContent &&
        !this._legend.hidden;
      if (visible) {
        this._showMarkerTip(marker, title);
      } else {
        this._mtipPinned = false;
        this._mtip.hidden = true;
        this._mtipFor = null;
      }
    }
  }

  _latestReading() {
    const status = this._hass?.states?.[this._config.entity];
    const source = status?.attributes?.power_sensor;
    if (!source) return { watt: null, age: null, stale: false };
    const state = this._hass?.states?.[source];
    if (!state) return { watt: null, age: null, stale: false };
    return readingFromState(state, this._sourceAge());
  }

  _sourceAge() {
    // the frontend state has no `last_reported`; the sun call carries it from
    // the backend (see ws_sun), so this is the report age at the last tick
    return sourceAge(this._sourceReported);
  }

  _maxReading() {
    if (!this._sun) return null;
    const index = this._cellAt(this._sun.azimuth, this._sun.elevation);
    if (index === null) return null;
    return cellReading(this._values, index);
  }

  _cellAt(azimuth, elevation) {
    return cellAt(this._data.grid, azimuth, elevation);
  }

  _maxPower() {
    const status = this._hass?.states?.[this._config.entity];
    const limit = Number(status?.attributes?.max_power);
    return Number.isFinite(limit) && limit > 0 ? limit : 0;
  }

  _ago(seconds) {
    const [value, unit] = agoParts(seconds);
    return this._relativeFormatter().format(value, unit);
  }

  _numberFormatter() {
    const locale = this._hass?.locale?.language;
    if (this._formatterLang !== locale) {
      this._formatter = new Intl.NumberFormat(locale);
      this._formatterLang = locale;
    }
    return this._formatter;
  }

  _relativeFormatter() {
    const locale = this._hass?.locale?.language;
    if (this._relativeLang !== locale) {
      this._relative = new Intl.RelativeTimeFormat(locale, { numeric: "auto" });
      this._relativeLang = locale;
    }
    return this._relative;
  }

  _place(element, share) {
    const clamped = Math.max(0, Math.min(1, share));
    const left = `${(clamped * 100).toFixed(2)}%`;
    if (element.style.left !== left) element.style.left = left;
  }

  _syncLegendBlock() {
    this._legendBlock.hidden = this._cap.hidden && this._legend.hidden;
  }

  _isMarkerPath(path) {
    return (
      path.includes(this._mkMax) ||
      path.includes(this._mkNow) ||
      (this._duoMarkers || []).some((marker) => path.includes(marker))
    );
  }

  _markersHidden() {
    return this._legend.hidden;
  }

  _showMarkerTip(marker, title) {
    const text = title.textContent;
    if (!text || marker.style.display === "none" || this._markersHidden()) {
      this._mtip.hidden = true;
      return;
    }
    this._mtip.textContent = text;
    this._mtip.hidden = false;
    this._mtipFor = { marker, title };
    const block = this._legendBlock.getBoundingClientRect();
    const rect = marker.getBoundingClientRect();
    const width = this._mtip.offsetWidth;
    const half = width / 2;
    const raw = rect.left + rect.width / 2 - block.left;
    const x =
      width >= block.width - 4
        ? block.width / 2
        : Math.min(block.width - half - 2, Math.max(half + 2, raw));
    this._mtip.style.left = `${Math.round(x)}px`;
    this._mtip.style.top = `${Math.round(rect.top - block.top)}px`;
  }

  _gradient(name) {
    return paletteGradient(paletteStops(name), this._config.brightness);
  }

  _lut(name) {
    if (this._luts[name]) return this._luts[name];
    const lut = buildLut(paletteStops(name));
    this._luts[name] = lut;
    return lut;
  }

  _window() {
    return windowFor(this._config, this._data);
  }

  _span(view) {
    return viewSpan(view);
  }

  _themeBackground() {
    const style = getComputedStyle(this);
    return (
      style.getPropertyValue("--primary-background-color").trim() ||
      style.getPropertyValue("--card-background-color").trim() ||
      "#ffffff"
    );
  }

  _syncTheme() {
    if (this._data && this._themeBackground() !== this._background) {
      this._markerTone = null;
      this._draw();
    }
  }

  _draw() {
    const data = this._data;
    const values = this._values;
    if (!data || !values) return;
    const view = this._window();
    if (!view) return;

    const containerWidth =
      this._drawing.clientWidth ||
      this.getBoundingClientRect().width ||
      300;
    const cssWidth = Math.max(1, Math.floor(containerWidth));
    const aspect = view.rows / view.columns;
    const top = 8;
    const bottom = this._labelsMode() === "none" ? 6 : 24;
    const cssHeight = Math.round(
      Math.min(620, Math.max(170, cssWidth * aspect + top + bottom + 8))
    );
    const dpr = globalThis.devicePixelRatio || 1;
    this._canvas.width = Math.round(cssWidth * dpr);
    this._canvas.height = Math.round(cssHeight * dpr);
    this._canvas.style.height = `${cssHeight}px`;

    const ctx = this._canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, cssWidth, cssHeight);

    const style = getComputedStyle(this);
    const background = this._themeBackground();
    this._background = background;
    ctx.fillStyle = background;
    ctx.fillRect(0, 0, cssWidth, cssHeight);
    const muted = style.getPropertyValue("--secondary-text-color").trim() || "#888";
    const divider = style.getPropertyValue("--divider-color").trim() || "#ccc";

    const left = 38;
    const right = 10;
    const availableW = cssWidth - left - right;
    const availableH = cssHeight - top - bottom;
    const cell = Math.min(
      availableW / view.columns,
      availableH / view.rows
    );
    const plotW = cell * view.columns;
    const plotH = cell * view.rows;
    const x0 = left + (availableW - plotW) / 2;
    const y0 = top + (availableH - plotH) / 2;
    this._plot = {
      x: x0,
      y: y0,
      w: plotW,
      h: plotH,
      cell,
      window: view,
      data,
    };

    this._paintCells(ctx, x0, y0, cell, view, values);
    this._paintHorizon(ctx, x0, y0, cell, view, values, muted);
    if (cell >= 6) this._paintGrid(ctx, x0, y0, cell, view, divider);
    this._paintEnvelope(ctx, x0, y0, plotW, plotH, view);
    this._paintToday(ctx, x0, y0, plotW, plotH, view);
    this._paintAxes(ctx, x0, y0, plotW, plotH, view, muted);
    this._paintNow(ctx, x0, y0, plotW, plotH, view);
    if (this._pinned && this._tipPoint) {
      this._showTipAt(this._tipPoint.x, this._tipPoint.y);
    } else {
      this._tip.hidden = true;
    }
  }

  _paintCells(ctx, x0, y0, cell, view, values) {
    const data = this._data;
    const grid = data.grid;
    const lut = this._lut(this._config.palette);
    const reference = this._scaleReference();
    const offscreen = document.createElement("canvas");
    offscreen.width = view.columns;
    offscreen.height = view.rows;
    const offCtx = offscreen.getContext("2d");
    const image = offCtx.createImageData(view.columns, view.rows);
    const pixels = image.data;

    for (let row = 0; row < view.rows; row += 1) {
      const storageRow = view.row0 + (view.rows - 1 - row);
      for (let col = 0; col < view.columns; col += 1) {
        const storageCol = view.column0 + col;
        const index = storageRow * grid.columns + storageCol;
        const rgb = cellRgb(
          lut,
          values,
          index,
          reference,
          this._config.brightness,
        );
        if (rgb === null) continue;
        const at = (row * view.columns + col) * 4;
        pixels[at] = rgb[0];
        pixels[at + 1] = rgb[1];
        pixels[at + 2] = rgb[2];
        pixels[at + 3] = 255;
      }
    }
    offCtx.putImageData(image, 0, 0);
    const previous = ctx.imageSmoothingEnabled;
    ctx.imageSmoothingEnabled = false;
    ctx.drawImage(offscreen, x0, y0, cell * view.columns, cell * view.rows);
    ctx.imageSmoothingEnabled = previous;
  }

  _paintGrid(ctx, x0, y0, cell, view, divider) {
    ctx.save();
    ctx.strokeStyle = divider;
    ctx.globalAlpha = 0.22;
    ctx.lineWidth = 0.5;
    for (let col = 1; col < view.columns; col += 1) {
      const x = x0 + col * cell;
      ctx.beginPath();
      ctx.moveTo(x, y0);
      ctx.lineTo(x, y0 + view.rows * cell);
      ctx.stroke();
    }
    for (let row = 1; row < view.rows; row += 1) {
      const y = y0 + row * cell;
      ctx.beginPath();
      ctx.moveTo(x0, y);
      ctx.lineTo(x0 + view.columns * cell, y);
      ctx.stroke();
    }
    ctx.restore();
  }

  _elevationY(elevation, y0, height, view) {
    return elevationY(elevation, y0, height, view);
  }

  _azimuthX(azimuth, x0, width, view) {
    return azimuthX(azimuth, x0, width, view);
  }

  _paintHorizon(ctx, x0, y0, cell, view, values, muted) {
    const grid = this._data.grid;
    if (view.elevation_min > 0 || view.elevation_max < 0) return;
    // The line sits in the middle of the row that holds 0°, like the image: on
    // a bin edge it would vanish between the two neighbouring rows.
    const row = Math.floor((0 - view.elevation_min) / grid.cell_size);
    if (row < 0 || row >= view.rows) return;
    const y = Math.round(y0 + (view.rows - 1 - row + 0.5) * cell) + 0.5;
    const plotW = cell * view.columns;
    const period = 9;
    const dash = 4;
    ctx.save();
    ctx.strokeStyle = muted;
    ctx.globalAlpha = 0.5;
    ctx.lineWidth = 1;
    ctx.beginPath();
    let start = -1;
    for (let px = 0; px <= plotW; px += 1) {
      const column =
        px < plotW ? Math.min(view.columns - 1, Math.floor(px / cell)) : -1;
      let free = false;
      if (column >= 0) {
        const index =
          (view.row0 + row) * grid.columns + view.column0 + column;
        const maximum = values.maxima[index];
        free = maximum === values.sentinel || values.counts[index] === 0;
      }
      const on = free && px % period < dash;
      if (on && start < 0) start = px;
      if (!on && start >= 0) {
        ctx.moveTo(x0 + start, y);
        ctx.lineTo(x0 + px - 1, y);
        start = -1;
      }
    }
    ctx.stroke();
    ctx.restore();
  }

  _paintEnvelope(ctx, x0, y0, plotW, plotH, view) {
    if (!this._config.show_solstice) return;
    const paths = this._data.sun_paths;
    if (!paths) return;
    const grid = this._data.grid;
    ctx.save();
    ctx.beginPath();
    ctx.rect(x0, y0, plotW, plotH);
    ctx.clip();
    // difference keeps the curves readable over the background and coloured
    // cells alike; slightly thinner and fainter than the day's path
    ctx.globalCompositeOperation = "difference";
    ctx.strokeStyle = "#ffffff";
    ctx.globalAlpha = 0.42;
    ctx.lineWidth = 0.9;
    // Two curves, not a filled band: the December profile only exists between
    // its sunrise and sunset azimuths, so a filled polygon would close with a
    // vertical edge there and wash out the cells in between.
    for (const profile of [paths.june, paths.december]) {
      if (!profile) continue;
      ctx.beginPath();
      let open = false;
      for (let col = 0; col < view.columns; col += 1) {
        const storageCol = view.column0 + col;
        const azimuth =
          (grid.azimuth_min +
            storageCol * grid.cell_size +
            (grid.cell_size - 1) / 2) %
          360;
        const elevation = profile[Math.round(azimuth) % 360];
        if (elevation === null || elevation === undefined) {
          open = false;
          continue;
        }
        const x = x0 + (col + 0.5) * (plotW / view.columns);
        const y = this._elevationY(elevation, y0, plotH, view);
        if (open) {
          ctx.lineTo(x, y);
        } else {
          ctx.moveTo(x, y);
          open = true;
        }
      }
      ctx.stroke();
    }
    ctx.restore();
  }

  _paintToday(ctx, x0, y0, plotW, plotH, view) {
    if (!this._config.show_sun) return;
    const today = this._data.sun_paths?.today;
    if (!today) return;
    ctx.save();
    ctx.beginPath();
    ctx.rect(x0, y0, plotW, plotH);
    ctx.clip();
    // the clip path stays active, but the rectangle must leave the current
    // path - otherwise the stroke below draws it as a frame around the plot
    ctx.beginPath();
    // difference keeps the thin line readable on dark and light cells alike
    ctx.globalCompositeOperation = "difference";
    ctx.strokeStyle = "#ffffff";
    ctx.globalAlpha = 0.55;
    ctx.lineWidth = 1;
    let previous = null;
    for (const [azimuth, elevation] of today) {
      const x = this._azimuthX(azimuth, x0, plotW, view);
      const y = this._elevationY(elevation, y0, plotH, view);
      if (x === null) {
        previous = null;
        continue;
      }
      if (previous === null || Math.abs(azimuth - previous) > 180) {
        ctx.moveTo(x, y);
      } else {
        ctx.lineTo(x, y);
      }
      previous = azimuth;
    }
    ctx.stroke();
    ctx.restore();
  }

  _cellHasData(index) {
    const maximum = this._values.maxima[index];
    return (
      this._values.counts[index] > 0 &&
      maximum !== this._values.sentinel
    );
  }

  _ringLuminances(ctx, x, y, ring) {
    const transform = ctx.getTransform?.();
    const scale =
      Math.abs(transform?.a) || globalThis.devicePixelRatio || 1;
    const canvas = this._canvas;
    const inner = Math.max(0, (ring.radius - ring.width / 2) * scale);
    const outer = (ring.radius + ring.width / 2) * scale;
    const cx = x * scale;
    const cy = y * scale;
    const left = Math.max(0, Math.floor(cx - outer));
    const top = Math.max(0, Math.floor(cy - outer));
    const right = Math.min(canvas.width, Math.ceil(cx + outer));
    const bottom = Math.min(canvas.height, Math.ceil(cy + outer));
    if (right <= left || bottom <= top) return [];
    let pixels;
    try {
      pixels = ctx.getImageData(left, top, right - left, bottom - top).data;
    } catch {
      return [];
    }
    const width = right - left;
    const samples = [];
    const fallback = [];
    const plot = this._plot;
    const grid = this._data?.grid;
    for (let py = top; py < bottom; py += 1) {
      for (let px = left; px < right; px += 1) {
        const dx = px + 0.5 - cx;
        const dy = py + 0.5 - cy;
        const distance = Math.hypot(dx, dy);
        if (distance < inner || distance > outer) continue;
        const at = ((py - top) * width + (px - left)) * 4;
        const luminance = relativeLuminance([
          pixels[at],
          pixels[at + 1],
          pixels[at + 2],
        ]);
        fallback.push(luminance);
        const cell =
          plot && grid
            ? plotCell(
                plot,
                grid,
                (px + 0.5) / scale,
                (py + 0.5) / scale
              )
            : null;
        if (cell && this._cellHasData(cell.index)) samples.push(luminance);
      }
    }
    return samples.length ? samples : fallback;
  }

  _paintNow(ctx, x0, y0, plotW, plotH, view) {
    if (!this._config.show_sun || !this._sun) return;
    const x = this._azimuthX(this._sun.azimuth, x0, plotW, view);
    if (x === null) {
      this._sunOutside = true;
      return;
    }
    const y = this._elevationY(this._sun.elevation, y0, plotH, view);
    if (y < y0 || y > y0 + plotH) return;
    const ring = this._sun.is_up ? SUN_MARKER.rings.up : SUN_MARKER.rings.down;
    const background = this._ringLuminances(ctx, x, y, ring);
    const tone = sunMarkerTone(background, this._markerTone);
    this._markerTone = tone;
    ctx.save();
    ctx.beginPath();
    ctx.arc(x, y, ring.radius, 0, Math.PI * 2);
    ctx.strokeStyle = `rgb(${SUN_MARKER.tones[tone].join(", ")})`;
    ctx.lineWidth = ring.width;
    ctx.stroke();
    ctx.restore();
  }

  _paintAxes(ctx, x0, y0, plotW, plotH, view, muted) {
    const labels = this._labelsMode();
    const bearings = BEARINGS[uiLanguage(this._hass)] || BEARINGS.en;
    ctx.save();
    ctx.fillStyle = muted;
    ctx.font = '11px "Segoe UI", system-ui, sans-serif';
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    const span = this._span(view);
    let drawn = 0;
    let lastRight = -Infinity;
    const put = (azimuth, label) => {
      const value = ((azimuth % 360) + 360) % 360;
      const x = this._azimuthX(value, x0, plotW, view);
      if (x === null) return false;
      const width = ctx.measureText(label).width;
      if (width > plotW) return false;
      // keep edge labels (north at 0°) fully inside the plot
      const cx = Math.min(
        x0 + plotW - width / 2,
        Math.max(x0 + width / 2, x)
      );
      const left = cx - width / 2;
      const right = cx + width / 2;
      if (left < lastRight + 4) return false;
      ctx.fillText(label, cx, y0 + plotH + 8);
      lastRight = right;
      drawn += 1;
      return true;
    };
    if (labels !== "none") {
      const entries = azimuthLabels({
        labels,
        bearings,
        span,
        azimuthMin: view.azimuth_min,
        plotW,
        measureText: (text) => ctx.measureText(text).width,
      });
      for (const entry of entries) put(entry.azimuth, entry.label);
      if (drawn === 0) {
        const mid = (view.azimuth_min + span / 2) % 360;
        put(mid, azimuthLabel(labels, bearings, mid));
      }
    }
    ctx.textAlign = "right";
    ctx.textBaseline = "middle";
    const elevationSpan = view.elevation_max - view.elevation_min;
    const elevStep = elevationSpan <= 30 ? 10 : elevationSpan <= 60 ? 15 : 30;
    for (
      let elevation = Math.ceil(view.elevation_min / elevStep) * elevStep;
      elevation <= view.elevation_max;
      elevation += elevStep
    ) {
      const y = this._elevationY(elevation, y0, plotH, view);
      ctx.fillText(`${elevation}°`, x0 - 6, y);
    }
    ctx.restore();
  }

  _showTip(event) {
    const rect = this._canvas.getBoundingClientRect();
    this._tipPoint = {
      x: event.clientX - rect.left,
      y: event.clientY - rect.top,
    };
    this._showTipAt(this._tipPoint.x, this._tipPoint.y);
  }

  _showTipAt(px, py) {
    if (!this._plot || !this._data || !this._values) return;
    const cell = plotCell(this._plot, this._data.grid, px, py);
    if (cell === null) {
      this._tip.hidden = true;
      return;
    }
    const reading = cellReading(this._values, cell.index);
    const s = strings(this._hass);
    this._tip.textContent = singleTooltipText(
      reading,
      cell,
      this._numberFormatter(),
      s,
    );
    this._tip.hidden = false;
    const rect = this._canvas.getBoundingClientRect();
    const width = this._tip.offsetWidth;
    const height = this._tip.offsetHeight;
    const left = Math.min(
      rect.width - width / 2 - 4,
      Math.max(width / 2 + 4, px)
    );
    const top = Math.min(
      rect.height - 4,
      Math.max(height * 1.2 + 4, py)
    );
    this._tip.style.left = `${left}px`;
    this._tip.style.top = `${top}px`;
  }

  _showMessage(message, error = false) {
    this._msg.textContent = message;
    this._msg.hidden = false;
    this._msg.classList.toggle("error", error);
  }

  _hideMessage() {
    this._msg.hidden = true;
    this._msg.textContent = "";
  }

  _errorText(error) {
    return errorText(error, strings(this._hass));
  }
}


async function decodeValues(grid, values, s) {
  if (!("DecompressionStream" in globalThis)) {
    throw new Error(s.uncompressable);
  }
  if (values?.codec !== "u32u16-zlib-b64") {
    throw new Error(s.unknownFormat);
  }
  const cells = values.cells;
  if (cells !== grid.columns * grid.rows) {
    throw new Error(s.cellCount);
  }
  const sentinel = Number(values.sentinel);
  const maxCount = Number(values.max_count);
  if (
    !Number.isInteger(sentinel) ||
    sentinel < 0 ||
    sentinel > 0xffffffff ||
    !Number.isInteger(maxCount) ||
    maxCount <= 0 ||
    maxCount > 0xffff
  ) {
    throw new Error(s.unknownFormat);
  }
  const raw = Uint8Array.from(atob(values.payload), (c) => c.charCodeAt(0));
  const stream = new Blob([raw]).stream().pipeThrough(
    new DecompressionStream("deflate")
  );
  const buffer = await new Response(stream).arrayBuffer();
  if (buffer.byteLength !== cells * 6) {
    throw new Error(s.payloadLength);
  }
  const view = new DataView(buffer);
  const maxima = new Uint32Array(cells);
  const counts = new Uint16Array(cells);
  for (let index = 0; index < cells; index += 1) {
    maxima[index] = view.getUint32(index * 4, true);
    counts[index] = view.getUint16(cells * 4 + index * 2, true);
    if (counts[index] > maxCount) throw new Error(s.unknownFormat);
  }
  return { maxima, counts, sentinel };
}

async function decodeChannels(grid, channels, expected, s) {
  if (channels.length !== expected) throw new Error(s.unknownFormat);
  const result = [];
  for (const channel of channels) {
    result.push(await decodeValues(grid, channel.values, s));
  }
  return result;
}


/* ------------------------------------------------------------- duo card -- */

class SpotOfShadeDuoCard extends SpotOfShadeCard {
  static getConfigElement() {
    return document.createElement("spot-of-shade-duo-card-editor");
  }

  static getStubConfig(hass) {
    const entities = statusEntities(hass);
    return {
      entity: entities[0] || "",
      entity_second: entities[1] || "",
    };
  }

  constructor() {
    super();
    this._valuesSecond = null;
    this._imageEntities = [];
    this._lastTokens = [];
    this._duoCap = document.createElement("div");
    this._duoCap.className = "duo-cap";
    this._duoCap.hidden = true;
    this._duoLegend = document.createElement("div");
    this._duoLegend.className = "duo-legend";
    this._duoLegend.hidden = true;
    const marker =
      '<svg class="mk max" viewBox="0 0 10 8" aria-hidden="true">' +
      '<title></title><polygon points="0,0 10,0 5,8"/></svg>' +
      '<svg class="mk now" viewBox="0 0 10 8" aria-hidden="true">' +
      '<title></title><polygon points="5,0 10,8 0,8"/></svg>';
    this._duoLegend.innerHTML =
      '<div class="duo-scale"><div class="duo-head">' +
      '<span class="duo-name"></span><span class="duo-value"></span></div>' +
      '<div class="duo-bar" role="img">' + marker + '</div></div>' +
      '<div class="duo-scale"><div class="duo-head">' +
      '<span class="duo-name"></span><span class="duo-value"></span></div>' +
      '<div class="duo-bar" role="img">' + marker + '</div></div>';
    this._legendBlock.append(this._duoCap);
    this._legendBlock.append(this._duoLegend);
    this._duoScales = [...this._duoLegend.querySelectorAll(".duo-scale")];
    this._duoNames = [...this._duoLegend.querySelectorAll(".duo-name")];
    this._duoValues = [...this._duoLegend.querySelectorAll(".duo-value")];
    this._duoBars = [...this._duoLegend.querySelectorAll(".duo-bar")];
    this._duoMaxMarks = [...this._duoLegend.querySelectorAll(".mk.max")];
    this._duoNowMarks = [...this._duoLegend.querySelectorAll(".mk.now")];
    this._duoMaxTitles = this._duoMaxMarks.map((mark) =>
      mark.querySelector("title")
    );
    this._duoNowTitles = this._duoNowMarks.map((mark) =>
      mark.querySelector("title")
    );
    this._duoMarkers = [...this._duoMaxMarks, ...this._duoNowMarks];
    this._sourceReported = [null, null];
    for (const [mark, title] of [
      ...this._duoMaxMarks.map((mark, index) => [mark, this._duoMaxTitles[index]]),
      ...this._duoNowMarks.map((mark, index) => [mark, this._duoNowTitles[index]]),
    ]) {
      mark.addEventListener("pointerenter", (event) => {
        if (event.pointerType !== "touch" && !this._mtipPinned) {
          this._showMarkerTip(mark, title);
        }
      });
      mark.addEventListener("pointerleave", () => {
        if (this._mtipPinned) return;
        this._mtip.hidden = true;
        this._mtipFor = null;
      });
      mark.addEventListener("pointerdown", () => {
        this._mtipPinned = !this._mtipPinned;
        if (!this._mtipPinned) {
          this._mtip.hidden = true;
          this._mtipFor = null;
          return;
        }
        this._showMarkerTip(mark, title);
      });
      mark.addEventListener("pointercancel", () => {
        this._mtipPinned = false;
        this._mtip.hidden = true;
        this._mtipFor = null;
      });
    }
    this._tip.style.whiteSpace = "pre-line";
    this._tip.style.textAlign = "left";
    this._stats.style.whiteSpace = "pre-line";
  }

  setConfig(config) {
    this._config = cardConfig(config, "duo");
    this._start();
  }

  _resolveEntry() {
    const first =
      this._hass?.states?.[this._config?.entity]?.attributes?.entry_id;
    const second =
      this._hass?.states?.[this._config?.entity_second]?.attributes?.entry_id;
    if (first && second) return `${first}|${second}`;
    return null;
  }

  _start() {
    if (!this._hass || !this._config) return;
    const entryId = this._resolveEntry();
    if (!entryId) {
      this._resetForEntry(null);
      this._showMessage(
        duoMissingMessage(this._config, this._hass, strings(this._hass)),
        true,
      );
      return;
    }
    if (entryId !== this._entryId) {
      this._resetForEntry(entryId);
    } else if (this._data) {
      this._updateChrome();
      this._draw();
      return;
    }
    if (!this._loading) this._load();
  }

  _resetForEntry(entryId) {
    super._resetForEntry(entryId);
    this._valuesSecond = null;
    this._imageEntities = [];
    this._lastTokens = [];
    this._sourceReported = [null, null];
    if (this._duoLegend) this._duoLegend.hidden = true;
    this._clearDuoReadings();
    this._syncLegendBlock();
  }

  _onHass() {
    if (!this._data) {
      const entryId = this._resolveEntry();
      if (entryId && entryId !== this._entryId) this._start();
      return;
    }
    this._syncTheme();
    this._updateReadings();
    if (!this._imageEntities.length) return;
    const { changed, tokens } = nextImageTokens(
      this._imageEntities,
      this._hass.states,
      this._lastTokens,
    );
    this._lastTokens = tokens;
    if (!changed) return;
    if (document.visibilityState !== "visible") return;
    if (this._debounce) clearTimeout(this._debounce);
    this._debounce = setTimeout(() => this._load(true), 2000);
  }

  async _load(quiet = false) {
    if (!this._entryId || !this._hass || this._loading || !this.isConnected) {
      return;
    }
    const generation = this._generation;
    const entryKey = this._entryId;
    const seq = ++this._fetchSeq;
    this._loading = true;
    if (!quiet) this._showMessage(strings(this._hass).loading);
    try {
      const data = await this._hass.callWS({
        type: "spot_of_shade/duo",
        entry_ids: entryKey.split("|"),
      });
      if (generation !== this._generation || seq !== this._fetchSeq) return;
      if (!this.isConnected) return;
      const apiState = apiVersionState(data?.api_version);
      if (apiState === "old") {
        this._showMessage(strings(this._hass).apiTooOld, true);
        return;
      }
      if (apiState === "new") {
        this._showMessage(strings(this._hass).apiTooNew, true);
        return;
      }
      const decoded = await this._decode(data);
      if (generation !== this._generation || seq !== this._fetchSeq) return;
      if (!this.isConnected) return;
      this._data = data;
      this._imageEntities = (data.channels || []).map((ch) => ch.image_entity);
      this._lastTokens = this._imageEntities.map((entity) =>
        entity ? this._hass.states[entity]?.state : null
      );
      this._values = decoded[0];
      this._valuesSecond = decoded[1];
      this._error = null;
      this._clearRetryTimer();
      this._retryPending = false;
      this._retryAttempt = 0;
      this._hideMessage();
      this._updateChrome();
      this._draw();
      this._startTimers();
      this._sunTick();
    } catch (err) {
      if (generation !== this._generation || seq !== this._fetchSeq) return;
      const code = this._errorCode(err);
      if (code === "not_found" || code === "unauthorized") {
        this._resetForEntry(entryKey);
        this._showMessage(this._errorText(err), true);
        this._scheduleRetry();
        return;
      }
      if (
        code === "grid_mismatch" ||
        code === "location_mismatch" ||
        code === "same_entry"
      ) {
        this._stopTimers();
        this._imageEntities = [];
        this._lastTokens = [];
        this._sourceReported = [null, null];
        this._data = null;
        this._values = null;
        this._valuesSecond = null;
        this._pinned = false;
        this._tip.hidden = true;
        this._duoLegend.hidden = true;
        this._syncLegendBlock();
        const context = this._canvas.getContext("2d");
        if (context) {
          context.clearRect(0, 0, this._canvas.width, this._canvas.height);
        }
        this._showMessage(this._errorText(err), true);
        this._scheduleRetry();
        return;
      }
      if (!this._data) this._showMessage(this._errorText(err), true);
      else this._hideMessage();
      this._scheduleRetry();
    } finally {
      this._loading = false;
      if (this._retryPending && this.isConnected && !this._retryTimer) {
        this._retryPending = false;
        this._load(true);
      }
    }
  }

  _decode(data) {
    return decodeChannels(
      data.grid,
      data.channels || [],
      2,
      strings(this._hass)
    );
  }

  async _sunTick() {
    if (this._entryId) {
      await this._sunTickMany(this._entryId.split("|"));
    }
  }

  _gridMismatchText() {
    return duoGridMismatchText(
      this._config,
      this._hass,
      strings(this._hass),
    );
  }

  _errorText(error) {
    return errorText(
      error,
      strings(this._hass),
      "duo",
      () => this._gridMismatchText(),
    );
  }

  _channelLabels() {
    return channelLabels(
      this._config,
      this._data?.channels,
      ["label", "label_second"],
    );
  }

  _scaleReferences() {
    return duoReferences(this._data, this._config.crop, this._config.scale);
  }

  _cellHasData(index) {
    const references = this._scaleReferences();
    return [this._values, this._valuesSecond].some((values, channel) => {
      if (!values || references[channel] <= 0) return false;
      const maximum = values.maxima[index];
      return (
        values.counts[index] > 0 &&
        maximum !== values.sentinel &&
        maximum > 0
      );
    });
  }

  _updateChrome() {
    const data = this._data;
    if (!data) return;
    const s = strings(this._hass);
    const labels = this._channelLabels();
    const title = this._config.title || labels.join(" · ");
    this._title.textContent = title;
    if (!this._config.show_stats) {
      this._stats.textContent = "";
    } else {
      const formatter = this._numberFormatter();
      this._stats.textContent = (data.channels || [])
        .map((channel, index) => {
          const cells = formatter.format(channel.stats?.filled_cells ?? 0);
          const samples = formatter.format(channel.stats?.samples ?? 0);
          return `${labels[index]}: ${s.stats(cells, samples)}`;
        })
        .join("\n");
    }
    this._canvas.setAttribute(
      "aria-label",
      s.duoAria(title || "Spot of Shade", labels[0], labels[1])
    );
    const references = this._scaleReferences();
    const show =
      this._config.show_legend && references.some((value) => value >= 0);
    this._duoLegend.hidden = !show;
    if (show) this._renderDuoLegend(references, labels);
    this._updateReadings();
    this._syncLegendBlock();
  }

  _duoGradient(color) {
    return duoGradient(color, this._config.brightness);
  }

  _renderDuoLegend(references, labels) {
    const colors =
      DUO_COLORS[this._config.colors] || DUO_COLORS["teal-amber"];
    const formatter = this._numberFormatter();
    const value = (reference) =>
      reference >= 0 ? `${formatter.format(reference)} W` : null;
    for (let index = 0; index < 2; index += 1) {
      const text = value(references[index]);
      this._duoNames[index].textContent = labels[index];
      this._duoValues[index].textContent = text ?? "–";
      this._duoBars[index].style.background = this._duoGradient(
        colors[index]
      );
      this._duoBars[index].setAttribute(
        "aria-label",
        text ? `${labels[index]}: 0–${text}` : labels[index]
      );
    }
  }

  _syncLegendBlock() {
    this._legendBlock.hidden =
      (!this._duoCap || this._duoCap.hidden) &&
      (!this._duoLegend || this._duoLegend.hidden);
  }

  _markersHidden() {
    return !this._duoLegend || this._duoLegend.hidden;
  }

  _clearDuoReadings() {
    this._cap.hidden = true;
    this._mkMax.style.display = "none";
    this._mkNow.style.display = "none";
    if (this._duoCap) this._duoCap.hidden = true;
    for (const mark of this._duoMarkers || []) mark.style.display = "none";
    for (const scale of this._duoScales || []) {
      scale.classList.remove("has-max", "has-latest");
    }
    this._mtip.hidden = true;
    this._mtipPinned = false;
    this._mtipFor = null;
  }

  _updateReadings() {
    this._cap.hidden = true;
    this._mkMax.style.display = "none";
    this._mkNow.style.display = "none";
    if (!this._data || !this._values || !this._valuesSecond) {
      this._clearDuoReadings();
      this._syncLegendBlock();
      return;
    }
    const mode = this._readingsMode();
    if (mode === "none") {
      this._clearDuoReadings();
      this._syncLegendBlock();
      return;
    }
    const s = strings(this._hass);
    const formatter = this._numberFormatter();
    const references = this._scaleReferences();
    const labels = this._channelLabels();
    const showMax = mode === "max" || mode === "both";
    const showLatest = mode === "latest" || mode === "both";
    const lines = [];
    for (let index = 0; index < 2; index += 1) {
      const values = index === 0 ? this._values : this._valuesSecond;
      const entity =
        index === 0 ? this._config.entity : this._config.entity_second;
      const status = this._hass?.states?.[entity];
      const source = status?.attributes?.power_sensor;
      const limitValue = Number(status?.attributes?.max_power);
      const limit =
        Number.isFinite(limitValue) && limitValue > 0 ? limitValue : 0;
      const scale = this._duoScales[index];
      scale.classList.toggle("has-max", showMax);
      scale.classList.toggle("has-latest", showLatest);
      const parts = [];
      if (showLatest) {
        const sourceState = source ? this._hass?.states?.[source] : null;
        const reading = sourceState
          ? readingFromState(
              sourceState,
              sourceAge(this._sourceReported?.[index] ?? null)
            )
          : { watt: null, age: null, stale: false };
        const latest = latestReadingText(
          reading,
          limit,
          formatter,
          s,
          (age) => this._ago(age),
        );
        parts.push(latest.text);
        const mark = this._duoNowMarks[index];
        if (latest.value !== null && references[index] > 0) {
          this._place(mark, reading.watt / references[index]);
          mark.classList.toggle("over", latest.over);
          mark.style.display = "block";
          const ago = reading.age === null ? null : this._ago(reading.age);
          this._duoNowTitles[index].textContent = latestMarkerTitle(
            latest.value,
            ago,
            s,
          );
        } else {
          mark.style.display = "none";
        }
      } else {
        this._duoNowMarks[index].style.display = "none";
      }
      if (showMax) {
        let cell = null;
        if (this._sun) {
          const cellIndex = this._cellAt(
            this._sun.azimuth,
            this._sun.elevation,
          );
          if (cellIndex !== null) cell = cellReading(values, cellIndex);
        }
        const max = maxReadingText(cell, formatter, s);
        const mark = this._duoMaxMarks[index];
        parts.push(max.text);
        if (cell !== null && references[index] > 0) {
          this._place(mark, cell.watt / references[index]);
          mark.style.display = "block";
          this._duoMaxTitles[index].textContent = max.title;
        } else {
          mark.style.display = "none";
        }
      } else {
        this._duoMaxMarks[index].style.display = "none";
      }
      lines.push(`${labels[index]}: ${parts.join(" · ")}`);
    }
    this._duoCap.textContent = lines.join("\n");
    this._duoCap.hidden = false;
    this._syncLegendBlock();
    if (this._mtipFor) {
      const { marker, title } = this._mtipFor;
      const visible =
        marker.style.display !== "none" &&
        title.textContent &&
        !this._duoLegend.hidden;
      if (visible) {
        this._showMarkerTip(marker, title);
      } else {
        this._mtipPinned = false;
        this._mtip.hidden = true;
        this._mtipFor = null;
      }
    }
  }

  _paintCells(ctx, x0, y0, cell, view) {
    const data = this._data;
    const grid = data.grid;
    const first = this._values;
    const second = this._valuesSecond;
    if (!first || !second) return;
    const references = this._scaleReferences();
    const colors =
      DUO_COLORS[this._config.colors] || DUO_COLORS["teal-amber"];
    const curve = this._config.brightness;
    const offscreen = document.createElement("canvas");
    offscreen.width = view.columns;
    offscreen.height = view.rows;
    const offCtx = offscreen.getContext("2d");
    const image = offCtx.createImageData(view.columns, view.rows);
    const pixels = image.data;
    for (let row = 0; row < view.rows; row += 1) {
      const storageRow = view.row0 + (view.rows - 1 - row);
      for (let col = 0; col < view.columns; col += 1) {
        const storageCol = view.column0 + col;
        const index = storageRow * grid.columns + storageCol;
        const rgb = duoCellRgb(
          colors,
          first,
          second,
          references,
          index,
          curve,
        );
        if (rgb === null) continue;
        const at = (row * view.columns + col) * 4;
        pixels[at] = rgb[0];
        pixels[at + 1] = rgb[1];
        pixels[at + 2] = rgb[2];
        pixels[at + 3] = 255;
      }
    }
    offCtx.putImageData(image, 0, 0);
    const previous = ctx.imageSmoothingEnabled;
    ctx.imageSmoothingEnabled = false;
    ctx.drawImage(offscreen, x0, y0, cell * view.columns, cell * view.rows);
    ctx.imageSmoothingEnabled = previous;
  }

  _paintHorizon(ctx, x0, y0, cell, view, values, muted) {
    const grid = this._data.grid;
    if (view.elevation_min > 0 || view.elevation_max < 0) return;
    const row = Math.floor((0 - view.elevation_min) / grid.cell_size);
    if (row < 0 || row >= view.rows) return;
    const y = Math.round(y0 + (view.rows - 1 - row + 0.5) * cell) + 0.5;
    const plotW = cell * view.columns;
    const period = 9;
    const dash = 4;
    const other = this._valuesSecond || values;
    ctx.save();
    ctx.strokeStyle = muted;
    ctx.globalAlpha = 0.5;
    ctx.lineWidth = 1;
    ctx.beginPath();
    let start = -1;
    for (let px = 0; px <= plotW; px += 1) {
      const column =
        px < plotW ? Math.min(view.columns - 1, Math.floor(px / cell)) : -1;
      let free = false;
      if (column >= 0) {
        const index =
          (view.row0 + row) * grid.columns + view.column0 + column;
        const unseen = (reading) =>
          reading.maxima[index] === reading.sentinel ||
          reading.counts[index] === 0;
        free = unseen(values) && unseen(other);
      }
      const on = free && px % period < dash;
      if (on && start < 0) start = px;
      if (!on && start >= 0) {
        ctx.moveTo(x0 + start, y);
        ctx.lineTo(x0 + px - 1, y);
        start = -1;
      }
    }
    ctx.stroke();
    ctx.restore();
  }

  _showTipAt(px, py) {
    if (!this._plot || !this._data || !this._values || !this._valuesSecond) {
      return;
    }
    const cell = plotCell(this._plot, this._data.grid, px, py);
    if (cell === null) {
      this._tip.hidden = true;
      return;
    }
    const s = strings(this._hass);
    const formatter = this._numberFormatter();
    const labels = this._channelLabels();
    const readings = [
      cellReading(this._values, cell.index),
      cellReading(this._valuesSecond, cell.index),
    ];
    this._tip.textContent = channelTooltipText(
      readings,
      labels,
      cell,
      formatter,
      s,
    );
    this._tip.hidden = false;
    const rect = this._canvas.getBoundingClientRect();
    const width = this._tip.offsetWidth;
    const height = this._tip.offsetHeight;
    const left = Math.min(
      rect.width - width / 2 - 4,
      Math.max(width / 2 + 4, px)
    );
    const top = Math.min(rect.height - 4, Math.max(height * 1.2 + 4, py));
    this._tip.style.left = `${left}px`;
    this._tip.style.top = `${top}px`;
  }
}

/* ------------------------------------------------------------ trio card -- */

class SpotOfShadeTrioCard extends SpotOfShadeCard {
  static getConfigElement() {
    return document.createElement("spot-of-shade-trio-card-editor");
  }

  static getStubConfig(hass) {
    const entities = statusEntities(hass);
    return {
      entity: entities[0] || "",
      entity_second: entities[1] || "",
      entity_third: entities[2] || "",
    };
  }

  constructor() {
    super();
    this._valuesSecond = null;
    this._valuesThird = null;
    this._imageEntities = [];
    this._lastTokens = [];
    this._trioCap = document.createElement("div");
    this._trioCap.className = "trio-cap";
    this._trioCap.hidden = true;
    this._trioLegend = document.createElement("div");
    this._trioLegend.className = "trio-legend";
    this._trioLegend.hidden = true;
    const marker =
      '<svg class="mk max" viewBox="0 0 10 8" aria-hidden="true">' +
      '<title></title><polygon points="0,0 10,0 5,8"/></svg>' +
      '<svg class="mk now" viewBox="0 0 10 8" aria-hidden="true">' +
      '<title></title><polygon points="5,0 10,8 0,8"/></svg>';
    const scale =
      '<div class="trio-scale"><div class="trio-head">' +
      '<span class="trio-name"></span><span class="trio-value"></span></div>' +
      '<div class="trio-bar" role="img">' + marker + '</div></div>';
    this._trioLegend.innerHTML = scale + scale + scale;
    this._legendBlock.append(this._trioCap);
    this._legendBlock.append(this._trioLegend);
    this._trioScales = [...this._trioLegend.querySelectorAll(".trio-scale")];
    this._trioNames = [...this._trioLegend.querySelectorAll(".trio-name")];
    this._trioValues = [...this._trioLegend.querySelectorAll(".trio-value")];
    this._trioBars = [...this._trioLegend.querySelectorAll(".trio-bar")];
    this._trioMaxMarks = [...this._trioLegend.querySelectorAll(".mk.max")];
    this._trioNowMarks = [...this._trioLegend.querySelectorAll(".mk.now")];
    this._trioMaxTitles = this._trioMaxMarks.map((mark) =>
      mark.querySelector("title")
    );
    this._trioNowTitles = this._trioNowMarks.map((mark) =>
      mark.querySelector("title")
    );
    this._trioMarkers = [...this._trioMaxMarks, ...this._trioNowMarks];
    this._sourceReported = [null, null, null];
    for (const [mark, title] of [
      ...this._trioMaxMarks.map((mark, index) => [mark, this._trioMaxTitles[index]]),
      ...this._trioNowMarks.map((mark, index) => [mark, this._trioNowTitles[index]]),
    ]) {
      mark.addEventListener("pointerenter", (event) => {
        if (event.pointerType !== "touch" && !this._mtipPinned) {
          this._showMarkerTip(mark, title);
        }
      });
      mark.addEventListener("pointerleave", () => {
        if (this._mtipPinned) return;
        this._mtip.hidden = true;
        this._mtipFor = null;
      });
      mark.addEventListener("pointerdown", () => {
        this._mtipPinned = !this._mtipPinned;
        if (!this._mtipPinned) {
          this._mtip.hidden = true;
          this._mtipFor = null;
          return;
        }
        this._showMarkerTip(mark, title);
      });
      mark.addEventListener("pointercancel", () => {
        this._mtipPinned = false;
        this._mtip.hidden = true;
        this._mtipFor = null;
      });
    }
    this._tip.style.whiteSpace = "pre-line";
    this._tip.style.textAlign = "left";
    this._stats.style.whiteSpace = "pre-line";
  }

  setConfig(config) {
    this._config = cardConfig(config, "trio");
    this._start();
  }

  _resolveEntry() {
    const id = (entity) =>
      this._hass?.states?.[entity]?.attributes?.entry_id;
    const first = id(this._config?.entity);
    const second = id(this._config?.entity_second);
    const third = id(this._config?.entity_third);
    if (first && second && third) return `${first}|${second}|${third}`;
    return null;
  }

  _start() {
    if (!this._hass || !this._config) return;
    const entryId = this._resolveEntry();
    if (!entryId) {
      this._resetForEntry(null);
      this._showMessage(
        trioMissingMessage(this._config, this._hass, strings(this._hass)),
        true,
      );
      return;
    }
    if (entryId !== this._entryId) {
      this._resetForEntry(entryId);
    } else if (this._data) {
      this._updateChrome();
      this._draw();
      return;
    }
    if (!this._loading) this._load();
  }

  _resetForEntry(entryId) {
    super._resetForEntry(entryId);
    this._valuesSecond = null;
    this._valuesThird = null;
    this._imageEntities = [];
    this._lastTokens = [];
    this._sourceReported = [null, null, null];
    if (this._trioLegend) this._trioLegend.hidden = true;
    this._clearTrioReadings();
    this._syncLegendBlock();
  }

  _onHass() {
    if (!this._data) {
      const entryId = this._resolveEntry();
      if (entryId && entryId !== this._entryId) this._start();
      return;
    }
    this._syncTheme();
    this._updateReadings();
    if (!this._imageEntities.length) return;
    const { changed, tokens } = nextImageTokens(
      this._imageEntities,
      this._hass.states,
      this._lastTokens,
    );
    this._lastTokens = tokens;
    if (!changed) return;
    if (document.visibilityState !== "visible") return;
    if (this._debounce) clearTimeout(this._debounce);
    this._debounce = setTimeout(() => this._load(true), 2000);
  }

  async _load(quiet = false) {
    if (!this._entryId || !this._hass || this._loading || !this.isConnected) {
      return;
    }
    const generation = this._generation;
    const entryKey = this._entryId;
    const seq = ++this._fetchSeq;
    this._loading = true;
    if (!quiet) this._showMessage(strings(this._hass).loading);
    try {
      const data = await this._hass.callWS({
        type: "spot_of_shade/trio",
        entry_ids: entryKey.split("|"),
      });
      if (generation !== this._generation || seq !== this._fetchSeq) return;
      if (!this.isConnected) return;
      const apiState = apiVersionState(data?.api_version);
      if (apiState === "old") {
        this._showMessage(strings(this._hass).apiTooOld, true);
        return;
      }
      if (apiState === "new") {
        this._showMessage(strings(this._hass).apiTooNew, true);
        return;
      }
      const decoded = await this._decode(data);
      if (generation !== this._generation || seq !== this._fetchSeq) return;
      if (!this.isConnected) return;
      this._data = data;
      this._imageEntities = (data.channels || []).map((ch) => ch.image_entity);
      this._lastTokens = this._imageEntities.map((entity) =>
        entity ? this._hass.states[entity]?.state : null
      );
      this._values = decoded[0];
      this._valuesSecond = decoded[1];
      this._valuesThird = decoded[2];
      this._error = null;
      this._clearRetryTimer();
      this._retryPending = false;
      this._retryAttempt = 0;
      this._hideMessage();
      this._updateChrome();
      this._draw();
      this._startTimers();
      this._sunTick();
    } catch (err) {
      if (generation !== this._generation || seq !== this._fetchSeq) return;
      const code = this._errorCode(err);
      if (code === "not_found" || code === "unauthorized") {
        this._resetForEntry(entryKey);
        this._showMessage(this._errorText(err), true);
        this._scheduleRetry();
        return;
      }
      if (
        code === "grid_mismatch" ||
        code === "location_mismatch" ||
        code === "same_entry"
      ) {
        this._stopTimers();
        this._imageEntities = [];
        this._lastTokens = [];
        this._sourceReported = [null, null, null];
        this._data = null;
        this._values = null;
        this._valuesSecond = null;
        this._valuesThird = null;
        this._pinned = false;
        this._tip.hidden = true;
        this._trioLegend.hidden = true;
        this._syncLegendBlock();
        const context = this._canvas.getContext("2d");
        if (context) {
          context.clearRect(0, 0, this._canvas.width, this._canvas.height);
        }
        this._showMessage(this._errorText(err), true);
        this._scheduleRetry();
        return;
      }
      if (!this._data) this._showMessage(this._errorText(err), true);
      else this._hideMessage();
      this._scheduleRetry();
    } finally {
      this._loading = false;
      if (this._retryPending && this.isConnected && !this._retryTimer) {
        this._retryPending = false;
        this._load(true);
      }
    }
  }

  _decode(data) {
    return decodeChannels(
      data.grid,
      data.channels || [],
      3,
      strings(this._hass)
    );
  }

  async _sunTick() {
    if (this._entryId) {
      await this._sunTickMany(this._entryId.split("|"));
    }
  }

  _gridMismatchText() {
    return trioGridMismatchText(
      this._config,
      this._hass,
      strings(this._hass),
    );
  }

  _errorText(error) {
    return errorText(
      error,
      strings(this._hass),
      "trio",
      () => this._gridMismatchText(),
    );
  }

  _channelLabels() {
    return channelLabels(
      this._config,
      this._data?.channels,
      ["label", "label_second", "label_third"],
    );
  }

  _scaleReferences() {
    return trioReferences(this._data, this._config.crop);
  }

  _cellHasData(index) {
    const references = this._scaleReferences();
    return [
      this._values,
      this._valuesSecond,
      this._valuesThird,
    ].some((values, channel) => {
      if (!values || references[channel] <= 0) return false;
      const maximum = values.maxima[index];
      return (
        values.counts[index] > 0 &&
        maximum !== values.sentinel &&
        maximum > 0
      );
    });
  }

  _updateChrome() {
    const data = this._data;
    if (!data) return;
    const s = strings(this._hass);
    const labels = this._channelLabels();
    const title = this._config.title || labels.join(" · ");
    this._title.textContent = title;
    if (!this._config.show_stats) {
      this._stats.textContent = "";
    } else {
      const formatter = this._numberFormatter();
      this._stats.textContent = (data.channels || [])
        .map((channel, index) => {
          const cells = formatter.format(channel.stats?.filled_cells ?? 0);
          const samples = formatter.format(channel.stats?.samples ?? 0);
          return `${labels[index]}: ${s.stats(cells, samples)}`;
        })
        .join("\n");
    }
    this._canvas.setAttribute(
      "aria-label",
      s.trioAria(title || "Spot of Shade", labels[0], labels[1], labels[2])
    );
    const references = this._scaleReferences();
    const show =
      this._config.show_legend && references.some((value) => value >= 0);
    this._trioLegend.hidden = !show;
    if (show) this._renderTrioLegend(references, labels);
    this._updateReadings();
    this._syncLegendBlock();
  }

  _renderTrioLegend(references, labels) {
    const formatter = this._numberFormatter();
    const value = (reference) =>
      reference >= 0 ? `${formatter.format(reference)} W` : null;
    for (let index = 0; index < 3; index += 1) {
      const text = value(references[index]);
      this._trioNames[index].textContent = labels[index];
      this._trioValues[index].textContent = text ?? "–";
      this._trioBars[index].style.background = duoGradient(
        TRIO_COLORS[index],
        this._config.brightness
      );
      this._trioBars[index].setAttribute(
        "aria-label",
        text ? `${labels[index]}: 0–${text}` : labels[index]
      );
    }
  }

  _syncLegendBlock() {
    this._legendBlock.hidden =
      (!this._trioCap || this._trioCap.hidden) &&
      (!this._trioLegend || this._trioLegend.hidden);
  }

  _markersHidden() {
    return !this._trioLegend || this._trioLegend.hidden;
  }

  _isMarkerPath(path) {
    return (
      super._isMarkerPath(path) ||
      (this._trioMarkers || []).some((marker) => path.includes(marker))
    );
  }

  _clearTrioReadings() {
    this._cap.hidden = true;
    this._mkMax.style.display = "none";
    this._mkNow.style.display = "none";
    if (this._trioCap) this._trioCap.hidden = true;
    for (const mark of this._trioMarkers || []) mark.style.display = "none";
    for (const scale of this._trioScales || []) {
      scale.classList.remove("has-max", "has-latest");
    }
    this._mtip.hidden = true;
    this._mtipPinned = false;
    this._mtipFor = null;
  }

  _updateReadings() {
    this._cap.hidden = true;
    this._mkMax.style.display = "none";
    this._mkNow.style.display = "none";
    if (
      !this._data ||
      !this._values ||
      !this._valuesSecond ||
      !this._valuesThird
    ) {
      this._clearTrioReadings();
      this._syncLegendBlock();
      return;
    }
    const mode = this._readingsMode();
    if (mode === "none") {
      this._clearTrioReadings();
      this._syncLegendBlock();
      return;
    }
    const s = strings(this._hass);
    const formatter = this._numberFormatter();
    const references = this._scaleReferences();
    const labels = this._channelLabels();
    const showMax = mode === "max" || mode === "both";
    const showLatest = mode === "latest" || mode === "both";
    const channels = [this._values, this._valuesSecond, this._valuesThird];
    const entities = [
      this._config.entity,
      this._config.entity_second,
      this._config.entity_third,
    ];
    const lines = [];
    for (let index = 0; index < 3; index += 1) {
      const values = channels[index];
      const entity = entities[index];
      const status = this._hass?.states?.[entity];
      const source = status?.attributes?.power_sensor;
      const limitValue = Number(status?.attributes?.max_power);
      const limit =
        Number.isFinite(limitValue) && limitValue > 0 ? limitValue : 0;
      const scale = this._trioScales[index];
      scale.classList.toggle("has-max", showMax);
      scale.classList.toggle("has-latest", showLatest);
      const parts = [];
      if (showLatest) {
        const sourceState = source ? this._hass?.states?.[source] : null;
        const reading = sourceState
          ? readingFromState(
              sourceState,
              sourceAge(this._sourceReported?.[index] ?? null)
            )
          : { watt: null, age: null, stale: false };
        const latest = latestReadingText(
          reading,
          limit,
          formatter,
          s,
          (age) => this._ago(age),
        );
        parts.push(latest.text);
        const mark = this._trioNowMarks[index];
        if (latest.value !== null && references[index] > 0) {
          this._place(mark, reading.watt / references[index]);
          mark.classList.toggle("over", latest.over);
          mark.style.display = "block";
          const ago = reading.age === null ? null : this._ago(reading.age);
          this._trioNowTitles[index].textContent = latestMarkerTitle(
            latest.value,
            ago,
            s,
          );
        } else {
          mark.style.display = "none";
        }
      } else {
        this._trioNowMarks[index].style.display = "none";
      }
      if (showMax) {
        let cell = null;
        if (this._sun) {
          const cellIndex = this._cellAt(
            this._sun.azimuth,
            this._sun.elevation,
          );
          if (cellIndex !== null) cell = cellReading(values, cellIndex);
        }
        const max = maxReadingText(cell, formatter, s);
        const mark = this._trioMaxMarks[index];
        parts.push(max.text);
        if (cell !== null && references[index] > 0) {
          this._place(mark, cell.watt / references[index]);
          mark.style.display = "block";
          this._trioMaxTitles[index].textContent = max.title;
        } else {
          mark.style.display = "none";
        }
      } else {
        this._trioMaxMarks[index].style.display = "none";
      }
      lines.push(`${labels[index]}: ${parts.join(" · ")}`);
    }
    this._trioCap.textContent = lines.join("\n");
    this._trioCap.hidden = false;
    this._syncLegendBlock();
    if (this._mtipFor) {
      const { marker, title } = this._mtipFor;
      const visible =
        marker.style.display !== "none" &&
        title.textContent &&
        !this._trioLegend.hidden;
      if (visible) {
        this._showMarkerTip(marker, title);
      } else {
        this._mtipPinned = false;
        this._mtip.hidden = true;
        this._mtipFor = null;
      }
    }
  }

  _paintCells(ctx, x0, y0, cell, view) {
    const data = this._data;
    const grid = data.grid;
    const channels = [this._values, this._valuesSecond, this._valuesThird];
    if (channels.some((values) => !values)) return;
    const references = this._scaleReferences();
    const curve = this._config.brightness;
    const offscreen = document.createElement("canvas");
    offscreen.width = view.columns;
    offscreen.height = view.rows;
    const offCtx = offscreen.getContext("2d");
    const image = offCtx.createImageData(view.columns, view.rows);
    const pixels = image.data;
    for (let row = 0; row < view.rows; row += 1) {
      const storageRow = view.row0 + (view.rows - 1 - row);
      for (let col = 0; col < view.columns; col += 1) {
        const storageCol = view.column0 + col;
        const index = storageRow * grid.columns + storageCol;
        const rgb = trioCellRgb(channels, references, index, curve);
        if (rgb === null) continue;
        const at = (row * view.columns + col) * 4;
        pixels[at] = rgb[0];
        pixels[at + 1] = rgb[1];
        pixels[at + 2] = rgb[2];
        pixels[at + 3] = 255;
      }
    }
    offCtx.putImageData(image, 0, 0);
    const previous = ctx.imageSmoothingEnabled;
    ctx.imageSmoothingEnabled = false;
    ctx.drawImage(offscreen, x0, y0, cell * view.columns, cell * view.rows);
    ctx.imageSmoothingEnabled = previous;
  }

  _paintHorizon(ctx, x0, y0, cell, view, values, muted) {
    const grid = this._data.grid;
    if (view.elevation_min > 0 || view.elevation_max < 0) return;
    const row = Math.floor((0 - view.elevation_min) / grid.cell_size);
    if (row < 0 || row >= view.rows) return;
    const y = Math.round(y0 + (view.rows - 1 - row + 0.5) * cell) + 0.5;
    const plotW = cell * view.columns;
    const period = 9;
    const dash = 4;
    const readings = [values, this._valuesSecond, this._valuesThird].filter(
      Boolean
    );
    ctx.save();
    ctx.strokeStyle = muted;
    ctx.globalAlpha = 0.5;
    ctx.lineWidth = 1;
    ctx.beginPath();
    let start = -1;
    for (let px = 0; px <= plotW; px += 1) {
      const column =
        px < plotW ? Math.min(view.columns - 1, Math.floor(px / cell)) : -1;
      let free = false;
      if (column >= 0) {
        const index =
          (view.row0 + row) * grid.columns + view.column0 + column;
        const unseen = (reading) =>
          reading.maxima[index] === reading.sentinel ||
          reading.counts[index] === 0;
        free = readings.every(unseen);
      }
      const on = free && px % period < dash;
      if (on && start < 0) start = px;
      if (!on && start >= 0) {
        ctx.moveTo(x0 + start, y);
        ctx.lineTo(x0 + px - 1, y);
        start = -1;
      }
    }
    ctx.stroke();
    ctx.restore();
  }

  _showTipAt(px, py) {
    if (
      !this._plot ||
      !this._data ||
      !this._values ||
      !this._valuesSecond ||
      !this._valuesThird
    ) {
      return;
    }
    const cell = plotCell(this._plot, this._data.grid, px, py);
    if (cell === null) {
      this._tip.hidden = true;
      return;
    }
    const s = strings(this._hass);
    const formatter = this._numberFormatter();
    const labels = this._channelLabels();
    const readings = [
      cellReading(this._values, cell.index),
      cellReading(this._valuesSecond, cell.index),
      cellReading(this._valuesThird, cell.index),
    ];
    this._tip.textContent = channelTooltipText(
      readings,
      labels,
      cell,
      formatter,
      s,
    );
    this._tip.hidden = false;
    const rect = this._canvas.getBoundingClientRect();
    const width = this._tip.offsetWidth;
    const height = this._tip.offsetHeight;
    const left = Math.min(
      rect.width - width / 2 - 4,
      Math.max(width / 2 + 4, px)
    );
    const top = Math.min(rect.height - 4, Math.max(height * 1.2 + 4, py));
    this._tip.style.left = `${left}px`;
    this._tip.style.top = `${top}px`;
  }
}


/* --------------------------------------------------------------- editor -- */

class SpotOfShadeCardEditor extends HTMLElementBase {
  constructor() {
    super();
    this._hass = null;
    this._config = null;
    this._lang = "en";
    this._entitySignature = null;
    this.attachShadow({ mode: "open" });
    this.shadowRoot.innerHTML = this._template("en");
    this.shadowRoot.addEventListener("change", () => this._changed());
  }

  _template(lang) {
    const s = STRINGS[lang].editor;
    return `
      <style>
        .row { display: flex; flex-direction: column; gap: 4px; margin: 8px 0; }
        label { font-size: .8rem; color: var(--secondary-text-color, #888); }
        select, input[type=text] { padding: 6px; border-radius: 4px;
          border: 1px solid var(--divider-color, #ccc);
          background: var(--card-background-color, #fff); color: inherit; }
        .checks { display: flex; flex-wrap: wrap; gap: 12px; margin-top: 8px; }
        .checks label { display: flex; gap: 4px; align-items: center; color: inherit; }
      </style>
      <div class="row"><label>${s.entity}</label>
        <select name="entity"></select></div>
      <div class="row"><label>${s.title}</label>
        <input type="text" name="title"></div>
      <div class="row"><label>${s.palette}</label>
        <select name="palette">
          <option value="solar">${s.solar}</option>
          <option value="magma">${s.magma}</option>
          <option value="viridis">${s.viridis}</option>
          <option value="gray">${s.gray}</option>
        </select></div>
      <div class="row"><label>${s.brightness}</label>
        <select name="brightness"><option value="linear">${s.linear}</option>
          <option value="sqrt">${s.sqrt}</option></select></div>
      <div class="row"><label>${s.crop}</label>
        <select name="crop"><option value="auto">${s.auto}</option>
          <option value="full">${s.full}</option></select></div>
      <div class="row"><label>${s.labels}</label>
        <select name="labels"><option value="auto">${s.auto}</option>
          <option value="none">${s.none}</option>
          <option value="degrees">${s.degrees}</option>
          <option value="bearings">${s.bearings}</option></select></div>
      <div class="row"><label>${s.readings}</label>
        <select name="readings"><option value="none">${s.readingsNone}</option>
          <option value="latest">${s.readingsLatest}</option>
          <option value="max">${s.readingsMax}</option>
          <option value="both">${s.readingsBoth}</option></select></div>
      <div class="checks">
        <label><input type="checkbox" name="show_sun"> ${s.showSun}</label>
        <label><input type="checkbox" name="show_solstice">
          ${s.showSolstice}</label>
        <label><input type="checkbox" name="show_legend"> ${s.showLegend}</label>
        <label><input type="checkbox" name="show_stats"> ${s.showStats}</label>
      </div>`;
  }

  set hass(hass) {
    this._hass = hass;
    const lang = uiLanguage(hass);
    if (lang !== this._lang) {
      this._lang = lang;
      this.shadowRoot.innerHTML = this._template(lang);
      this._entitySignature = null;
      this._render();
    }
    this._renderEntities();
  }

  setConfig(config) {
    this._config = config;
    this._render();
  }

  _renderEntities() {
    const select = this.shadowRoot.querySelector("select[name=entity]");
    const current = this._config?.entity || "";
    const entities = statusEntities(this._hass);
    // HA pushes a new `hass` on every state change. Rebuilding the options
    // closes an open dropdown, so only a change in the list, a name or the
    // selection may rebuild it.
    const signature = entitySignature(current, entities, this._hass);
    if (signature === this._entitySignature) return;
    this._entitySignature = signature;
    select.innerHTML = "";
    for (const entity of entities) {
      const option = document.createElement("option");
      option.value = entity;
      option.textContent = entityOptionLabel(entity, this._hass);
      select.append(option);
    }
    if (current && !entities.includes(current)) {
      const option = document.createElement("option");
      option.value = current;
      option.textContent = current;
      select.append(option);
    }
    select.value = current;
  }

  _render() {
    if (!this._config) return;
    this._renderEntities();
    const set = (name, value) => {
      const field = this.shadowRoot.querySelector(`[name=${name}]`);
      if (field) field.value = value;
    };
    set("entity", this._config.entity || "");
    set("title", this._config.title || "");
    set("palette", this._config.palette || "solar");
    set("brightness", this._config.brightness || "linear");
    set("crop", this._config.crop || "auto");
    set("labels", LABEL_MODES.includes(this._config.labels) ? this._config.labels : "auto");
    set(
      "readings",
      READING_MODES.includes(this._config.readings)
        ? this._config.readings
        : "both"
    );
    for (const name of [
      "show_sun",
      "show_solstice",
      "show_legend",
      "show_stats",
    ]) {
      const field = this.shadowRoot.querySelector(`[name=${name}]`);
      if (field) field.checked = this._config[name] !== false;
    }
  }

  _changed() {
    const read = (name) =>
      this.shadowRoot.querySelector(`[name=${name}]`)?.value;
    const checked = (name) =>
      this.shadowRoot.querySelector(`[name=${name}]`)?.checked;
    const config = {
      ...this._config,
      entity: read("entity"),
      title: read("title") || undefined,
      palette: read("palette"),
      brightness: read("brightness"),
      crop: read("crop"),
      labels: read("labels"),
      readings: read("readings"),
      show_sun: checked("show_sun"),
      show_solstice: checked("show_solstice"),
      show_legend: checked("show_legend"),
      show_stats: checked("show_stats"),
    };
    this._config = config;
    this.dispatchEvent(
      new CustomEvent("config-changed", {
        detail: { config },
        bubbles: true,
        composed: true,
      })
    );
  }
}


class SpotOfShadeDuoCardEditor extends HTMLElementBase {
  constructor() {
    super();
    this._hass = null;
    this._config = null;
    this._lang = "en";
    this._signature = null;
    this.attachShadow({ mode: "open" });
    this.shadowRoot.innerHTML = this._template("en");
    this.shadowRoot.addEventListener("change", () => this._changed());
  }

  _template(lang) {
    const e = STRINGS[lang].editor;
    const p = STRINGS[lang].duoEditor;
    return `
      <style>
        .row { display: flex; flex-direction: column; gap: 4px; margin: 8px 0; }
        label { font-size: .8rem; color: var(--secondary-text-color, #888); }
        select, input[type=text] { padding: 6px; border-radius: 4px;
          border: 1px solid var(--divider-color, #ccc);
          background: var(--card-background-color, #fff); color: inherit; }
        .checks { display: flex; flex-wrap: wrap; gap: 12px; margin-top: 8px; }
        .checks label { display: flex; gap: 4px; align-items: center; color: inherit; }
      </style>
      <div class="row"><label>${p.entity}</label>
        <select name="entity"></select></div>
      <div class="row"><label>${p.entitySecond}</label>
        <select name="entity_second"></select></div>
      <div class="row"><label>${e.title}</label>
        <input type="text" name="title"></div>
      <div class="row"><label>${p.label}</label>
        <input type="text" name="label"></div>
      <div class="row"><label>${p.labelSecond}</label>
        <input type="text" name="label_second"></div>
      <div class="row"><label>${p.colors}</label>
        <select name="colors">
          <option value="teal-amber">${p.colorTealAmber}</option>
          <option value="blue-orange">${p.colorBlueOrange}</option>
          <option value="green-magenta">${p.colorGreenMagenta}</option>
        </select></div>
      <div class="row"><label>${p.scale}</label>
        <select name="scale">
          <option value="channel">${p.scaleChannel}</option>
          <option value="shared">${p.scaleShared}</option>
        </select></div>
      <div class="row"><label>${e.brightness}</label>
        <select name="brightness"><option value="linear">${e.linear}</option>
          <option value="sqrt">${e.sqrt}</option></select></div>
      <div class="row"><label>${e.crop}</label>
        <select name="crop"><option value="auto">${p.cropAuto}</option>
          <option value="full">${e.full}</option></select></div>
      <div class="row"><label>${e.labels}</label>
        <select name="labels"><option value="auto">${p.labelsAuto}</option>
          <option value="none">${e.none}</option>
          <option value="degrees">${e.degrees}</option>
          <option value="bearings">${e.bearings}</option></select></div>
      <div class="row"><label>${e.readings}</label>
        <select name="readings"><option value="none">${e.readingsNone}</option>
          <option value="latest">${e.readingsLatest}</option>
          <option value="max">${e.readingsMax}</option>
          <option value="both">${e.readingsBoth}</option></select></div>
      <div class="checks">
        <label><input type="checkbox" name="show_sun"> ${e.showSun}</label>
        <label><input type="checkbox" name="show_solstice">
          ${e.showSolstice}</label>
        <label><input type="checkbox" name="show_legend"> ${e.showLegend}</label>
        <label><input type="checkbox" name="show_stats"> ${e.showStats}</label>
      </div>`;
  }

  set hass(hass) {
    this._hass = hass;
    const lang = uiLanguage(hass);
    if (lang !== this._lang) {
      this._lang = lang;
      this.shadowRoot.innerHTML = this._template(lang);
      this._signature = null;
      this._render();
    }
    this._renderEntities();
  }

  setConfig(config) {
    this._config = config;
    this._render();
  }

  _renderEntities() {
    const entities = statusEntities(this._hass);
    const currents = [
      this._config?.entity || "",
      this._config?.entity_second || "",
    ];
    const signature = [
      ...currents,
      ...entities,
      ...entities.map((entity) => entityOptionLabel(entity, this._hass)),
    ].join("\u0000");
    if (signature === this._signature) return;
    this._signature = signature;
    for (const [name, current] of [
      ["entity", currents[0]],
      ["entity_second", currents[1]],
    ]) {
      const select = this.shadowRoot.querySelector(`select[name=${name}]`);
      if (!select) continue;
      select.innerHTML = "";
      for (const entity of entities) {
        const option = document.createElement("option");
        option.value = entity;
        option.textContent = entityOptionLabel(entity, this._hass);
        select.append(option);
      }
      if (current && !entities.includes(current)) {
        const option = document.createElement("option");
        option.value = current;
        option.textContent = current;
        select.append(option);
      }
      select.value = current;
    }
  }

  _render() {
    if (!this._config) return;
    this._renderEntities();
    const set = (name, value) => {
      const field = this.shadowRoot.querySelector(`[name=${name}]`);
      if (field) field.value = value;
    };
    set("entity", this._config.entity || "");
    set("entity_second", this._config.entity_second || "");
    set("title", this._config.title || "");
    set("label", this._config.label || "");
    set("label_second", this._config.label_second || "");
    set(
      "colors",
      DUO_COLORS[this._config.colors] ? this._config.colors : "teal-amber"
    );
    set(
      "scale",
      DUO_SCALES.includes(this._config.scale) ? this._config.scale : "channel"
    );
    set(
      "brightness",
      this._config.brightness === "sqrt" ? "sqrt" : "linear"
    );
    set("crop", this._config.crop === "full" ? "full" : "auto");
    set(
      "labels",
      LABEL_MODES.includes(this._config.labels) ? this._config.labels : "auto"
    );
    set(
      "readings",
      READING_MODES.includes(this._config.readings)
        ? this._config.readings
        : "both"
    );
    for (const name of ["show_sun", "show_solstice", "show_legend", "show_stats"]) {
      const field = this.shadowRoot.querySelector(`[name=${name}]`);
      if (field) field.checked = this._config[name] !== false;
    }
  }

  _changed() {
    const read = (name) =>
      this.shadowRoot.querySelector(`[name=${name}]`)?.value;
    const checked = (name) =>
      this.shadowRoot.querySelector(`[name=${name}]`)?.checked;
    const config = {
      ...this._config,
      entity: read("entity"),
      entity_second: read("entity_second"),
      title: read("title") || undefined,
      label: read("label") || undefined,
      label_second: read("label_second") || undefined,
      colors: read("colors"),
      scale: read("scale"),
      brightness: read("brightness"),
      crop: read("crop"),
      labels: read("labels"),
      readings: read("readings"),
      show_sun: checked("show_sun"),
      show_solstice: checked("show_solstice"),
      show_legend: checked("show_legend"),
      show_stats: checked("show_stats"),
    };
    this._config = config;
    this.dispatchEvent(
      new CustomEvent("config-changed", {
        detail: { config },
        bubbles: true,
        composed: true,
      })
    );
  }
}

class SpotOfShadeTrioCardEditor extends HTMLElementBase {
  constructor() {
    super();
    this._hass = null;
    this._config = null;
    this._lang = "en";
    this._signature = null;
    this.attachShadow({ mode: "open" });
    this.shadowRoot.innerHTML = this._template("en");
    this.shadowRoot.addEventListener("change", () => this._changed());
  }

  _template(lang) {
    const e = STRINGS[lang].editor;
    const p = STRINGS[lang].trioEditor;
    return `
      <style>
        .row { display: flex; flex-direction: column; gap: 4px; margin: 8px 0; }
        label { font-size: .8rem; color: var(--secondary-text-color, #888); }
        select, input[type=text] { padding: 6px; border-radius: 4px;
          border: 1px solid var(--divider-color, #ccc);
          background: var(--card-background-color, #fff); color: inherit; }
        .checks { display: flex; flex-wrap: wrap; gap: 12px; margin-top: 8px; }
        .checks label { display: flex; gap: 4px; align-items: center; color: inherit; }
        .lab-note { display: flex; align-items: flex-start; gap: 8px;
          padding: 8px 10px; border: 1px solid var(--divider-color, #d7dbe0);
          border-radius: 8px; background: var(--secondary-background-color, #f7f8fa);
          font-size: .82rem; line-height: 1.35; margin: 4px 0 10px; }
        .lab-pill { display: inline-flex; align-items: center; gap: 4px; flex: none;
          padding: 1px 7px 2px; border-radius: 999px;
          border: 1px solid #b7791f;
          border: 1px solid color-mix(in srgb, var(--warning-color, #ffa600) 62%, var(--primary-text-color, #212121));
          color: var(--primary-text-color, #212121);
          background: rgba(183,121,31,.18);
          background: color-mix(in srgb, color-mix(in srgb, var(--warning-color, #ffa600) 62%, var(--primary-text-color, #212121)) 18%, var(--card-background-color, #fff));
          font-size: .68rem; font-weight: 700; letter-spacing: .03em; line-height: 1.35; }
        .lab-pill svg { width: 10px; height: 10px; display: block;
          color: #b7791f;
          color: color-mix(in srgb, var(--warning-color, #ffa600) 62%, var(--primary-text-color, #212121)); }
        .note-text { padding-top: 1px; }
      </style>
      <div class="lab-note">
        <span class="lab-pill"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 3h6M10 3v6l-5 9a1.5 1.5 0 0 0 1.3 2.2h11.4A1.5 1.5 0 0 0 19 18l-5-9V3"/><path d="M8 15h8"/></svg>${p.lab}</span>
        <span class="note-text">${p.note}</span>
      </div>
      <div class="row"><label>${p.entity}</label>
        <select name="entity"></select></div>
      <div class="row"><label>${p.entitySecond}</label>
        <select name="entity_second"></select></div>
      <div class="row"><label>${p.entityThird}</label>
        <select name="entity_third"></select></div>
      <div class="row"><label>${e.title}</label>
        <input type="text" name="title"></div>
      <div class="row"><label>${p.label}</label>
        <input type="text" name="label"></div>
      <div class="row"><label>${p.labelSecond}</label>
        <input type="text" name="label_second"></div>
      <div class="row"><label>${p.labelThird}</label>
        <input type="text" name="label_third"></div>
      <div class="row"><label>${e.brightness}</label>
        <select name="brightness"><option value="linear">${e.linear}</option>
          <option value="sqrt">${e.sqrt}</option></select></div>
      <div class="row"><label>${e.crop}</label>
        <select name="crop"><option value="auto">${p.cropAuto}</option>
          <option value="full">${e.full}</option></select></div>
      <div class="row"><label>${e.labels}</label>
        <select name="labels"><option value="auto">${p.labelsAuto}</option>
          <option value="none">${e.none}</option>
          <option value="degrees">${e.degrees}</option>
          <option value="bearings">${e.bearings}</option></select></div>
      <div class="row"><label>${e.readings}</label>
        <select name="readings"><option value="none">${e.readingsNone}</option>
          <option value="latest">${e.readingsLatest}</option>
          <option value="max">${e.readingsMax}</option>
          <option value="both">${e.readingsBoth}</option></select></div>
      <div class="checks">
        <label><input type="checkbox" name="show_sun"> ${e.showSun}</label>
        <label><input type="checkbox" name="show_solstice">
          ${e.showSolstice}</label>
        <label><input type="checkbox" name="show_legend"> ${e.showLegend}</label>
        <label><input type="checkbox" name="show_stats"> ${e.showStats}</label>
      </div>`;
  }

  set hass(hass) {
    this._hass = hass;
    const lang = uiLanguage(hass);
    if (lang !== this._lang) {
      this._lang = lang;
      this.shadowRoot.innerHTML = this._template(lang);
      this._signature = null;
      this._render();
    }
    this._renderEntities();
  }

  setConfig(config) {
    this._config = config;
    this._render();
  }

  _renderEntities() {
    const entities = statusEntities(this._hass);
    const currents = [
      this._config?.entity || "",
      this._config?.entity_second || "",
      this._config?.entity_third || "",
    ];
    const signature = [
      ...currents,
      ...entities,
      ...entities.map((entity) => entityOptionLabel(entity, this._hass)),
    ].join("\u0000");
    if (signature === this._signature) return;
    this._signature = signature;
    for (const [name, current] of [
      ["entity", currents[0]],
      ["entity_second", currents[1]],
      ["entity_third", currents[2]],
    ]) {
      const select = this.shadowRoot.querySelector(`select[name=${name}]`);
      if (!select) continue;
      select.innerHTML = "";
      for (const entity of entities) {
        const option = document.createElement("option");
        option.value = entity;
        option.textContent = entityOptionLabel(entity, this._hass);
        select.append(option);
      }
      if (current && !entities.includes(current)) {
        const option = document.createElement("option");
        option.value = current;
        option.textContent = current;
        select.append(option);
      }
      select.value = current;
    }
  }

  _render() {
    if (!this._config) return;
    this._renderEntities();
    const set = (name, value) => {
      const field = this.shadowRoot.querySelector(`[name=${name}]`);
      if (field) field.value = value;
    };
    set("entity", this._config.entity || "");
    set("entity_second", this._config.entity_second || "");
    set("entity_third", this._config.entity_third || "");
    set("title", this._config.title || "");
    set("label", this._config.label || "");
    set("label_second", this._config.label_second || "");
    set("label_third", this._config.label_third || "");
    set(
      "brightness",
      this._config.brightness === "sqrt" ? "sqrt" : "linear"
    );
    set("crop", this._config.crop === "full" ? "full" : "auto");
    set(
      "labels",
      LABEL_MODES.includes(this._config.labels) ? this._config.labels : "auto"
    );
    set(
      "readings",
      READING_MODES.includes(this._config.readings)
        ? this._config.readings
        : "both"
    );
    for (const name of ["show_sun", "show_solstice", "show_legend"]) {
      const field = this.shadowRoot.querySelector(`[name=${name}]`);
      if (field) field.checked = this._config[name] !== false;
    }
    const stats = this.shadowRoot.querySelector("[name=show_stats]");
    if (stats) stats.checked = this._config.show_stats === true;
  }

  _changed() {
    const read = (name) =>
      this.shadowRoot.querySelector(`[name=${name}]`)?.value;
    const checked = (name) =>
      this.shadowRoot.querySelector(`[name=${name}]`)?.checked;
    const config = {
      ...this._config,
      entity: read("entity"),
      entity_second: read("entity_second"),
      entity_third: read("entity_third"),
      title: read("title") || undefined,
      label: read("label") || undefined,
      label_second: read("label_second") || undefined,
      label_third: read("label_third") || undefined,
      brightness: read("brightness"),
      crop: read("crop"),
      labels: read("labels"),
      readings: read("readings"),
      show_sun: checked("show_sun"),
      show_solstice: checked("show_solstice"),
      show_legend: checked("show_legend"),
      show_stats: checked("show_stats"),
    };
    this._config = config;
    this.dispatchEvent(
      new CustomEvent("config-changed", {
        detail: { config },
        bubbles: true,
        composed: true,
      })
    );
  }
}

if (typeof customElements !== "undefined") {
  customElements.define("spot-of-shade-card", SpotOfShadeCard);
  customElements.define("spot-of-shade-card-editor", SpotOfShadeCardEditor);
  customElements.define("spot-of-shade-duo-card", SpotOfShadeDuoCard);
  customElements.define(
    "spot-of-shade-duo-card-editor",
    SpotOfShadeDuoCardEditor
  );
  customElements.define("spot-of-shade-trio-card", SpotOfShadeTrioCard);
  customElements.define(
    "spot-of-shade-trio-card-editor",
    SpotOfShadeTrioCardEditor
  );

  globalThis.customCards = globalThis.customCards || [];
  globalThis.customCards.push({
    type: "spot-of-shade-card",
    name: "Spot of Shade",
    description: STRINGS.en.description,
    preview: true,
  });
  globalThis.customCards.push({
    type: "spot-of-shade-duo-card",
    name: "Spot of Shade Duo",
    description: STRINGS.en.duoDescription,
    preview: true,
  });
  globalThis.customCards.push({
    type: "spot-of-shade-trio-card",
    name: "Spot of Shade Trio",
    description: STRINGS.en.trioDescription,
    preview: true,
  });

  console.info(
    `%c SPOT-OF-SHADE-CARD %c ${CARD_VERSION} `,
    "color: #fff; background: #596f80; font-weight: 700;",
    "color: #596f80; background: #fff; font-weight: 700;"
  );
}

export {
  agoParts,
  apiVersionState,
  azimuthLabel,
  azimuthLabels,
  azimuthX,
  BEARINGS,
  BRIGHTNESS_MODES,
  brightnessOf,
  buildLut,
  cardConfig,
  cellAt,
  cellReading,
  cellRgb,
  channelLabels,
  channelTooltipText,
  CROP_MODES,
  decodeChannels,
  decodeValues,
  DUO_COLORS,
  duoCellRgb,
  duoGridMismatchText,
  duoMissingMessage,
  elevationY,
  entityOptionLabel,
  entitySignature,
  errorText,
  gridAlignment,
  gridAlignmentMany,
  imageTokenChanged,
  LABEL_MODES,
  labelsMode,
  latestMarkerTitle,
  latestReadingText,
  maxReadingText,
  DUO_SCALES,
  nextImageTokens,
  PALETTES,
  paletteGradient,
  paletteStops,
  plotCell,
  READING_MODES,
  readingFromState,
  relativeLuminance,
  retryDelay,
  roundDegrees,
  contrastRatio,
  scaleReference,
  singleTooltipText,
  sourceAge,
  SpotOfShadeCard,
  SpotOfShadeCardEditor,
  SpotOfShadeDuoCard,
  SpotOfShadeDuoCardEditor,
  SpotOfShadeTrioCard,
  SpotOfShadeTrioCardEditor,
  statusEntities,
  STRINGS,
  SUN_MARKER,
  sunBatchOrFallback,
  sunMarkerTone,
  sunTickSeconds,
  TRIO_COLORS,
  trioCellRgb,
  trioGridMismatchText,
  trioMissingMessage,
  duoColor,
  duoGradient,
  duoReferences,
  trioColor,
  trioReferences,
  uiLanguage,
  viewSpan,
  windowFor,
};
