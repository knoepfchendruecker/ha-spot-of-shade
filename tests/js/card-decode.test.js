// Decoding of the card payload, run with `deno test --no-lock tests/js`.
// The backend encodes maxima as uint32 and counts as uint16 in little-endian
// order, zlib-compressed and base64-encoded; these tests pin that contract.

import {
  decodeChannels,
  decodeValues
} from "../../custom_components/spot_of_shade/www/src/decode.js";
import {
  STRINGS
} from "../../custom_components/spot_of_shade/www/src/strings.js";

const s = STRINGS.en;
const GRID = { columns: 2, rows: 2 };
const SENTINEL = 0xffffffff;

function equal(actual, expected, message) {
  if (JSON.stringify(actual) !== JSON.stringify(expected)) {
    throw new Error(
      `${message}: expected ${JSON.stringify(expected)}, got ${JSON.stringify(actual)}`,
    );
  }
}

async function rejects(promise, message, expected) {
  try {
    await promise;
  } catch (error) {
    if (error.message !== expected) {
      throw new Error(
        `${message}: expected ${JSON.stringify(expected)}, got ${
          JSON.stringify(error.message)
        }`,
      );
    }
    return;
  }
  throw new Error(`${message}: expected the call to reject`);
}

async function compress(bytes) {
  const stream = new Blob([bytes]).stream().pipeThrough(
    new CompressionStream("deflate"),
  );
  const packed = new Uint8Array(await new Response(stream).arrayBuffer());
  let binary = "";
  for (const byte of packed) binary += String.fromCharCode(byte);
  return btoa(binary);
}

function pack(columns, rows, maxima, counts) {
  const cells = columns * rows;
  const bytes = new Uint8Array(cells * 6);
  const view = new DataView(bytes.buffer);
  for (let index = 0; index < cells; index += 1) {
    view.setUint32(index * 4, maxima[index] ?? 0, true);
    view.setUint16(cells * 4 + index * 2, counts[index] ?? 0, true);
  }
  return bytes;
}

async function valuesFor(
  columns,
  rows,
  maxima,
  counts,
  overrides = {},
) {
  const bytes = pack(columns, rows, maxima, counts);
  return {
    codec: "u32u16-zlib-b64",
    cells: columns * rows,
    sentinel: SENTINEL,
    max_count: 10,
    payload: await compress(bytes),
    ...overrides,
  };
}

Deno.test("decodeValues reads little-endian maxima and counts", async () => {
  const values = await valuesFor(
    2,
    2,
    [5, 0, SENTINEL, 300],
    [1, 7, 0, 3],
  );
  const decoded = await decodeValues(GRID, values, s);
  equal([...decoded.maxima], [5, 0, SENTINEL, 300], "maxima");
  equal([...decoded.counts], [1, 7, 0, 3], "counts");
  equal(decoded.sentinel, SENTINEL, "sentinel");
});

Deno.test("decodeValues refuses a malformed payload", async () => {
  const base = await valuesFor(2, 2, [5, 0, SENTINEL, 300], [1, 7, 0, 3]);
  await rejects(
    decodeValues(GRID, { ...base, codec: "u32-zlib-b64" }, s),
    "unknown codec",
    s.unknownFormat,
  );
  await rejects(
    decodeValues(GRID, { ...base, cells: 3 }, s),
    "cell count",
    s.cellCount,
  );
  for (const sentinel of [-1, 0x100000000, 1.5, "x"]) {
    await rejects(
      decodeValues(GRID, { ...base, sentinel }, s),
      `sentinel ${sentinel}`,
      s.unknownFormat,
    );
  }
  for (const maxCount of [0, 0x10000, 1.5]) {
    await rejects(
      decodeValues(GRID, { ...base, max_count: maxCount }, s),
      `max_count ${maxCount}`,
      s.unknownFormat,
    );
  }
  const tooMany = await valuesFor(1, 1, [5], [11]);
  await rejects(
    decodeValues({ columns: 1, rows: 1 }, tooMany, s),
    "count above max_count",
    s.unknownFormat,
  );
  const short = new Uint8Array(5);
  const shortValues = await valuesFor(1, 1, [0], [0]);
  await rejects(
    decodeValues(
      { columns: 1, rows: 1 },
      { ...shortValues, payload: await compress(short) },
      s,
    ),
    "short payload",
    s.payloadLength,
  );
  const long = new Uint8Array(7);
  await rejects(
    decodeValues(
      { columns: 1, rows: 1 },
      { ...shortValues, payload: await compress(long) },
      s,
    ),
    "long payload",
    s.payloadLength,
  );
});

Deno.test("decodeValues needs DecompressionStream", async () => {
  const values = await valuesFor(1, 1, [5], [1]);
  const original = globalThis.DecompressionStream;
  try {
    delete globalThis.DecompressionStream;
    await rejects(
      decodeValues({ columns: 1, rows: 1 }, values, s),
      "missing decompression",
      s.uncompressable,
    );
  } finally {
    globalThis.DecompressionStream = original;
  }
});

Deno.test("decodeChannels decodes the expected channel count", async () => {
  const one = await valuesFor(1, 1, [5], [1]);
  const two = await valuesFor(1, 1, [8], [2]);
  const grid = { columns: 1, rows: 1 };
  const decoded = await decodeChannels(
    grid,
    [{ values: one }, { values: two }],
    2,
    s,
  );
  equal(decoded.length, 2, "channel count");
  equal([decoded[0].maxima[0], decoded[1].maxima[0]], [5, 8], "values");
  await rejects(
    decodeChannels(grid, [{ values: one }], 2, s),
    "too few channels",
    s.unknownFormat,
  );
  await rejects(
    decodeChannels(grid, [{ values: one }, { values: two }], 3, s),
    "too many channels",
    s.unknownFormat,
  );
});
