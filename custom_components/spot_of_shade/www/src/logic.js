// Pure helpers shared by the cards and editors.

import {
  API_VERSION,
  READING_MAX_AGE,
  READING_MODES,
  LABEL_MODES,
  BRIGHTNESS_MODES,
  CROP_MODES,
  PALETTES,
  DUO_COLORS,
  DUO_SCALES,
  TRIO_COLORS,
  SUN_MARKER,
} from "./constants.js";

// Pure helpers: no DOM, no `this`, so `tests/js` can exercise them with deno.
// Everything that paints or listens stays on the element and is checked in a
// browser instead.

export function brightnessOf(share, mode) {
  return mode === "sqrt" ? Math.sqrt(share) : share;
}

export function linearChannel(value) {
  const channel = value / 255;
  return channel <= 0.04045
    ? channel / 12.92
    : Math.pow((channel + 0.055) / 1.055, 2.4);
}

/** WCAG relative luminance of an sRGB triple with channels in 0..255. */
export function relativeLuminance(rgb) {
  return (
    0.2126 * linearChannel(rgb[0]) +
    0.7152 * linearChannel(rgb[1]) +
    0.0722 * linearChannel(rgb[2])
  );
}

export function contrastRatio(first, second) {
  const brighter = Math.max(first, second);
  const darker = Math.min(first, second);
  return (brighter + 0.05) / (darker + 0.05);
}

