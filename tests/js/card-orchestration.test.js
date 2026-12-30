// Orchestration of the cards, run with `deno test --no-lock tests/js`.
// The pure request/timer helpers are exercised directly; the load and start
// paths run on objects with the real prototype and stubbed DOM-free methods.

import {
  SpotOfShadeCard
} from "../../custom_components/spot_of_shade/www/src/card.js";
import {
  SpotOfShadeDuoCard
} from "../../custom_components/spot_of_shade/www/src/duo.js";
import {
  duoMissingMessage,
  imageTokenChanged,
  nextImageTokens,
  retryDelay,
  sunBatchOrFallback,
  trioMissingMessage
} from "../../custom_components/spot_of_shade/www/src/logic.js";
import {
  STRINGS
} from "../../custom_components/spot_of_shade/www/src/strings.js";
import {
  SpotOfShadeTrioCard
} from "../../custom_components/spot_of_shade/www/src/trio.js";

function equal(actual, expected, message) {
  if (JSON.stringify(actual) !== JSON.stringify(expected)) {
    throw new Error(
      `${message}: expected ${JSON.stringify(expected)}, got ${JSON.stringify(actual)}`,
    );
  }
}

function assert(condition, message) {
  if (!condition) throw new Error(message);
}

function fakeCard(proto, overrides = {}) {
  const calls = {
    messages: [],
    resets: [],
    retries: 0,
    chrome: 0,
    draws: 0,
    timers: 0,
    sun: 0,
    hides: 0,
    sync: 0,
  };
  const card = Object.create(proto);
  Object.assign(card, {
    _hass: { language: "en", states: {}, callWS: () => Promise.resolve({}) },
    _config: {
      entity: "sensor.a",
      entity_second: "sensor.b",
      entity_third: "sensor.c",
    },
    _entryId: "entry",
    _generation: 0,
    _fetchSeq: 0,
    _loading: false,
    _retryAttempt: 0,
    _data: null,
    _values: null,
    _valuesSecond: null,
    _valuesThird: null,
    _pinned: false,
    isConnected: true,
    _sourceReported: null,
    _imageEntities: [],
    _lastTokens: [],
    _tip: { hidden: false },
    _duoLegend: { hidden: false },
    _trioLegend: { hidden: false },
    _cap: { hidden: false, textContent: "" },
    _duoCap: { hidden: false, textContent: "" },
    _trioCap: { hidden: false, textContent: "" },
    _mkMax: { style: { display: "none" } },
    _mkNow: { style: { display: "none" } },
    _mtip: { hidden: false },
    _stats: { textContent: "" },
    _title: { textContent: "" },
    _legend: { hidden: false, classList: { remove() {} } },
    _hi: { textContent: "" },
    _bar: { style: { background: "" } },
    _canvas: { width: 0, height: 0, getContext: () => null },
    _showMessage(message, error = false) {
      calls.messages.push([message, Boolean(error)]);
    },
    _hideMessage() {
      calls.hides += 1;
    },
    _updateChrome() {
      calls.chrome += 1;
    },
    _draw() {
      calls.draws += 1;
    },
    _startTimers() {
      calls.timers += 1;
    },
    _sunTick() {
      calls.sun += 1;
    },
    _resetForEntry(entryId) {
      calls.resets.push(entryId);
      card._entryId = entryId;
    },
    _scheduleRetry() {
      calls.retries += 1;
    },
    _syncLegendBlock() {
      calls.sync += 1;
    },
    _errorCode(error) {
      return error?.code || error?.message || String(error);
    },
    _errorText(error) {
      return `ERR ${error?.code || error?.message || String(error)}`;
    },
  });
  Object.assign(card, overrides);
  return { card, calls };
}

