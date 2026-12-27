// The config-flow editors for the three cards.

import {
  READING_MODES,
  LABEL_MODES,
  DUO_COLORS,
  DUO_SCALES,
} from "./constants.js";
import {
  STRINGS,
  uiLanguage,
} from "./strings.js";
import {
  entityOptionLabel,
  entitySignature,
  statusEntities,
} from "./logic.js";
import {
  HTMLElementBase,
} from "./card.js";

/* --------------------------------------------------------------- editor -- */

export class SpotOfShadeCardEditor extends HTMLElementBase {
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


export class SpotOfShadeDuoCardEditor extends HTMLElementBase {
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

export class SpotOfShadeTrioCardEditor extends HTMLElementBase {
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
