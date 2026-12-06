/**
 * Spot of Shade — an interactive heatmap card.
 *
 * One entry per card. The card reads the stored arrays through the
 * integration's WebSocket API and draws them on a canvas; the PNG stays the
 * picture for notifications, the app and the watch.
 */

const CARD_VERSION = "0.1.0";
const API_VERSION = 1;
const SENTINEL = 0xffffffff;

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

const BEARINGS = {
  de: ["N", "NO", "O", "SO", "S", "SW", "W", "NW"],
  en: ["N", "NE", "E", "SE", "S", "SW", "W", "NW"],
};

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
  .legend { display: flex; align-items: center; gap: 8px; font-size: 0.72rem;
            color: var(--secondary-text-color, #888); }
  .bar { flex: 1; height: 8px; border-radius: 4px; }
  .msg { color: var(--secondary-text-color, #888); font-size: 0.85rem; padding: 10px 0; }
  .msg.error { color: var(--error-color, #c62828); }
`;

/* ------------------------------------------------------------------ card -- */

class SpotOfShadeCard extends HTMLElement {
  static getConfigElement() {
    return document.createElement("spot-of-shade-card-editor");
  }

  static getStubConfig(hass) {
    const entity = _statusEntities(hass)[0];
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

    this.attachShadow({ mode: "open" }).innerHTML = `
      <style>${HELPERS}</style>
      <div class="card">
        <div class="head"><div class="title"></div><div class="stats"></div></div>
        <div class="drawing">
          <canvas role="img"></canvas>
          <div class="tip" hidden></div>
        </div>
        <div class="legend" hidden><span class="lo">0</span><div class="bar"></div><span class="hi"></span></div>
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
    this._msg = this.shadowRoot.querySelector(".msg");

    this._canvas.addEventListener("pointermove", (event) => {
      if (event.pointerType !== "touch" && !this._pinned) this._showTip(event);
    });
    this._canvas.addEventListener("pointerleave", () => {
      if (!this._pinned) this._tip.hidden = true;
    });
    this._canvas.addEventListener("pointerdown", (event) => {
      this._pinned = true;
      this._showTip(event);
    });
    this._resize = new ResizeObserver(() => this._draw());
    this._resize.observe(this._canvas);
    this._onVisibility = () => {
      if (document.visibilityState === "visible") this._sunTick();
    };
    document.addEventListener("visibilitychange", this._onVisibility);
  }

  disconnectedCallback() {
    this._stopTimers();
    this._resize.disconnect();
    document.removeEventListener("visibilitychange", this._onVisibility);
  }

  setConfig(config) {
    if (!config || typeof config.entity !== "string" || !config.entity) {
      throw new Error("Spot of Shade: 'entity' must be a status sensor");
    }
    this._config = {
      palette: "solar",
      scale: "sqrt",
      crop: "auto",
      labels: "auto",
      show_sun: true,
      show_solstice: true,
      show_legend: true,
      show_stats: true,
      ...config,
    };
    if (!PALETTES[this._config.palette]) this._config.palette = "solar";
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

  _start() {
    if (!this._hass || !this._config) return;
    const entryId = this._resolveEntry();
    if (!entryId) {
      this._showMessage(
        `Die Entität ${this._config.entity} trägt keine Spot-of-Shade-Kennung.`,
        true
      );
      return;
    }
    if (entryId === this._entryId && this._data) {
      this._updateChrome();
      this._draw();
      return;
    }
    this._entryId = entryId;
    this._data = null;
    this._values = null;
    this._sun = null;
    this._error = null;
    this._load();
  }

  _resolveEntry() {
    const state = this._hass?.states?.[this._config.entity];
    return state?.attributes?.entry_id || this._config.entry || null;
  }

  async _load(quiet = false) {
    if (!this._entryId || !this._hass) return;
    const seq = ++this._fetchSeq;
    if (!quiet) this._showMessage("Lade Heatmap …");
    try {
      const data = await this._hass.callWS({
        type: "spot_of_shade/heatmap",
        entry_id: this._entryId,
      });
      if (seq !== this._fetchSeq) return;
      if (!data || !data.api_version || data.api_version < API_VERSION) {
        this._showMessage(
          "Die Integration ist zu alt für diese Karte (Karten-API ≥ 1 nötig).",
          true
        );
        return;
      }
      this._data = data;
      this._imageEntity = data.image_entity;
      this._lastToken = this._imageEntity
        ? this._hass.states[this._imageEntity]?.state
        : null;
      this._values = await this._decode(data);
      if (seq !== this._fetchSeq) return;
      this._error = null;
      this._hideMessage();
      this._updateChrome();
      this._draw();
      this._startTimers();
      this._sunTick();
    } catch (err) {
      if (seq !== this._fetchSeq) return;
      this._showMessage(this._errorText(err), true);
    }
  }

  async _decode(data) {
    if (!("DecompressionStream" in globalThis)) {
      throw new Error("Dieser Browser kann die Kompression nicht entpacken.");
    }
    const raw = Uint8Array.from(atob(data.values.payload), (c) =>
      c.charCodeAt(0)
    );
    const stream = new Blob([raw]).stream().pipeThrough(
      new DecompressionStream("deflate")
    );
    const buffer = await new Response(stream).arrayBuffer();
    const cells = data.values.cells;
    return {
      maxima: new Uint32Array(buffer, 0, cells),
      counts: new Uint16Array(buffer, cells * 4, cells),
    };
  }

  _startTimers() {
    this._stopTimers();
    this._sunTimer = setInterval(() => this._sunTick(), 60_000);
    this._refreshTimer = setInterval(() => this._load(true), 300_000);
  }

  _stopTimers() {
    if (this._sunTimer) clearInterval(this._sunTimer);
    if (this._refreshTimer) clearInterval(this._refreshTimer);
    if (this._debounce) clearTimeout(this._debounce);
    this._sunTimer = null;
    this._refreshTimer = null;
    this._debounce = null;
  }

  _onHass() {
    if (!this._data) {
      if (!this._entryId) this._start();
      return;
    }
    if (!this._imageEntity) return;
    const token = this._hass.states[this._imageEntity]?.state;
    if (token && token !== this._lastToken) {
      this._lastToken = token;
      if (this._debounce) clearTimeout(this._debounce);
      this._debounce = setTimeout(() => this._load(true), 2000);
    }
  }

  async _sunTick() {
    if (!this._entryId || !this._hass) return;
    if (document.visibilityState !== "visible") return;
    try {
      const sun = await this._hass.callWS({
        type: "spot_of_shade/sun",
        entry_id: this._entryId,
      });
      this._sun = sun;
      this._draw();
    } catch {
      /* the path and the stored data remain usable without the marker */
    }
  }

  _updateChrome() {
    const data = this._data;
    if (!data) return;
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
      this._baseStats = `${cells} Zellen · ${samples} Messungen`;
      this._stats.textContent = this._baseStats;
    }
    const reference = data.window_reference >= 0
      ? data.window_reference
      : data.reference;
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
      `${data.title}: ${data.stats.filled_cells} belegte Zellen, ` +
        `${data.stats.samples} Messungen`
    );
  }

  _gradient(name) {
    const stops = PALETTES[name] || PALETTES.solar;
    const parts = stops.map((color, index) => {
      const at = Math.round((index / (stops.length - 1)) * 100);
      return `rgb(${color[0]},${color[1]},${color[2]}) ${at}%`;
    });
    return `linear-gradient(to right, ${parts.join(",")})`;
  }

  _lut(name) {
    if (this._luts[name]) return this._luts[name];
    const stops = PALETTES[name] || PALETTES.solar;
    const lut = new Uint8ClampedArray(256 * 3);
    for (let value = 0; value < 256; value += 1) {
      const t = value / 255;
      const scaled = t * (stops.length - 1);
      const index = Math.min(stops.length - 2, Math.floor(scaled));
      const fraction = scaled - index;
      for (let channel = 0; channel < 3; channel += 1) {
        lut[value * 3 + channel] = Math.round(
          stops[index][channel] * (1 - fraction) +
            stops[index + 1][channel] * fraction
        );
      }
    }
    this._luts[name] = lut;
    return lut;
  }

  _window() {
    const data = this._data;
    if (!data) return null;
    if (this._config.crop === "full") {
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

  _span(view) {
    return ((view.azimuth_max - view.azimuth_min + 360) % 360) || 360;
  }

  _draw() {
    const data = this._data;
    const values = this._values;
    if (!data || !values) return;
    const view = this._window();
    if (!view) return;

    const cssWidth = Math.max(260, Math.round(this.getBoundingClientRect().width - 24));
    const aspect = view.rows / view.columns;
    const cssHeight = Math.round(Math.min(620, Math.max(170, cssWidth * aspect + 40)));
    const dpr = globalThis.devicePixelRatio || 1;
    this._canvas.width = Math.round(cssWidth * dpr);
    this._canvas.height = Math.round(cssHeight * dpr);
    this._canvas.style.height = `${cssHeight}px`;

    const ctx = this._canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, cssWidth, cssHeight);

    const style = getComputedStyle(this);
    const muted = style.getPropertyValue("--secondary-text-color").trim() || "#888";
    const divider = style.getPropertyValue("--divider-color").trim() || "#ccc";
    const text = style.getPropertyValue("--primary-text-color").trim() || "#111";

    const left = 38;
    const bottom = 24;
    const top = 8;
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
    if (cell >= 6) this._paintGrid(ctx, x0, y0, cell, view, divider);
    this._paintEnvelope(ctx, x0, y0, plotW, plotH, view, muted);
    this._paintToday(ctx, x0, y0, plotW, plotH, view, text);
    this._paintHorizon(ctx, x0, y0, plotW, plotH, view, divider);
    this._paintZeroDots(ctx, x0, y0, cell, view, values);
    this._paintAxes(ctx, x0, y0, plotW, plotH, view, muted);
    this._paintNow(ctx, x0, y0, plotW, plotH, view);
    this._tooltipHidden();
  }

  _paintCells(ctx, x0, y0, cell, view, values) {
    const data = this._data;
    const grid = data.grid;
    const lut = this._lut(this._config.palette);
    const reference =
      this._config.crop === "full" || data.window_reference < 0
        ? data.reference
        : data.window_reference;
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
        const maximum = values.maxima[index];
        const count = values.counts[index];
        if (maximum === SENTINEL || count === 0) continue;
        if (maximum === 0) continue;
        const share = reference > 0 ? Math.min(1, maximum / reference) : 0;
        const t = this._config.scale === "linear" ? share : Math.sqrt(share);
        const slot = Math.min(255, Math.round(t * 255));
        const at = (row * view.columns + col) * 4;
        pixels[at] = lut[slot * 3];
        pixels[at + 1] = lut[slot * 3 + 1];
        pixels[at + 2] = lut[slot * 3 + 2];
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

  _paintZeroDots(ctx, x0, y0, cell, view, values) {
    const data = this._data;
    if (!data) return;
    const grid = data.grid;
    ctx.save();
    ctx.fillStyle = "rgba(143,179,201,.85)";
    for (let row = 0; row < view.rows; row += 1) {
      const storageRow = view.row0 + (view.rows - 1 - row);
      for (let col = 0; col < view.columns; col += 1) {
        const index =
          storageRow * grid.columns + view.column0 + col;
        if (values.maxima[index] === 0 && values.counts[index] > 0) {
          ctx.beginPath();
          ctx.arc(
            x0 + (col + 0.5) * cell,
            y0 + (row + 0.5) * cell,
            Math.max(1, Math.min(2.2, cell * 0.18)),
            0,
            Math.PI * 2
          );
          ctx.fill();
        }
      }
    }
    ctx.restore();
  }

  _elevationY(elevation, y0, height, view) {
    const span = view.elevation_max - view.elevation_min || 1;
    return y0 + ((view.elevation_max - elevation) / span) * height;
  }

  _azimuthX(azimuth, x0, width, view) {
    const span = this._span(view);
    const delta = (azimuth - view.azimuth_min + 360) % 360;
    if (span < 360 && delta > span) return null;
    return x0 + (delta / span) * width;
  }

  _paintHorizon(ctx, x0, y0, plotW, plotH, view, divider) {
    if (view.elevation_min > 0 || view.elevation_max < 0) return;
    const y = this._elevationY(0, y0, plotH, view);
    ctx.save();
    ctx.strokeStyle = divider;
    ctx.globalAlpha = 0.55;
    ctx.setLineDash([4, 5]);
    ctx.beginPath();
    ctx.moveTo(x0, y);
    ctx.lineTo(x0 + plotW, y);
    ctx.stroke();
    ctx.restore();
  }

  _paintEnvelope(ctx, x0, y0, plotW, plotH, view, muted) {
    if (!this._config.show_solstice) return;
    const paths = this._data.sun_paths;
    if (!paths) return;
    const june = paths.june;
    const december = paths.december;
    const bin = this._data.grid.bin_size;
    let segment = [];
    const flush = () => {
      if (segment.length < 2) {
        segment = [];
        return;
      }
      ctx.save();
      ctx.beginPath();
      segment.forEach((point, index) => {
        if (index === 0) ctx.moveTo(point.x, point.high);
        else ctx.lineTo(point.x, point.high);
      });
      [...segment].reverse().forEach((point) => ctx.lineTo(point.x, point.low));
      ctx.closePath();
      ctx.fillStyle = muted;
      ctx.globalAlpha = 0.1;
      ctx.fill();
      ctx.globalAlpha = 0.28;
      ctx.strokeStyle = muted;
      ctx.lineWidth = 0.7;
      ctx.stroke();
      ctx.restore();
      segment = [];
    };

    for (let col = 0; col < view.columns; col += 1) {
      const azimuth =
        (view.azimuth_min + (col + 0.5) * bin) % 360;
      const index = Math.round(azimuth) % 360;
      const high = Math.max(june[index] ?? -1, december[index] ?? -1);
      const low = Math.min(june[index] ?? 91, december[index] ?? 91);
      if (
        june[index] === null ||
        december[index] === null ||
        high <= low
      ) {
        flush();
        continue;
      }
      const x = x0 + (col + 0.5) * (plotW / view.columns);
      segment.push({
        x,
        high: this._elevationY(high, y0, plotH, view),
        low: this._elevationY(low, y0, plotH, view),
      });
    }
    flush();
  }

  _paintToday(ctx, x0, y0, plotW, plotH, view, text) {
    if (!this._config.show_sun) return;
    const today = this._data.sun_paths?.today;
    if (!today) return;
    ctx.save();
    ctx.beginPath();
    ctx.rect(x0, y0, plotW, plotH);
    ctx.clip();
    ctx.strokeStyle = text;
    ctx.globalAlpha = 0.5;
    ctx.lineWidth = 1.1;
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

  _paintNow(ctx, x0, y0, plotW, plotH, view) {
    if (!this._config.show_sun || !this._sun) return;
    const x = this._azimuthX(this._sun.azimuth, x0, plotW, view);
    if (x === null) {
      this._sunOutside = true;
      return;
    }
    const y = this._elevationY(this._sun.elevation, y0, plotH, view);
    if (y < y0 || y > y0 + plotH) return;
    ctx.save();
    ctx.beginPath();
    ctx.arc(x, y, this._sun.is_up ? 5 : 3.5, 0, Math.PI * 2);
    ctx.fillStyle = this._sun.is_up ? "#ffd35a" : "transparent";
    if (this._sun.is_up) ctx.fill();
    ctx.strokeStyle = "#ffd35a";
    ctx.lineWidth = 1.6;
    ctx.stroke();
    ctx.restore();
  }

  _paintAxes(ctx, x0, y0, plotW, plotH, view, muted) {
    const mode =
      this._config.labels === "auto"
        ? this._data.labels
        : this._config.labels;
    const german = (this._hass?.language || "en").startsWith("de");
    const labels = mode;
    ctx.save();
    ctx.fillStyle = muted;
    ctx.font = '11px "Segoe UI", system-ui, sans-serif';
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    const span = this._span(view);
    const step = span <= 60 ? 10 : span <= 120 ? 15 : 30;
    let previousX = -100;
    for (let azimuth = Math.ceil(view.azimuth_min / step) * step;
         azimuth <= view.azimuth_min + span; azimuth += step) {
      const x = this._azimuthX(azimuth % 360, x0, plotW, view);
      if (x === null || x - previousX < 24) continue;
      previousX = x;
      const value = ((azimuth % 360) + 360) % 360;
      let label = `${value}°`;
      if (labels === "bearings") {
        const names = BEARINGS[german ? "de" : "en"];
        label = names[Math.round(value / 45) % 8];
      } else if (labels === "none") {
        label = "";
      }
      if (label && labels !== "none") ctx.fillText(label, x, y0 + plotH + 8);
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

  _tooltipHidden() {
    this._tip.hidden = true;
  }

  _showTip(event) {
    if (!this._plot || !this._data || !this._values) return;
    const rect = this._canvas.getBoundingClientRect();
    const px = event.clientX - rect.left;
    const py = event.clientY - rect.top;
    const plot = this._plot;
    if (
      px < plot.x ||
      py < plot.y ||
      px >= plot.x + plot.w ||
      py >= plot.y + plot.h
    ) {
      this._tip.hidden = true;
      return;
    }
    const col = Math.min(plot.window.columns - 1, Math.floor((px - plot.x) / plot.cell));
    const displayRow = Math.min(plot.window.rows - 1, Math.floor((py - plot.y) / plot.cell));
    const storageRow =
      plot.window.row0 + (plot.window.rows - 1 - displayRow);
    const grid = this._data.grid;
    const index =
      storageRow * grid.columns + plot.window.column0 + col;
    const maximum = this._values.maxima[index];
    const count = this._values.counts[index];
    const language = this._hass?.locale?.language;
    const number = new Intl.NumberFormat(language);
    let body;
    if (maximum === SENTINEL || count === 0) {
      body = "keine Messung";
    } else {
      const azimuth =
        (grid.azimuth_min + (plot.window.column0 + col + 0.5) * grid.bin_size) %
        360;
      const elevation =
        grid.elevation_min + (storageRow + 0.5) * grid.bin_size;
      body =
        `${number.format(maximum)} W · ${number.format(count)} Messungen · ` +
        `${azimuth.toFixed(1)}° / ${elevation.toFixed(1)}°`;
    }
    this._tip.textContent = body;
    this._tip.hidden = false;
    const left = Math.min(
      rect.width - 8,
      Math.max(8, px)
    );
    const top = Math.max(this._tip.offsetHeight + 4, py);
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
    const code = error?.code || error?.message || String(error);
    if (code === "not_loaded") return "Der Eintrag ist entladen.";
    if (code === "not_found") return "Der Eintrag existiert nicht mehr.";
    if (code === "unauthorized") return "Keine Leseberechtigung für diesen Eintrag.";
    return `Die Heatmap konnte nicht geladen werden: ${code}`;
  }
}

/* --------------------------------------------------------------- editor -- */

class SpotOfShadeCardEditor extends HTMLElement {
  constructor() {
    super();
    this._hass = null;
    this._config = null;
    this.attachShadow({ mode: "open" }).innerHTML = `
      <style>
        .row { display: flex; flex-direction: column; gap: 4px; margin: 8px 0; }
        label { font-size: .8rem; color: var(--secondary-text-color, #888); }
        select, input[type=text] { padding: 6px; border-radius: 4px;
          border: 1px solid var(--divider-color, #ccc);
          background: var(--card-background-color, #fff); color: inherit; }
        .checks { display: flex; flex-wrap: wrap; gap: 12px; margin-top: 8px; }
        .checks label { display: flex; gap: 4px; align-items: center; color: inherit; }
      </style>
      <div class="row"><label>Status sensor</label><select name="entity"></select></div>
      <div class="row"><label>Title (optional)</label><input type="text" name="title"></div>
      <div class="row"><label>Palette</label>
        <select name="palette">
          <option value="solar">Solar</option><option value="magma">Magma</option>
          <option value="viridis">Viridis</option><option value="gray">Greyscale</option>
        </select></div>
      <div class="row"><label>Brightness</label>
        <select name="scale"><option value="sqrt">Square root</option>
          <option value="linear">Linear</option></select></div>
      <div class="row"><label>Crop</label>
        <select name="crop"><option value="auto">Follow the entry</option>
          <option value="full">Whole grid</option></select></div>
      <div class="row"><label>Azimuth labels</label>
        <select name="labels"><option value="auto">Entry setting</option>
          <option value="none">None</option><option value="degrees">Degrees</option>
          <option value="bearings">Compass</option></select></div>
      <div class="checks">
        <label><input type="checkbox" name="show_sun"> Sun path</label>
        <label><input type="checkbox" name="show_solstice"> Solstice band</label>
        <label><input type="checkbox" name="show_legend"> Legend</label>
        <label><input type="checkbox" name="show_stats"> Statistics</label>
      </div>`;
    this.shadowRoot.addEventListener("change", () => this._changed());
    this.shadowRoot.addEventListener("input", () => this._changed());
  }

  set hass(hass) {
    this._hass = hass;
    this._renderEntities();
  }

  setConfig(config) {
    this._config = config;
    this._render();
  }

  _renderEntities() {
    const select = this.shadowRoot.querySelector("select[name=entity]");
    const current = this._config?.entity || "";
    const entities = _statusEntities(this._hass);
    select.innerHTML = "";
    for (const entity of entities) {
      const option = document.createElement("option");
      option.value = entity;
      option.textContent =
        this._hass.states[entity]?.attributes?.friendly_name || entity;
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
    set("scale", this._config.scale || "sqrt");
    set("crop", this._config.crop || "auto");
    set("labels", this._config.labels || "auto");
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
      scale: read("scale"),
      crop: read("crop"),
      labels: read("labels"),
      show_sun: checked("show_sun"),
      show_solstice: checked("show_solstice"),
      show_legend: checked("show_legend"),
      show_stats: checked("show_stats"),
    };
    this.dispatchEvent(
      new CustomEvent("config-changed", {
        detail: { config },
        bubbles: true,
        composed: true,
      })
    );
  }
}

function _statusEntities(hass) {
  if (!hass?.entities) return [];
  return Object.entries(hass.entities)
    .filter(
      ([, entry]) =>
        entry.platform === "spot_of_shade" &&
        entry.translation_key === "status" &&
        !entry.disabled_by &&
        !entry.hidden_by
    )
    .map(([entity]) => entity)
    .sort();
}

customElements.define("spot-of-shade-card", SpotOfShadeCard);
customElements.define("spot-of-shade-card-editor", SpotOfShadeCardEditor);

globalThis.customCards = globalThis.customCards || [];
globalThis.customCards.push({
  type: "spot-of-shade-card",
  name: "Spot of Shade",
  description: "A PV heatmap over the sun's position, with sun path and hover.",
  preview: true,
});

console.info(
  `%c SPOT-OF-SHADE-CARD %c ${CARD_VERSION} `,
  "color: #fff; background: #596f80; font-weight: 700;",
  "color: #596f80; background: #fff; font-weight: 700;"
);