function deferred() {
  let resolve;
  let reject;
  const promise = new Promise((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

const DATA = {
  api_version: 4,
  grid: { columns: 1, rows: 1 },
  values: {},
  stats: { samples: 0, filled_cells: 0 },
};

Deno.test("retryDelay backs off up to one minute", () => {
  equal(retryDelay(1), 5000, "first retry");
  equal(retryDelay(2), 10000, "second retry");
  equal(retryDelay(12), 60000, "one minute");
  equal(retryDelay(20), 60000, "never above one minute");
});

Deno.test("scheduleRetry backs off and only reloads while connected", () => {
  const original = globalThis.setTimeout;
  const timers = [];
  try {
    globalThis.setTimeout = (fn, ms) => {
      timers.push({ fn, ms });
      return timers.length;
    };
    const { card } = fakeCard(SpotOfShadeCard.prototype);
    const loads = [];
    card._load = (quiet) => {
      loads.push(quiet);
    };
    delete card._scheduleRetry;
    card._retryTimer = null;
    card.isConnected = false;
    card._scheduleRetry();
    equal(
      [timers.length, card._retryAttempt, card._retryTimer],
      [0, 0, null],
      "a detached card does not schedule",
    );
    card.isConnected = true;
    card._scheduleRetry();
    equal(
      [timers.length, card._retryAttempt, timers[0].ms, card._retryTimer],
      [1, 1, 5000, 1],
      "first retry",
    );
    card._scheduleRetry();
    equal(
      [timers.length, card._retryAttempt],
      [1, 1],
      "an existing timer blocks a second schedule",
    );
    timers[0].fn();
    assert(card._retryTimer === null, "the timer slot clears when it fires");
    equal(loads, [true], "a connected retry loads quietly");
    card._scheduleRetry();
    equal(
      [timers.length, card._retryAttempt, timers[1].ms],
      [2, 2, 10000],
      "the next retry backs off",
    );
    timers[1].fn();
    card._retryAttempt = 11;
    card._scheduleRetry();
    equal(
      [timers.length, card._retryAttempt, timers[2].ms],
      [3, 12, 60000],
      "the retry delay is capped at one minute",
    );
    card.isConnected = false;
    timers[2].fn();
    assert(card._retryTimer === null, "the timer slot clears on disconnect");
    equal(loads, [true, true], "a disconnected retry does not reload");
  } finally {
    globalThis.setTimeout = original;
  }
});

Deno.test("image token helpers watch real changes only", () => {
  assert(imageTokenChanged("t1", null), "new token");
  assert(imageTokenChanged("t2", "t1"), "changed token");
  assert(!imageTokenChanged("t1", "t1"), "same token");
  assert(!imageTokenChanged(null, "t1"), "missing token");
  assert(!imageTokenChanged("", "t1"), "empty token");
  equal(
    nextImageTokens(
      ["image.a", "image.b", null],
      { "image.a": { state: "t1" } },
      [null, null, null],
    ),
    { changed: true, tokens: ["t1", null, null] },
    "first token change",
  );
  equal(
    nextImageTokens(
      ["image.a", "image.b"],
      { "image.a": { state: "t1" }, "image.b": { state: "t2" } },
      ["t1", "t2"],
    ),
    { changed: false, tokens: ["t1", "t2"] },
    "unchanged tokens",
  );
  equal(
    nextImageTokens(["image.a"], {}, ["t1"]),
    { changed: false, tokens: ["t1"] },
    "a missing state keeps the previous token",
  );
});

Deno.test("sunBatchOrFallback uses the batch and falls back per entry", async () => {
  const batch = { azimuth: 10, source_reported: [100, 200] };
  const requests = [];
  equal(
    await sunBatchOrFallback((message) => {
      requests.push(message);
      return Promise.resolve(batch);
    }, ["a", "b"]),
    { sun: batch, reported: [100, 200] },
    "batch answer",
  );
  equal(
    requests,
    [{ type: "spot_of_shade/sun", entry_ids: ["a", "b"] }],
    "one batch request",
  );

  const oldStyle = { azimuth: 10 };
  const fallbackRequests = [];
  equal(
    await sunBatchOrFallback((message) => {
      fallbackRequests.push(message);
      if (message.entry_ids) return Promise.resolve(oldStyle);
      if (message.entry_id === "a") {
        return Promise.resolve({ azimuth: 1, source_reported: 5 });
      }
      return Promise.resolve({ azimuth: 2 });
    }, ["a", "b"]),
    { sun: { azimuth: 1, source_reported: 5 }, reported: [5, null] },
    "batch without the reported array falls back",
  );
  equal(fallbackRequests.length, 3, "one batch and two single requests");

  const partial = await sunBatchOrFallback((message) => {
    if (message.entry_ids) return Promise.reject(new Error("no batch"));
    if (message.entry_id === "a") {
      return Promise.reject(new Error("missing"));
    }
    return Promise.resolve({ azimuth: 2, source_reported: 6 });
  }, ["a", "b"]);
  equal(
    partial,
    { sun: { azimuth: 2, source_reported: 6 }, reported: [null, 6] },
    "a rejected entry is reported as null",
  );
  equal(
    await sunBatchOrFallback(
      () => Promise.reject(new Error("offline")),
      ["a", "b"],
    ),
    null,
    "all requests failing give no sun",
  );
});

Deno.test("missing-service messages pick the first gap", () => {
  const s = STRINGS.en;
  const hass = (entries) => ({
    states: Object.fromEntries(
      Object.entries(entries).map(([entity, entryId]) => [
        entity,
        { attributes: { entry_id: entryId } },
      ]),
    ),
  });
  equal(
    duoMissingMessage({ entity: "sensor.a" }, hass({}), s),
    s.noMarker("sensor.a"),
    "duo first service missing",
  );
  equal(
    duoMissingMessage(
      { entity: "sensor.a", entity_second: "" },
      hass({ "sensor.a": "e1" }),
      s,
    ),
    s.chooseSecond,
    "duo second service not configured",
  );
  equal(
    duoMissingMessage(
      { entity: "sensor.a", entity_second: "sensor.b" },
      hass({ "sensor.a": "e1" }),
      s,
    ),
    s.noMarker("sensor.b"),
    "duo second service missing",
  );
  equal(
    trioMissingMessage({ entity: "sensor.a" }, hass({}), s),
    s.noMarker("sensor.a"),
    "trio first service missing",
  );
  equal(
    trioMissingMessage(
      { entity: "sensor.a", entity_second: "" },
      hass({ "sensor.a": "e1" }),
      s,
    ),
    s.chooseSecond,
    "trio second service not configured",
  );
  equal(
    trioMissingMessage(
      { entity: "sensor.a", entity_second: "sensor.b" },
      hass({ "sensor.a": "e1" }),
      s,
    ),
    s.noMarker("sensor.b"),
    "trio second service missing",
  );
  equal(
    trioMissingMessage(
      {
        entity: "sensor.a",
        entity_second: "sensor.b",
        entity_third: "",
      },
      hass({ "sensor.a": "e1", "sensor.b": "e2" }),
      s,
    ),
    s.chooseThird,
    "trio third service not configured",
  );
  equal(
    trioMissingMessage(
      {
        entity: "sensor.a",
        entity_second: "sensor.b",
        entity_third: "sensor.c",
      },
      hass({ "sensor.a": "e1", "sensor.b": "e2" }),
      s,
    ),
    s.noMarker("sensor.c"),
    "trio third service missing",
  );
});

Deno.test("single card load guards stale answers and errors", async () => {
  const { card, calls } = fakeCard(SpotOfShadeCard.prototype);
  const requests = [];
  card._hass.callWS = (message) => {
    requests.push(message);
    return Promise.resolve(DATA);
  };
  const decoded = { maxima: new Uint32Array([1]), counts: new Uint16Array([1]) };
  card._decode = () => Promise.resolve(decoded);
  const successWarnings = [];
  const successWarn = console.warn;
  console.warn = (...args) => successWarnings.push(args.join(" "));
  try {
    await card._load();
  } finally {
    console.warn = successWarn;
  }
  equal(successWarnings, [], "matching API version does not warn");
  equal(
    requests,
    [{ type: "spot_of_shade/heatmap", entry_id: "entry" }],
    "request shape",
  );
  assert(card._data === DATA, "data is stored");
  assert(card._values === decoded, "values are stored");
  assert(card._error === null, "error is cleared");
  assert(card._retryAttempt === 0, "retry counter resets");
  assert(!card._loading, "loading flag clears");
  equal(
    [calls.messages.length, calls.hides, calls.chrome, calls.draws, calls.timers, calls.sun],
    [1, 1, 1, 1, 1, 1],
    "loading message, hide and one render pass",
  );
  equal(calls.messages[0][1], false, "loading is not an error");

  const stale = await (async () => {
    const pending = deferred();
    const { card: other, calls: otherCalls } = fakeCard(
      SpotOfShadeCard.prototype,
    );
    other._hass.callWS = () => pending.promise;
    other._decode = () => Promise.resolve(decoded);
    const loading = other._load();
    assert(other._loading, "load is in flight");
    other._generation += 1;
    pending.resolve(DATA);
    await loading;
    return { other, otherCalls };
  })();
  assert(stale.other._data === null, "stale generation is ignored");
  assert(!stale.other._loading, "loading flag clears after stale answer");
  assert(stale.otherCalls.chrome === 0, "stale answer does not render");

  const staleSeq = await (async () => {
    const pending = deferred();
    const { card: other, calls: otherCalls } = fakeCard(
      SpotOfShadeCard.prototype,
    );
    other._hass.callWS = () => pending.promise;
    const loading = other._load();
    other._fetchSeq += 1;
    pending.resolve(DATA);
    await loading;
    return { other, otherCalls };
  })();
  assert(staleSeq.other._data === null, "stale sequence is ignored");
  assert(staleSeq.otherCalls.draws === 0, "stale sequence does not draw");

  assert(
    await (async () => {
      const pending = deferred();
      const { card: other, calls: otherCalls } = fakeCard(
        SpotOfShadeCard.prototype,
      );
      other._hass.callWS = () => pending.promise;
      const loading = other._load();
      other.isConnected = false;
      pending.resolve(DATA);
      await loading;
      return other._data === null && otherCalls.draws === 0;
    })(),
    "a detached card ignores its answer",
  );

  const warnings = [];
  const originalWarn = console.warn;
  console.warn = (...args) => warnings.push(args.join(" "));
  try {
    const old = await (async () => {
      const { card: other, calls: otherCalls } = fakeCard(
        SpotOfShadeCard.prototype,
      );
      other._hass.callWS = () => Promise.resolve({ api_version: 3 });
      await other._load();
      return otherCalls;
    })();
    equal(
      old.messages.at(-1),
      [STRINGS.en.apiTooOld, true],
      "older API shows the too-old text",
    );
    const newer = await (async () => {
      const { card: other, calls: otherCalls } = fakeCard(
        SpotOfShadeCard.prototype,
      );
      other._hass.callWS = () => Promise.resolve({ api_version: 5 });
      await other._load();
      return otherCalls;
    })();
    equal(
      newer.messages.at(-1),
      [STRINGS.en.apiTooNew, true],
      "newer API shows the too-new text",
    );
  } finally {
    console.warn = originalWarn;
  }
  equal(
    warnings,
    [
      "Spot of Shade card: integration reports API 3, card requires API 4. " +
        "Update the integration.",
      "Spot of Shade card: card script supports API 4, integration reports " +
        "API 5. Hard-reload the page to load the current card script.",
    ],
    "single card API mismatches warn in the console",
  );

  for (const code of ["not_found", "unauthorized"]) {
    const { card: other, calls: otherCalls } = fakeCard(
      SpotOfShadeCard.prototype,
    );
    other._hass.callWS = () => Promise.reject({ code });
    await other._load();
    equal(
      otherCalls.resets,
      ["entry"],
      `${code} keeps the entry bound for a backed-off retry`,
    );
    equal(otherCalls.messages.at(-1), [`ERR ${code}`, true], `${code} message`);
    equal(otherCalls.retries, 1, `${code} schedules a retry`);
    assert(!other._loading, `${code} clears loading`);
  }

  const generic = await (async () => {
    const { card: other, calls: otherCalls } = fakeCard(
      SpotOfShadeCard.prototype,
    );
    other._hass.callWS = () => Promise.reject(new Error("offline"));
    await other._load();
    return otherCalls;
  })();
  equal(
    generic.messages.at(-1),
    ["ERR offline", true],
    "generic failure is shown without data",
  );
  equal(generic.retries, 1, "generic failure retries");

  const withData = fakeCard(SpotOfShadeCard.prototype);
  withData.card._data = { old: true };
  withData.card._hass.callWS = () => Promise.reject(new Error("offline"));
  await withData.card._load();
  equal(
    withData.calls.messages.map((item) => item[1]),
    [false],
    "failure with existing data keeps the old picture without an error message",
  );
  equal(withData.calls.retries, 1, "failure with existing data retries");

  const decodeError = fakeCard(SpotOfShadeCard.prototype, {
    _decode: () => Promise.reject({ code: "bad_payload" }),
  });
  decodeError.card._hass.callWS = () => Promise.resolve(DATA);
  await decodeError.card._load();
  equal(decodeError.calls.retries, 1, "decode failure retries");
  assert(decodeError.card._values === null, "decode failure stores no values");
  assert(decodeError.card._data === null, "decode failure stores no data");
  equal(
    decodeError.calls.messages.at(-1),
    ["ERR bad_payload", true],
    "decode failure shows its error instead of leaving loading text",
  );
  assert(!decodeError.card._loading, "decode failure clears loading");

  const oldData = { old: true };
  const oldValues = {
    maxima: new Uint32Array([9]),
    counts: new Uint16Array([1]),
  };
  const decodeWithData = fakeCard(SpotOfShadeCard.prototype, {
    _data: oldData,
    _values: oldValues,
    _decode: () => Promise.reject(new Error("broken stream")),
  });
  decodeWithData.card._hass.callWS = () => Promise.resolve(DATA);
  await decodeWithData.card._load(true);
  assert(
    decodeWithData.card._data === oldData,
    "old data stays on decode failure",
  );
  assert(
    decodeWithData.card._values === oldValues,
    "old values stay on decode failure",
  );
  equal(decodeWithData.calls.retries, 1, "refresh decode failure retries");

  const quiet = fakeCard(SpotOfShadeCard.prototype, {
    _decode: () => Promise.resolve(decoded),
  });
  quiet.card._hass.callWS = () => Promise.resolve(DATA);
  await quiet.card._load(true);
  equal(quiet.calls.messages, [], "quiet load shows no loading message");
  equal(quiet.calls.hides, 1, "quiet load still hides a message");

  let called = false;
  const busy = fakeCard(SpotOfShadeCard.prototype, {
    _loading: true,
  });
  busy.card._hass.callWS = () => {
    called = true;
    return Promise.resolve(DATA);
  };
  await busy.card._load();
  assert(!called, "a loading card does not start another request");
  assert(busy.card._loading, "the loading flag stays as it was");
});

Deno.test("duo card load requests two entries and handles failures", async () => {
  const { card, calls } = fakeCard(SpotOfShadeDuoCard.prototype, {
    _entryId: "e1|e2",
    _config: { entity: "sensor.a", entity_second: "sensor.b" },
  });
  const requests = [];
  card._hass.states = {
    "image.a": { state: "t1" },
    "image.b": { state: "t2" },
  };
  card._hass.callWS = (message) => {
    requests.push(message);
    return Promise.resolve({
      ...DATA,
      channels: [{ image_entity: "image.a" }, { image_entity: "image.b" }],
    });
  };
  const first = { maxima: new Uint32Array([2]), counts: new Uint16Array([1]) };
  const second = { maxima: new Uint32Array([4]), counts: new Uint16Array([1]) };
  card._decode = () => Promise.resolve([first, second]);
  await card._load();
  equal(
    requests,
    [{ type: "spot_of_shade/duo", entry_ids: ["e1", "e2"] }],
    "duo request shape",
  );
  equal(card._imageEntities, ["image.a", "image.b"], "image entities");
  equal(card._lastTokens, ["t1", "t2"], "last image tokens");
  assert(card._values === first, "first channel is stored");
  assert(card._valuesSecond === second, "second channel is stored");
  equal(
    [calls.hides, calls.chrome, calls.draws, calls.timers, calls.sun],
    [1, 1, 1, 1, 1],
    "duo success render pass",
  );

  for (const code of ["grid_mismatch", "location_mismatch", "same_entry"]) {
    const { card: other, calls: otherCalls } = fakeCard(
      SpotOfShadeDuoCard.prototype,
      {
        _entryId: "e1|e2",
        _data: { old: true },
        _values: first,
        _valuesSecond: second,
        _pinned: true,
      },
    );
    other._hass.callWS = () => Promise.reject({ code });
    await other._load();
    assert(other._data === null, `${code} clears data`);
    assert(other._values === null, `${code} clears values`);
    assert(other._valuesSecond === null, `${code} clears second values`);
    assert(!other._pinned, `${code} clears pinning`);
    assert(other._tip.hidden, `${code} hides the tooltip`);
    assert(other._duoLegend.hidden, `${code} hides the legend`);
    equal(otherCalls.sync, 1, `${code} syncs the legend block`);
    equal(otherCalls.messages.at(-1), [`ERR ${code}`, true], `${code} message`);
    equal(otherCalls.retries, 1, `${code} retries`);
    assert(!other._loading, `${code} clears loading`);
  }

  const missing = fakeCard(SpotOfShadeDuoCard.prototype, {
    _entryId: "e1|e2",
  });
  missing.card._hass.callWS = () => Promise.reject({ code: "not_found" });
  await missing.card._load();
  equal(
    missing.calls.resets,
    ["e1|e2"],
    "duo not_found keeps the entry bound for a backed-off retry",
  );
  equal(missing.calls.messages.at(-1), ["ERR not_found", true], "duo message");
  equal(missing.calls.retries, 1, "duo not_found schedules a retry");

  const generic = fakeCard(SpotOfShadeDuoCard.prototype, {
    _entryId: "e1|e2",
  });
  generic.card._hass.callWS = () => Promise.reject(new Error("offline"));
  await generic.card._load();
  equal(
    generic.calls.messages.at(-1),
    ["ERR offline", true],
    "duo generic failure message",
  );
  equal(generic.calls.retries, 1, "duo generic failure retries");

  const stale = await (async () => {
    const pending = deferred();
    const { card: other, calls: otherCalls } = fakeCard(
      SpotOfShadeDuoCard.prototype,
      { _entryId: "e1|e2" },
    );
    other._hass.callWS = () => pending.promise;
    const loading = other._load();
    other._generation += 1;
    pending.resolve(DATA);
    await loading;
    return { other, otherCalls };
  })();
  assert(stale.other._data === null, "duo ignores a stale generation");
  assert(stale.otherCalls.chrome === 0, "duo stale answer does not render");
  assert(!stale.other._loading, "duo stale answer clears loading");

  const quiet = fakeCard(SpotOfShadeDuoCard.prototype, {
    _entryId: "e1|e2",
    _decode: () => Promise.resolve([first, second]),
  });
  quiet.card._hass.callWS = () => Promise.resolve(DATA);
  await quiet.card._load(true);
  equal(quiet.calls.messages, [], "duo quiet load shows no loading message");
});

Deno.test("trio card load requests three entries and handles failures", async () => {
  const { card, calls } = fakeCard(SpotOfShadeTrioCard.prototype, {
    _entryId: "e1|e2|e3",
    _config: {
      entity: "sensor.a",
      entity_second: "sensor.b",
      entity_third: "sensor.c",
    },
  });
  const requests = [];
  card._hass.callWS = (message) => {
    requests.push(message);
    return Promise.resolve({
      ...DATA,
      channels: [{ image_entity: "image.a" }],
    });
  };
  const decoded = [{ maxima: new Uint32Array([2]) }, { maxima: new Uint32Array([4]) }, { maxima: new Uint32Array([6]) }];
  card._decode = () => Promise.resolve(decoded);
  await card._load();
  equal(
    requests,
    [{ type: "spot_of_shade/trio", entry_ids: ["e1", "e2", "e3"] }],
    "trio request shape",
  );
  assert(card._values === decoded[0], "first channel is stored");
  assert(card._valuesSecond === decoded[1], "second channel is stored");
  assert(card._valuesThird === decoded[2], "third channel is stored");
  equal(
    [calls.hides, calls.chrome, calls.draws, calls.timers, calls.sun],
    [1, 1, 1, 1, 1],
    "trio success render pass",
  );

  for (const code of ["grid_mismatch", "location_mismatch", "same_entry"]) {
    const { card: other, calls: otherCalls } = fakeCard(
      SpotOfShadeTrioCard.prototype,
      {
        _entryId: "e1|e2|e3",
        _data: { old: true },
        _values: decoded[0],
        _valuesSecond: decoded[1],
        _valuesThird: decoded[2],
        _pinned: true,
      },
    );
    other._hass.callWS = () => Promise.reject({ code });
    await other._load();
    assert(other._data === null, `${code} clears data`);
    assert(
      other._values === null &&
        other._valuesSecond === null &&
        other._valuesThird === null,
      `${code} clears all values`,
    );
    assert(!other._pinned, `${code} clears pinning`);
    assert(other._tip.hidden, `${code} hides the tooltip`);
    assert(other._trioLegend.hidden, `${code} hides the legend`);
    equal(otherCalls.sync, 1, `${code} syncs the legend block`);
    equal(otherCalls.messages.at(-1), [`ERR ${code}`, true], `${code} message`);
    equal(otherCalls.retries, 1, `${code} retries`);
  }

  const missing = fakeCard(SpotOfShadeTrioCard.prototype, {
    _entryId: "e1|e2|e3",
  });
  missing.card._hass.callWS = () => Promise.reject({ code: "unauthorized" });
  await missing.card._load();
  equal(
    missing.calls.resets,
    ["e1|e2|e3"],
    "trio unauthorized keeps the entry bound for a backed-off retry",
  );
  equal(missing.calls.messages.at(-1), ["ERR unauthorized", true], "trio message");
  equal(missing.calls.retries, 1, "trio unauthorized schedules a retry");

  const generic = fakeCard(SpotOfShadeTrioCard.prototype, {
    _entryId: "e1|e2|e3",
  });
  generic.card._hass.callWS = () => Promise.reject(new Error("offline"));
  await generic.card._load();
  equal(
    generic.calls.messages.at(-1),
    ["ERR offline", true],
    "trio generic failure message",
  );
  equal(generic.calls.retries, 1, "trio generic failure retries");

  const stale = await (async () => {
    const pending = deferred();
    const { card: other, calls: otherCalls } = fakeCard(
      SpotOfShadeTrioCard.prototype,
      { _entryId: "e1|e2|e3" },
    );
    other._hass.callWS = () => pending.promise;
    const loading = other._load();
    other._fetchSeq += 1;
    pending.resolve(DATA);
    await loading;
    return { other, otherCalls };
  })();
  assert(stale.other._data === null, "trio ignores a stale sequence");
  assert(stale.otherCalls.draws === 0, "trio stale answer does not draw");

  const quiet = fakeCard(SpotOfShadeTrioCard.prototype, {
    _entryId: "e1|e2|e3",
    _decode: () => Promise.resolve(decoded),
  });
  quiet.card._hass.callWS = () => Promise.resolve(DATA);
  await quiet.card._load(true);
  equal(quiet.calls.messages, [], "trio quiet load shows no loading message");
});

Deno.test("duo and trio show API version messages", async () => {
  const warnings = [];
  const originalWarn = console.warn;
  console.warn = (...args) => warnings.push(args.join(" "));
  try {
    for (const [proto, entryId] of [
      [SpotOfShadeDuoCard.prototype, "e1|e2"],
      [SpotOfShadeTrioCard.prototype, "e1|e2|e3"],
    ]) {
      for (const version of [3, 5]) {
        const { card, calls } = fakeCard(proto, { _entryId: entryId });
        card._hass.callWS = () => Promise.resolve({ api_version: version });
        await card._load();
        const text =
          version === 3 ? STRINGS.en.apiTooOld : STRINGS.en.apiTooNew;
        equal(calls.messages.at(-1), [text, true], `API version ${version}`);
        assert(!card._loading, `API version ${version} clears loading`);
      }
    }
  } finally {
    console.warn = originalWarn;
  }
  equal(
    warnings,
    [
      "Spot of Shade card: integration reports API 3, card requires API 4. " +
        "Update the integration.",
      "Spot of Shade card: card script supports API 4, integration reports " +
        "API 5. Hard-reload the page to load the current card script.",
      "Spot of Shade card: integration reports API 3, card requires API 4. " +
        "Update the integration.",
      "Spot of Shade card: card script supports API 4, integration reports " +
        "API 5. Hard-reload the page to load the current card script.",
    ],
    "duo and trio API mismatches warn in the console",
  );
});

Deno.test("card error text methods resolve grid hints for duo and trio", () => {
  const s = STRINGS.en;
  const charge = {
    cell_size: 3,
    azimuth_min: 40,
    azimuth_span: 280,
    elevation_min: -12,
  };
  const discharge = {
    cell_size: 3,
    azimuth_min: 0,
    azimuth_span: 360,
    elevation_min: -90,
  };
  const aligned = { ...discharge, elevation_min: -90 };
  const duo = fakeCard(SpotOfShadeDuoCard.prototype, {
    _config: {
      entity: "sensor.a",
      entity_second: "sensor.b",
      label: "Charge",
    },
  });
  delete duo.card._errorText;
  duo.card._hass.states = {
    "sensor.a": { attributes: { grid: charge } },
    "sensor.b": { attributes: { grid: discharge } },
  };
  equal(
    duo.card._errorText({ code: "grid_mismatch" }),
    [
      s.duoGridAlignIntro(3),
      s.duoGridAlignAzimuth("Charge", 39, 320),
      s.duoGridAlignFooter,
    ].join(" "),
    "duo grid mismatch uses the live config and states",
  );
  equal(
    duo.card._errorText({ code: "location_mismatch" }),
    s.locationMismatch,
    "duo location mismatch",
  );
  equal(
    duo.card._errorText({ code: "same_entry" }),
    s.sameEntry,
    "duo same entry",
  );
  equal(duo.card._errorText({ code: "not_found" }), s.notFound, "duo base");
  duo.card._hass.states = {
    "sensor.a": { attributes: { grid: aligned } },
    "sensor.b": { attributes: { grid: aligned } },
  };
  equal(
    duo.card._errorText({ code: "grid_mismatch" }),
    s.gridMismatch,
    "duo aligned grids fall back to the general mismatch",
  );

  const trio = fakeCard(SpotOfShadeTrioCard.prototype, {
    _config: {
      entity: "sensor.a",
      entity_second: "sensor.b",
      entity_third: "sensor.c",
      label: "Charge",
    },
  });
  delete trio.card._errorText;
  trio.card._hass.states = {
    "sensor.a": { attributes: { grid: charge } },
    "sensor.b": { attributes: { grid: discharge } },
    "sensor.c": { attributes: { grid: aligned } },
  };
  equal(
    trio.card._errorText({ code: "grid_mismatch" }),
    [
      s.trioGridAlignIntro(3),
      s.duoGridAlignAzimuth("Charge", 39, 320),
      s.duoGridAlignFooter,
    ].join(" "),
    "trio grid mismatch uses the live config and states",
  );
  equal(
    trio.card._errorText({ code: "location_mismatch" }),
    s.trioLocationMismatch,
    "trio location mismatch",
  );
  equal(
    trio.card._errorText({ code: "same_entry" }),
    s.trioSameEntry,
    "trio same entry",
  );
  equal(trio.card._errorText({ code: "not_found" }), s.notFound, "trio base");
  trio.card._hass.states = {
    "sensor.a": { attributes: { grid: aligned } },
    "sensor.b": { attributes: { grid: aligned } },
    "sensor.c": { attributes: { grid: aligned } },
  };
  equal(
    trio.card._errorText({ code: "grid_mismatch" }),
    s.trioGridMismatch,
    "trio aligned grids fall back to the general mismatch",
  );
});

Deno.test("resolveEntry and start report missing services", () => {
  const s = STRINGS.en;
  const hass = {
    language: "en",
    states: {
      "sensor.a": { attributes: { entry_id: "e1" } },
      "sensor.b": { attributes: { entry_id: "e2" } },
      "sensor.c": { attributes: { entry_id: "e3" } },
    },
  };
  const single = fakeCard(SpotOfShadeCard.prototype, {
    _hass: hass,
    _config: { entity: "sensor.a" },
  });
  equal(single.card._resolveEntry(), "e1", "single entry id from state");
  single.card._config = { entity: "sensor.missing" };
  equal(single.card._resolveEntry(), null, "single missing entry");
  single.card._config = { entity: "sensor.missing", entry: "fallback" };
  equal(single.card._resolveEntry(), "fallback", "single configured fallback");

  const duo = fakeCard(SpotOfShadeDuoCard.prototype, {
    _hass: hass,
    _config: { entity: "sensor.a", entity_second: "sensor.b" },
    _load: () => {},
  });
  equal(duo.card._resolveEntry(), "e1|e2", "duo entry key");
  duo.card._config = { entity: "sensor.a", entity_second: "sensor.missing" };
  equal(duo.card._resolveEntry(), null, "duo missing second entry");
  duo.card._config = { entity: "sensor.a", entity_second: "" };
  duo.card._start();
  equal(
    duo.calls.messages.at(-1),
    [s.chooseSecond, true],
    "duo start asks for the second service",
  );
  equal(duo.calls.resets, [null], "duo start resets without entry");

  const trio = fakeCard(SpotOfShadeTrioCard.prototype, {
    _hass: hass,
    _config: {
      entity: "sensor.a",
      entity_second: "sensor.b",
      entity_third: "sensor.c",
    },
    _load: () => {},
  });
  equal(trio.card._resolveEntry(), "e1|e2|e3", "trio entry key");
  trio.card._config = { entity: "sensor.a", entity_second: "sensor.b" };
  equal(trio.card._resolveEntry(), null, "trio missing third entry");
  trio.card._config = {
    entity: "sensor.a",
    entity_second: "sensor.b",
    entity_third: "",
  };
  trio.card._start();
  equal(
    trio.calls.messages.at(-1),
    [s.chooseThird, true],
    "trio start asks for the third service",
  );
  equal(trio.calls.resets, [null], "trio start resets without entry");

  const noFirst = fakeCard(SpotOfShadeCard.prototype, {
    _hass: hass,
    _config: { entity: "sensor.missing" },
  });
  noFirst.card._start();
  equal(
    noFirst.calls.messages.at(-1),
    [s.noMarker("sensor.missing"), true],
    "single start reports the missing status sensor",
  );
  equal(noFirst.calls.resets, [null], "single start resets without entry");
});

Deno.test("single card success clears a pending retry timer", async () => {
  const cleared = [];
  const original = globalThis.clearTimeout;
  try {
    globalThis.clearTimeout = (handle) => cleared.push(handle);
    const { card } = fakeCard(SpotOfShadeCard.prototype, {
      _retryTimer: 77,
      _retryAttempt: 3,
      _retryPending: true,
      _decode: () =>
        Promise.resolve({
          maxima: new Uint32Array([1]),
          counts: new Uint16Array([1]),
        }),
    });
    card._hass.callWS = () => Promise.resolve(DATA);
    await card._load(true);
    assert(cleared.includes(77), "old retry timer is cancelled");
    assert(card._retryTimer === null, "timer slot clears on success");
    assert(card._retryAttempt === 0, "backoff resets on success");
    assert(!card._retryPending, "pending retry is cleared on success");
  } finally {
    globalThis.clearTimeout = original;
  }
});

Deno.test("onHass does not restart the same failed entry on every push", () => {
  const starts = [];
  const card = Object.create(SpotOfShadeCard.prototype);
  Object.assign(card, {
    _hass: {
      language: "en",
      states: { "sensor.a": { attributes: { entry_id: "entry" } } },
    },
    _config: { entity: "sensor.a" },
    _entryId: "entry",
    _data: null,
    _start() {
      starts.push("start");
    },
  });
  card._onHass();
  equal(starts, [], "same entry id does not restart");
  card._hass = {
    language: "en",
    states: { "sensor.a": { attributes: { entry_id: "other" } } },
  };
  card._onHass();
  equal(starts, ["start"], "a different entry id starts a new load");
});

Deno.test("duo mismatch clears timers and image tokens", async () => {
  const timers = [];
  const intervals = [];
  const originalTimeout = globalThis.clearTimeout;
  const originalInterval = globalThis.clearInterval;
  try {
    globalThis.clearTimeout = (handle) => timers.push(handle);
    globalThis.clearInterval = (handle) => intervals.push(handle);
    const { card, calls } = fakeCard(SpotOfShadeDuoCard.prototype, {
      _entryId: "e1|e2",
      _data: { old: true },
      _values: { maxima: new Uint32Array([1]), counts: new Uint16Array([1]) },
      _valuesSecond: {
        maxima: new Uint32Array([1]),
        counts: new Uint16Array([1]),
      },
      _imageEntities: ["image.a", "image.b"],
      _lastTokens: ["t1", "t2"],
      _sourceReported: ["r1", "r2"],
      _sunTimer: 11,
      _refreshTimer: 22,
      _sunActive: true,
      _debounce: null,
      _duoCap: { hidden: false, textContent: "old readings" },
      _duoLegend: { hidden: false },
      _mtipPinned: true,
      _mtipFor: { old: true },
    });
    card._hass.callWS = () => Promise.reject({ code: "grid_mismatch" });
    await card._load();
    assert(timers.includes(11), "sun timer cancelled");
    assert(intervals.includes(22), "refresh timer cancelled");
    assert(!card._sunActive, "sun ticks stopped");
    equal(card._imageEntities, [], "image entities cleared");
    equal(card._lastTokens, [], "image tokens cleared");
    equal(card._sourceReported, [null, null], "reported list cleared");
    assert(card._data === null && card._values === null, "data cleared");
    assert(card._duoCap.hidden, "duo readings caption hidden");
    equal(card._duoCap.textContent, "", "duo readings caption cleared");
    assert(card._duoLegend.hidden, "duo legend hidden");
    assert(!card._mtipPinned && card._mtipFor === null, "tooltip cleared");
    equal(calls.retries, 1, "retry remains scheduled");
  } finally {
    globalThis.clearTimeout = originalTimeout;
    globalThis.clearInterval = originalInterval;
  }
});

Deno.test("reconnecting with data requests a fresh load", () => {
  const listeners = [];
  const originalDocument = globalThis.document;
  try {
    globalThis.document = {
      visibilityState: "visible",
      addEventListener: (name) => listeners.push(name),
      removeEventListener: () => {},
      documentElement: null,
      body: null,
    };
    const loads = [];
    const { card } = fakeCard(SpotOfShadeCard.prototype, {
      _resize: { disconnect() {} },
      _themeObserver: null,
      _data: { loaded: true },
      _load: (quiet) => {
        loads.push(quiet);
      },
    });
    card.connectedCallback();
    equal(loads, [true], "reconnect with data loads quietly");
  } finally {
    if (originalDocument === undefined) delete globalThis.document;
    else globalThis.document = originalDocument;
  }
});

Deno.test("detached cards do not start a load", async () => {
  const { card } = fakeCard(SpotOfShadeCard.prototype, {
    isConnected: false,
  });
  let called = false;
  card._hass.callWS = () => {
    called = true;
    return Promise.resolve(DATA);
  };
  await card._load();
  assert(!called, "detached card makes no request");
});

Deno.test("permanent entry errors keep backing off", async () => {
  const timers = [];
  const originalTimeout = globalThis.setTimeout;
  const originalClear = globalThis.clearTimeout;
  try {
    globalThis.setTimeout = (fn, ms) => {
      const timer = { fn, ms };
      timers.push(timer);
      return timer;
    };
    globalThis.clearTimeout = () => {};
    const { card } = fakeCard(SpotOfShadeCard.prototype);
    delete card._resetForEntry;
    delete card._scheduleRetry;
    card._hass.callWS = () => Promise.reject({ code: "unauthorized" });
    await card._load();
    equal(card._retryAttempt, 1, "first failure");
    equal(timers.map((timer) => timer.ms), [5000], "first delay");
    card._retryTimer = null;
    await card._load(true);
    equal(timers.map((timer) => timer.ms).slice(0, 2), [5000, 10000]);
    equal(card._retryAttempt, 2, "backoff continues after reset");
  } finally {
    globalThis.setTimeout = originalTimeout;
    globalThis.clearTimeout = originalClear;
  }
});

Deno.test("reconnect during an open load starts a fresh load", async () => {
  const originalDocument = globalThis.document;
  try {
    globalThis.document = {
      visibilityState: "visible",
      addEventListener: () => {},
      removeEventListener: () => {},
      documentElement: null,
      body: null,
    };
    const requests = [];
    const { card } = fakeCard(SpotOfShadeCard.prototype, {
      _resize: { disconnect() {} },
      _themeObserver: null,
      _data: null,
      _entryId: "entry",
      _sunActive: false,
      _debounce: null,
      _sunTimer: null,
      _refreshTimer: null,
      _mtipPinned: false,
      _mtipFor: null,
      _mtip: { hidden: true },
      _resetForEntry: SpotOfShadeCard.prototype._resetForEntry,
    });
    card._hass.callWS = () => {
      const request = deferred();
      requests.push(request);
      return request.promise;
    };
    card._decode = () =>
      Promise.resolve({
        maxima: new Uint32Array([1]),
        counts: new Uint16Array([1]),
      });
    const first = card._load(true);
    assert(card._loading, "first load in flight");
    assert(requests.length === 1, "first request sent");
    card.isConnected = false;
    card.disconnectedCallback();
    assert(!card._loading, "disconnect releases the loading flag");
    card.isConnected = true;
    card._resize = { disconnect() {} };
    card.connectedCallback();
    equal(requests.length, 2, "reconnect starts a fresh load");
    assert(card._loading, "second load in flight");
    requests[0].resolve(DATA);
    await first;
    assert(card._loading, "stale finally does not clear the new load");
    assert(card._data === null, "stale response ignored");
    requests[1].resolve(DATA);
    for (let i = 0; i < 4; i += 1) await Promise.resolve();
    assert(card._data === DATA, "fresh response stored");
    assert(!card._loading, "fresh load finished");
  } finally {
    if (originalDocument === undefined) delete globalThis.document;
    else globalThis.document = originalDocument;
  }
});

Deno.test("token change during a load keeps a reload scheduled", async () => {
  const timers = [];
  const originalTimeout = globalThis.setTimeout;
  const originalClear = globalThis.clearTimeout;
  const originalDocument = globalThis.document;
  try {
    globalThis.setTimeout = (fn, ms) => {
      const timer = { fn, ms };
      timers.push(timer);
      return timer;
    };
    globalThis.clearTimeout = () => {};
    globalThis.document = { visibilityState: "visible" };
    const request = deferred();
    let calls = 0;
    const { card } = fakeCard(SpotOfShadeCard.prototype, {
      _imageEntity: "image.a",
      _lastToken: "t1",
      _hass: {
        language: "en",
        states: { "image.a": { state: "t1" } },
        callWS: () => {
          calls += 1;
          return request.promise;
        },
      },
    });
    card._decode = () =>
      Promise.resolve({
        maxima: new Uint32Array([1]),
        counts: new Uint16Array([1]),
      });
    const loading = card._load(true);
    card._hass.states["image.a"] = { state: "t2" };
    request.resolve({ ...DATA, image_entity: "image.a" });
    await loading;
    equal(card._lastToken, "t2", "token stored");
    equal(timers.length, 1, "token reload scheduled");
    equal(timers[0].ms, 2000, "debounce delay");
    globalThis.document.visibilityState = "hidden";
    timers[0].fn();
    assert(calls === 1, "hidden debounce does not request");
  } finally {
    globalThis.setTimeout = originalTimeout;
    globalThis.clearTimeout = originalClear;
    if (originalDocument === undefined) delete globalThis.document;
    else globalThis.document = originalDocument;
  }
});

Deno.test("sun timer stops invalidating old ticks", async () => {
  const timers = [];
  const originalTimeout = globalThis.setTimeout;
  const originalClear = globalThis.clearTimeout;
  const originalDocument = globalThis.document;
  try {
    globalThis.setTimeout = (fn, ms) => {
      const timer = { fn, ms };
      timers.push(timer);
      return timer;
    };
    globalThis.clearTimeout = () => {};
    globalThis.document = { visibilityState: "visible" };
    const tick = deferred();
    const { card } = fakeCard(SpotOfShadeCard.prototype, {
      _sunTimer: null,
      _sunActive: true,
      _sunGeneration: 0,
      _sunTick: () => tick.promise,
    });
    card._scheduleSunTick();
    equal(timers.length, 1, "sun timer scheduled");
    timers[0].fn();
    card._stopTimers();
    tick.resolve();
    for (let i = 0; i < 4; i += 1) await Promise.resolve();
    equal(timers.length, 1, "stopped timer does not schedule another");
    const { card: detached } = fakeCard(SpotOfShadeCard.prototype, {
      isConnected: false,
    });
    let called = false;
    detached._hass.callWS = () => {
      called = true;
      return Promise.resolve({});
    };
    await detached._sunTickMany(["e1"]);
    assert(!called, "detached sun batch makes no request");
  } finally {
    globalThis.setTimeout = originalTimeout;
    globalThis.clearTimeout = originalClear;
    if (originalDocument === undefined) delete globalThis.document;
    else globalThis.document = originalDocument;
  }
});
