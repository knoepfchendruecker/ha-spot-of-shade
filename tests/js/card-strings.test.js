// The card's user-facing strings, run with `deno test --no-lock tests/js`.
// Canvas, tooltip and editor stay a browser check; this pins the translation
// keys, function arguments and the intentionally identical strings.

import {
  BEARINGS
} from "../../custom_components/spot_of_shade/www/src/constants.js";
import {
  STRINGS
} from "../../custom_components/spot_of_shade/www/src/strings.js";
import strings from "../../custom_components/spot_of_shade/strings.json" with {
  type: "json",
};
import stringsDe from "../../custom_components/spot_of_shade/translations/de.json" with {
  type: "json",
};

const SAME_IN_BOTH = new Set([
  "editor.linear",
  "editor.palette",
  "editor.readingsMax",
  "editor.solar",
  "trioEditor.lab",
]);

function leaves(tree, path = "") {
  const result = new Map();
  for (const [key, value] of Object.entries(tree)) {
    const full = path ? `${path}.${key}` : key;
    if (value && typeof value === "object" && !Array.isArray(value)) {
      for (const [child, childValue] of leaves(value, full)) {
        result.set(child, childValue);
      }
    } else {
      result.set(full, value);
    }
  }
  return result;
}

Deno.test("both card languages carry the same keys and value kinds", () => {
  const en = leaves(STRINGS.en);
  const de = leaves(STRINGS.de);
  const missingInDe = [...en.keys()].filter((key) => !de.has(key));
  const missingInEn = [...de.keys()].filter((key) => !en.has(key));
  if (missingInDe.length || missingInEn.length) {
    throw new Error(
      `key mismatch: missing in de ${JSON.stringify(missingInDe)}, ` +
        `missing in en ${JSON.stringify(missingInEn)}`
    );
  }
  for (const [key, value] of en) {
    const other = de.get(key);
    if (typeof value !== typeof other) {
      throw new Error(
        `${key}: expected ${typeof value}, got ${typeof other}`
      );
    }
    if (typeof value === "function" && value.length !== other.length) {
      throw new Error(
        `${key}: expected ${value.length} arguments, got ${other.length}`
      );
    }
    if (typeof value === "string" && value.length === 0) {
      throw new Error(`${key}: empty English string`);
    }
    if (typeof other === "string" && other.length === 0) {
      throw new Error(`${key}: empty German string`);
    }
  }
});

Deno.test("every card string function uses each argument", () => {
  for (const [language, tree] of Object.entries(STRINGS)) {
    for (const [key, value] of leaves(tree)) {
      if (typeof value !== "function") continue;
      const args = Array.from(
        { length: value.length },
        (_, index) => `ARG${index}`
      );
      const rendered = value(...args);
      if (typeof rendered !== "string" || rendered.length === 0) {
        throw new Error(`${language}.${key}: rendered no text`);
      }
      for (const arg of args) {
        if (!rendered.includes(arg)) {
          throw new Error(`${language}.${key}: does not use ${arg}`);
        }
      }
    }
  }
});

Deno.test("the only identical strings are the intentional ones", () => {
  const en = leaves(STRINGS.en);
  const de = leaves(STRINGS.de);
  const identical = new Set();
  for (const [key, value] of en) {
    if (typeof value === "string" && value === de.get(key)) {
      identical.add(key);
    }
  }
  if ([...identical].sort().join("\n") !== [...SAME_IN_BOTH].sort().join("\n")) {
    throw new Error(
      `unexpected equal strings: ${JSON.stringify([...identical])}; ` +
        `allowlist: ${JSON.stringify([...SAME_IN_BOTH])}`
    );
  }
  for (const key of SAME_IN_BOTH) {
    if (!en.has(key) || !de.has(key)) {
      throw new Error(`stale SAME_IN_BOTH key ${key}`);
    }
  }
});

Deno.test("compass letters cover the eight directions in both languages", () => {
  for (const [language, letters] of Object.entries(BEARINGS)) {
    if (!Array.isArray(letters) || letters.length !== 8) {
      throw new Error(`${language}: expected eight compass letters`);
    }
    if (letters.some((letter) => typeof letter !== "string" || !letter)) {
      throw new Error(`${language}: empty compass letter`);
    }
    if (new Set(letters).size !== 8) {
      throw new Error(`${language}: duplicate compass letter`);
    }
  }
});

Deno.test("duo grid hints use the current reconfigure field labels", () => {
  const labels = {
    en: {
      ...strings.config.step.reconfigure_bounds.data,
      ...strings.config.step.reconfigure_resolution.data,
    },
    de: {
      ...stringsDe.config.step.reconfigure_bounds.data,
      ...stringsDe.config.step.reconfigure_resolution.data,
    },
  };
  for (const language of ["en", "de"]) {
    const s = STRINGS[language];
    const expectations = [
      [
        s.duoGridAlignAzimuth("Charge", 39, 320),
        ["azimuth_min", "azimuth_max"],
      ],
      [
        s.duoGridAlignAzimuthFull("Charge", 40, 39),
        ["azimuth_min", "azimuth_max"],
      ],
      [s.duoGridAlignElevation("Charge", -10, -12), ["elevation_min"]],
      [s.duoGridSize("Charge", 2, "Discharge", 3), ["cell_size"]],
      [s.trioGridSize("Charge", 2, "Direct", 3, "Discharge", 3), ["cell_size"]],
    ];
    for (const [hint, keys] of expectations) {
      for (const key of keys) {
        const label = labels[language][key];
        if (!label) {
          throw new Error(`${language}: missing reconfigure label for ${key}`);
        }
        if (!hint.includes(label)) {
          throw new Error(
            `${language}: hint ${JSON.stringify(hint)} misses the ${key} ` +
              `label ${JSON.stringify(label)}`
          );
        }
      }
    }
  }
});

Deno.test("card strings avoid retired grid terms", () => {
  const retired =
    /(?<![a-z])(?:bin(?:s|ned|ning)?|bucket(?:s|ed|ing)?)(?![a-z])/i;
  const splitCamel = (text) =>
    text.replace(/(?<=[a-z0-9])(?=[A-Z])/g, " ");
  for (const [language, tree] of Object.entries(STRINGS)) {
    for (const [key, value] of leaves(tree)) {
      const texts = typeof value === "string" ? [key, value] : [key];
      for (const text of texts) {
        if (retired.test(splitCamel(text))) {
          throw new Error(`${language}.${key}: retired grid word in ${text}`);
        }
      }
    }
  }
});