export const SUN_MARKER_LUMINANCE = {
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
export function sunMarkerScore(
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
export function sunMarkerTone(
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
export function roundDegrees(value) {
  return value >= 0 ? Math.floor(value + 0.5) : Math.ceil(value - 0.5);
}

/**
 * Seconds between sun marker updates so it moves about one pixel per step.
 * Clamped to one to five minutes; degrades to one minute without a plot.
 */
export function sunTickSeconds(pixelsPerDegree, degreesPerMinute = 0.3) {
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

export function cellAt(grid, azimuth, elevation) {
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

export function cellReading(values, index) {
  const maximum = values.maxima[index];
  const count = values.counts[index];
  if (maximum === values.sentinel || !count) return null;
  return { watt: maximum, count };
}

export function duoColor(shareFirst, shareSecond, colors, brightnessMode) {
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

export function duoReferences(data, crop, scale) {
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

export function trioReferences(data, crop) {
  if (!data) return [-1, -1, -1];
  const full = crop === "full";
  const channels = data.channels || [];
  return [0, 1, 2].map((index) => {
    const channel = channels[index];
    if (!channel) return -1;
    return full ? channel.reference : channel.window_reference;
  });
}

export function trioColor(shares, brightnessMode, colors = TRIO_COLORS) {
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

export function duoGradient(color, brightnessMode, steps = 12) {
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

export function gridAlignmentMany(grids) {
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

export function gridAlignment(first, second) {
  return gridAlignmentMany([first, second]);
}

export function azimuthLabel(labels, bearings, azimuth) {
  const value = ((azimuth % 360) + 360) % 360;
  if (labels === "bearings") {
    return bearings[Math.round(value / 45) % 8];
  }
  const rounded = ((roundDegrees(value) % 360) + 360) % 360;
  return `${rounded}°`;
}

export function azimuthLabels({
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

export function readingFromState(state, age) {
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

export function labelsMode(config, data) {
  return config.labels === "auto" ? data?.labels ?? "none" : config.labels;
}

export function apiVersionState(version) {
  if (!Number.isFinite(version) || version < API_VERSION) return "old";
  if (version > API_VERSION) return "new";
  return "ok";
}

/** Console warning for a card API mismatch, or null when the versions agree. */
export function apiMismatchWarning(state, supported, received) {
  if (state !== "old" && state !== "new") return null;
  const integration =
    Number.isFinite(received) ? `API ${received}` : "no valid API version";
  if (state === "old") {
    return (
      `Spot of Shade card: integration reports ${integration}, ` +
      `card requires API ${supported}. Update the integration.`
    );
  }
  return (
    `Spot of Shade card: card script supports API ${supported}, ` +
    `integration reports ${integration}. ` +
    "Hard-reload the page to load the current card script."
  );
}

export function sourceAge(reported, now = Date.now()) {
  if (!reported) return null;
  const at = Date.parse(reported);
  if (!Number.isFinite(at)) return null;
  return Math.max(0, (now - at) / 1000);
}

export function entityOptionLabel(entity, hass) {
  const entry = hass?.entities?.[entity];
  const device = entry?.device_id ? hass?.devices?.[entry.device_id] : null;
  const deviceName = device?.name_by_user?.trim() || device?.name?.trim();
  if (deviceName) return deviceName;
  const friendly = hass?.states?.[entity]?.attributes?.friendly_name?.trim();
  return friendly || entity;
}

export function entitySignature(current, entities, hass) {
  const names = entities.map((entity) => entityOptionLabel(entity, hass));
  return [current || "", ...entities, ...names].join("\u0000");
}

export function cardConfig(raw, kind) {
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

export function statusEntities(hass) {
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

export function agoParts(seconds) {
  if (seconds < 5400) {
    return [-Math.max(1, Math.round(seconds / 60)), "minute"];
  }
  if (seconds < 172800) {
    return [-Math.round(seconds / 3600), "hour"];
  }
  return [-Math.round(seconds / 86400), "day"];
}

export function latestReadingText(reading, limit, formatter, s, ago) {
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

export function maxReadingText(cell, formatter, s) {
  if (cell === null) return { text: `${s.maxHere} –`, value: null, title: null };
  const value = `${formatter.format(cell.watt)} W`;
  return {
    text: `${s.maxHere} ${value}`,
    value,
    title: s.maxTitle(value, s.samples(formatter.format(cell.count))),
  };
}

export function latestMarkerTitle(value, ago, s) {
  return ago === null ? `${s.latest} ${value}` : s.nowTitle(value, ago);
}

export function duoGridMismatchText(config, hass, s) {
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

export function trioGridMismatchText(config, hass, s) {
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

export function errorText(error, s, card = "single", gridMismatch = null) {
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

export function channelLabels(config, channels, keys) {
  const list = channels || [];
  return keys.map((key, index) => {
    const value = config?.[key];
    const text = typeof value === "string" ? value.trim() : "";
    return text || list[index]?.title || "";
  });
}

export function retryDelay(attempt) {
  return Math.min(60_000, 5_000 * attempt);
}

export async function sunBatchOrFallback(callWS, entryIds) {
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

export function nextImageTokens(entities, states, lastTokens) {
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

export function imageTokenChanged(token, last) {
  return Boolean(token && token !== last);
}

export function duoMissingMessage(config, hass, s) {
  const first = hass?.states?.[config.entity]?.attributes?.entry_id;
  if (!first) return s.noMarker(config.entity);
  if (!config.entity_second) return s.chooseSecond;
  return s.noMarker(config.entity_second);
}

export function trioMissingMessage(config, hass, s) {
  const id = (entity) => hass?.states?.[entity]?.attributes?.entry_id;
  const first = id(config.entity);
  const second = id(config.entity_second);
  if (!first) return s.noMarker(config.entity);
  if (!config.entity_second) return s.chooseSecond;
  if (!second) return s.noMarker(config.entity_second);
  if (!config.entity_third) return s.chooseThird;
  return s.noMarker(config.entity_third);
}

export function windowFor(config, data) {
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

export function viewSpan(view) {
  return ((view.azimuth_max - view.azimuth_min + 360) % 360) || 360;
}

export function scaleReference(config, data) {
  if (!data) return -1;
  if (config?.crop === "full" || data.window_reference < 0) {
    return data.reference;
  }
  return data.window_reference;
}

export function elevationY(elevation, y0, height, view) {
  const span = view.elevation_max - view.elevation_min || 1;
  return y0 + ((view.elevation_max - elevation) / span) * height;
}

export function azimuthX(azimuth, x0, width, view) {
  const span = viewSpan(view);
  const delta = (azimuth - view.azimuth_min + 360) % 360;
  if (span < 360 && delta > span) return null;
  return x0 + (delta / span) * width;
}

export function plotCell(plot, grid, px, py) {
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

export function singleTooltipText(reading, cell, formatter, s) {
  if (reading === null) return s.noMeasurement;
  return `${formatter.format(reading.watt)} W · ` +
    `${s.samples(formatter.format(reading.count))} · ` +
    `${cell.azimuth}° / ${cell.elevation}°`;
}

export function channelTooltipText(readings, labels, cell, formatter, s) {
  const lines = readings.map((reading, index) =>
    reading === null
      ? `${labels[index]}: ${s.noMeasurement}`
      : `${labels[index]}: ${formatter.format(reading.watt)} W · ` +
        s.samples(formatter.format(reading.count))
  );
  lines.push(`${cell.azimuth}° / ${cell.elevation}°`);
  return lines.join("\n");
}

export function paletteStops(name) {
  return PALETTES[name] || PALETTES.solar;
}

export function paletteGradient(stops, brightnessMode, steps = 12) {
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

export function buildLut(stops) {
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

export function cellRgb(lut, values, index, reference, brightnessMode) {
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

export function duoCellRgb(colors, first, second, references, index, brightnessMode) {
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

export function trioCellRgb(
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
