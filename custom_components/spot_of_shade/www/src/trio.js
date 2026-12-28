// The three-service overlay card.

import {
  TRIO_COLORS,
} from "./constants.js";
import {
  strings,
} from "./strings.js";
import {
  cellReading,
  trioReferences,
  duoGradient,
  readingFromState,
  apiVersionState,
  sourceAge,
  cardConfig,
  statusEntities,
  latestReadingText,
  maxReadingText,
  latestMarkerTitle,
  trioGridMismatchText,
  errorText,
  channelLabels,
  nextImageTokens,
  trioMissingMessage,
  plotCell,
  channelTooltipText,
  trioCellRgb,
} from "./logic.js";
import {
  decodeChannels,
} from "./decode.js";
import {
  SpotOfShadeCard,
} from "./card.js";

/* ------------------------------------------------------------ trio card -- */

export class SpotOfShadeTrioCard extends SpotOfShadeCard {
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

  _resetForEntry(entryId, keepRetryAttempt = false) {
    super._resetForEntry(entryId, keepRetryAttempt);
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
    if (changed) this._scheduleTokenReload();
  }

  async _load(quiet = false) {
    if (!this._entryId || !this._hass || this._loading || !this.isConnected) {
      return;
    }
    const generation = this._generation;
    const entryKey = this._entryId;
    const seq = ++this._fetchSeq;
    const priorTokens = new Map(
      (this._imageEntities || []).map((entity) => [
        entity,
        entity ? this._hass.states[entity]?.state : null,
      ]),
    );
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
      const currentTokens = this._imageEntities.map((entity) =>
        entity ? this._hass.states[entity]?.state : null
      );
      this._lastTokens = currentTokens;
      const tokenAdvanced = this._imageEntities.some((entity, index) => {
        if (!priorTokens.has(entity)) return false;
        const old = priorTokens.get(entity);
        const now = currentTokens[index];
        return Boolean(now && now !== old);
      });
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
      if (tokenAdvanced) this._scheduleTokenReload();
      this._sunTick();
    } catch (err) {
      if (generation !== this._generation || seq !== this._fetchSeq) return;
      const code = this._errorCode(err);
      if (code === "not_found" || code === "unauthorized") {
        this._resetForEntry(entryKey, true);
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
        this._clearTrioReadings();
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
    if (this._trioCap) {
      this._trioCap.hidden = true;
      this._trioCap.textContent = "";
    }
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
