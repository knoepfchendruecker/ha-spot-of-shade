// Card constants and palettes.

export const CARD_VERSION = "0.1.1";
export const API_VERSION = 4;
/** a "latest" reading older than this no longer claims to be current */
export const READING_MAX_AGE = 30 * 60;
export const READING_MODES = ["none", "latest", "max", "both"];
export const LABEL_MODES = ["auto", "none", "degrees", "bearings"];
export const BRIGHTNESS_MODES = ["linear", "sqrt"];
export const CROP_MODES = ["auto", "full"];

export const PALETTES = {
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

export const DUO_COLORS = {
  "teal-amber": [[0, 179, 134], [255, 122, 26]],
  "blue-orange": [[40, 110, 255], [255, 140, 0]],
  "green-magenta": [[0, 190, 90], [215, 45, 190]],
};
export const DUO_SCALES = ["channel", "shared"];
export const TRIO_COLORS = [[0, 158, 115], [0, 114, 178], [213, 94, 0]];

// The sun marker is an open ring so the measured cell stays visible beneath
// it. Above the horizon it is larger and heavier than below the horizon; both
// pick a warm tone that contrasts with the weakest part of the ring's own
// background band.
export const SUN_MARKER = {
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

export const BEARINGS = {
  de: ["N", "NO", "O", "SO", "S", "SW", "W", "NW"],
  en: ["N", "NE", "E", "SE", "S", "SW", "W", "NW"],
};
