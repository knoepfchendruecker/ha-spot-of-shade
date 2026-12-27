// Editor contract, run with `deno test --no-lock tests/js`.
// The visual editors are plain shadow DOM with string templates; these tests
// render the templates for both languages and scan the class source to keep
// field names, option values and the render/read-back methods in sync.

import {
  BRIGHTNESS_MODES,
  CROP_MODES,
  DUO_COLORS,
  DUO_SCALES,
  LABEL_MODES,
  PALETTES,
  READING_MODES
} from "../../custom_components/spot_of_shade/www/src/constants.js";
import {
  SpotOfShadeCardEditor,
  SpotOfShadeDuoCardEditor,
  SpotOfShadeTrioCardEditor
} from "../../custom_components/spot_of_shade/www/src/editors.js";

function methodBody(slice, name) {
  const start = slice.indexOf(`  ${name}() {`);
  if (start < 0) throw new Error(`missing method ${name}`);
  const end = slice.indexOf("\n  }\n", start);
  if (end < 0) throw new Error(`missing end of ${name}`);
  return slice.slice(start, end);
}

function assert(condition, message) {
  if (!condition) throw new Error(message);
}

function equal(actual, expected, message) {
  if (JSON.stringify(actual) !== JSON.stringify(expected)) {
    throw new Error(
      `${message}: expected ${JSON.stringify(expected)}, got ${JSON.stringify(actual)}`,
    );
  }
}

const sorted = (list) => [...list].sort();

function fieldsOf(html) {
  return [...html.matchAll(/name="([^"]+)"/g)].map((match) => match[1]);
}

function checkboxesOf(html) {
  return [...html.matchAll(/<input type="checkbox" name="([^"]+)">/g)].map(
    (match) => match[1],
  );
}

function selectsOf(html) {
  const result = new Map();
  for (const match of html.matchAll(/<select name="([^"]+)">([\s\S]*?)<\/select>/g)) {
    if (result.has(match[1])) throw new Error(`duplicate select ${match[1]}`);
    result.set(
      match[1],
      [...match[2].matchAll(/<option value="([^"]+)">/g)].map((item) =>
        item[1]
      ),
    );
  }
  return result;
}

const EDITORS = [
  {
    name: "SpotOfShadeCardEditor",
    Editor: SpotOfShadeCardEditor,
    fields: [
      "entity",
      "title",
      "palette",
      "brightness",
      "crop",
      "labels",
      "readings",
      "show_sun",
      "show_solstice",
      "show_legend",
      "show_stats",
    ],
    selects: {
      entity: [],
      palette: Object.keys(PALETTES),
      brightness: BRIGHTNESS_MODES,
      crop: CROP_MODES,
      labels: LABEL_MODES,
      readings: READING_MODES,
    },
  },
  {
    name: "SpotOfShadeDuoCardEditor",
    Editor: SpotOfShadeDuoCardEditor,
    fields: [
      "entity",
      "entity_second",
      "title",
      "label",
      "label_second",
      "colors",
      "scale",
      "brightness",
      "crop",
      "labels",
      "readings",
      "show_sun",
      "show_solstice",
      "show_legend",
      "show_stats",
    ],
    selects: {
      entity: [],
      entity_second: [],
      colors: Object.keys(DUO_COLORS),
      scale: DUO_SCALES,
      brightness: BRIGHTNESS_MODES,
      crop: CROP_MODES,
      labels: LABEL_MODES,
      readings: READING_MODES,
    },
  },
  {
    name: "SpotOfShadeTrioCardEditor",
    Editor: SpotOfShadeTrioCardEditor,
    fields: [
      "entity",
      "entity_second",
      "entity_third",
      "title",
      "label",
      "label_second",
      "label_third",
      "brightness",
      "crop",
      "labels",
      "readings",
      "show_sun",
      "show_solstice",
      "show_legend",
      "show_stats",
    ],
    selects: {
      entity: [],
      entity_second: [],
      entity_third: [],
      brightness: BRIGHTNESS_MODES,
      crop: CROP_MODES,
      labels: LABEL_MODES,
      readings: READING_MODES,
    },
  },
];

Deno.test("editor templates match their render and read-back fields", () => {
  for (const editor of EDITORS) {
    const slice = editor.Editor.toString();
    const render = methodBody(slice, "_render");
    const changed = methodBody(slice, "_changed");
    for (const language of ["en", "de"]) {
      const html = editor.Editor.prototype._template.call({}, language);
      assert(
        !html.includes("undefined"),
        `${editor.name} ${language}: template rendered undefined`,
      );
      const fields = fieldsOf(html);
      equal(
        sorted(fields),
        sorted(editor.fields),
        `${editor.name} ${language}: template fields`,
      );
      equal(
        sorted(checkboxesOf(html)),
        sorted(["show_sun", "show_solstice", "show_legend", "show_stats"]),
        `${editor.name} ${language}: checkboxes`,
      );
      for (const field of fields) {
        const mention = new RegExp(`\\b${field}\\b`);
        assert(
          mention.test(render),
          `${editor.name}: _render does not mention ${field}`,
        );
        assert(
          mention.test(changed),
          `${editor.name}: _changed does not read ${field}`,
        );
      }
      for (const [method, body] of [["_render", render], ["_changed", changed]]) {
        for (const match of body.matchAll(/\b(?:set|read|checked)\("([^"]+)"/g)) {
          assert(
            editor.fields.includes(match[1]),
            `${editor.name} ${method}: reads unknown field ${match[1]}`,
          );
        }
      }
      const selects = selectsOf(html);
      equal(
        sorted([...selects.keys()]),
        sorted(Object.keys(editor.selects)),
        `${editor.name} ${language}: select fields`,
      );
      for (const [field, options] of selects) {
        equal(
          options,
          editor.selects[field],
          `${editor.name} ${language}: options of ${field}`,
        );
      }
    }
  }
});

Deno.test("editor templates follow the user language", () => {
  for (const editor of EDITORS) {
    const en = editor.Editor.prototype._template.call({}, "en");
    const de = editor.Editor.prototype._template.call({}, "de");
    assert(en !== de, `${editor.name}: templates are identical in both languages`);
  }
});
