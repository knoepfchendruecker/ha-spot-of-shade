// Entry point for the Spot of Shade cards: registers the elements and
// customCards metadata. The delivered bundle is generated from these sources.

import {
  API_VERSION,
} from "./constants.js";
import {
  STRINGS,
} from "./strings.js";
import {
  SpotOfShadeCard,
} from "./card.js";
import {
  SpotOfShadeDuoCard,
} from "./duo.js";
import {
  SpotOfShadeTrioCard,
} from "./trio.js";
import {
  SpotOfShadeCardEditor,
  SpotOfShadeDuoCardEditor,
  SpotOfShadeTrioCardEditor,
} from "./editors.js";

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
    `%c SPOT-OF-SHADE-CARD %c API ${API_VERSION} `,
    "color: #fff; background: #596f80; font-weight: 700;",
    "color: #596f80; background: #fff; font-weight: 700;"
  );
}
