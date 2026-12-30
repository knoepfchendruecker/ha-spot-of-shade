// The single card and shared rendering base.

import {
  API_VERSION,
  READING_MODES,
  SUN_MARKER,
  BEARINGS,
} from "./constants.js";
import {
  uiLanguage,
  strings,
} from "./strings.js";
import {
  relativeLuminance,
  sunMarkerTone,
  sunTickSeconds,
  cellAt,
  cellReading,
  azimuthLabel,
  azimuthLabels,
  readingFromState,
  labelsMode,
  apiVersionState,
  apiMismatchWarning,
  sourceAge,
  cardConfig,
  statusEntities,
  agoParts,
  latestReadingText,
  maxReadingText,
  latestMarkerTitle,
  errorText,
  retryDelay,
  sunBatchOrFallback,
  imageTokenChanged,
  windowFor,
  viewSpan,
  scaleReference,
  elevationY,
  azimuthX,
  plotCell,
  singleTooltipText,
  paletteStops,
  paletteGradient,
  buildLut,
  cellRgb,
} from "./logic.js";
import {
  decodeValues,
} from "./decode.js";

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

export const HTMLElementBase = globalThis.HTMLElement ?? class {};

export class SpotOfShadeCard extends HTMLElementBase {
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
    this._sunGeneration = 0;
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
    // The sun marker samples its ring with getImageData on every draw; keep
    // this canvas CPU-backed so repeated readbacks do not warn.
    this._ctx = this._canvas.getContext("2d", {
      willReadFrequently: true,
    });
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
    // The in-flight request is invalidated by the generation check; clearing
    // the loading flag lets a reconnect start a fresh load immediately.
    this._loading = false;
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

  _resetForEntry(entryId, keepRetryAttempt = false) {
    this._generation += 1;
    this._fetchSeq += 1;
    this._stopTimers();
    this._clearRetryTimer();
    if (!keepRetryAttempt) this._retryAttempt = 0;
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
    if (this._ctx) {
      this._ctx.clearRect(0, 0, this._canvas.width, this._canvas.height);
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
    const imageEntityAtStart = this._imageEntity;
    const tokenAtStart = imageEntityAtStart
      ? this._hass.states[imageEntityAtStart]?.state
      : null;
    this._loading = true;
    if (!quiet) this._showMessage(strings(this._hass).loading);
    try {
      const data = await this._hass.callWS({
        type: "spot_of_shade/heatmap",
        entry_id: entryId,
      });
      if (generation !== this._generation || seq !== this._fetchSeq) return;
      if (!this.isConnected) return;
      if (this._showApiMismatch(data?.api_version)) return;
      const values = await this._decode(data);
      if (generation !== this._generation || seq !== this._fetchSeq) return;
      if (!this.isConnected) return;
      // swap data and pixels together: a decode error must not pair a new
      // grid/window with old arrays or suppress its own error message
      this._data = data;
      this._imageEntity = data.image_entity;
      const currentToken = this._imageEntity
        ? this._hass.states[this._imageEntity]?.state
        : null;
      this._lastToken = currentToken;
      const tokenAdvanced = Boolean(
        currentToken &&
          currentToken !== tokenAtStart &&
          imageEntityAtStart === this._imageEntity
      );
      this._values = values;
      this._error = null;
      this._clearRetryTimer();
      this._retryPending = false;
      this._retryAttempt = 0;
      this._hideMessage();
      this._updateChrome();
      this._draw();
      this._startTimers();
      if (tokenAdvanced) this._scheduleTokenReload();
      this._sunTick();
    } catch (err) {
      if (generation !== this._generation || seq !== this._fetchSeq) return;
      const code = this._errorCode(err);
      if (code === "not_found" || code === "unauthorized") {
        this._resetForEntry(entryId, true);
        this._showMessage(this._errorText(err), true);
        this._scheduleRetry();
        return;
      }
      if (!this._data) this._showMessage(this._errorText(err), true);
      else this._hideMessage();
      this._scheduleRetry();
    } finally {
      if (seq === this._fetchSeq) {
        this._loading = false;
        if (
          this._retryPending &&
          generation === this._generation &&
          this.isConnected &&
          !this._retryTimer
        ) {
          this._retryPending = false;
          this._load(true);
        }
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

  _scheduleTokenReload() {
    if (!this.isConnected || document.visibilityState !== "visible") return;
    if (this._debounce) clearTimeout(this._debounce);
    this._debounce = setTimeout(() => {
      this._debounce = null;
      if (document.visibilityState !== "visible") return;
      this._load(true);
    }, 2000);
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
    this._sunGeneration += 1;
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
    if (!this.isConnected || !this._sunActive || this._sunTimer) return;
    const generation = this._sunGeneration;
    this._sunTimer = setTimeout(() => {
      this._sunTimer = null;
      if (!this.isConnected || !this._sunActive) return;
      Promise.resolve(this._sunTick()).finally(() => {
        if (
          this.isConnected &&
          this._sunActive &&
          generation === this._sunGeneration &&
          !this._sunTimer
        ) {
          this._scheduleSunTick();
        }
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
      this._scheduleTokenReload();
    }
  }

  async _sunTick() {
    if (!this._entryId || !this._hass || !this.isConnected) return;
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
    if (!this._entryId || !this._hass || !entryIds.length || !this.isConnected) {
      return;
    }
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

    const ctx = this._ctx;
    if (!ctx) return;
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

  _showApiMismatch(version) {
    const state = apiVersionState(version);
    if (state === "ok") return false;
    const warning = apiMismatchWarning(state, API_VERSION, version);
    if (warning) console.warn(warning);
    this._showMessage(
      state === "old"
        ? strings(this._hass).apiTooOld
        : strings(this._hass).apiTooNew,
      true,
    );
    return true;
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
