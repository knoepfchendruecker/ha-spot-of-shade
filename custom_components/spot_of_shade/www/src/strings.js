// Card texts and language selection.

export const STRINGS = {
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
export function uiLanguage(hass) {
  const code = String(hass?.language || "en")
    .toLowerCase()
    .split(/[-_]/)[0];
  return Object.prototype.hasOwnProperty.call(STRINGS, code) ? code : "en";
}

export function strings(hass) {
  return STRINGS[uiLanguage(hass)];
}
