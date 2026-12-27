// Payload decoding shared by the single, duo and trio cards.

export async function decodeValues(grid, values, s) {
  if (!("DecompressionStream" in globalThis)) {
    throw new Error(s.uncompressable);
  }
  if (values?.codec !== "u32u16-zlib-b64") {
    throw new Error(s.unknownFormat);
  }
  const cells = values.cells;
  if (cells !== grid.columns * grid.rows) {
    throw new Error(s.cellCount);
  }
  const sentinel = Number(values.sentinel);
  const maxCount = Number(values.max_count);
  if (
    !Number.isInteger(sentinel) ||
    sentinel < 0 ||
    sentinel > 0xffffffff ||
    !Number.isInteger(maxCount) ||
    maxCount <= 0 ||
    maxCount > 0xffff
  ) {
    throw new Error(s.unknownFormat);
  }
  const raw = Uint8Array.from(atob(values.payload), (c) => c.charCodeAt(0));
  const stream = new Blob([raw]).stream().pipeThrough(
    new DecompressionStream("deflate")
  );
  const buffer = await new Response(stream).arrayBuffer();
  if (buffer.byteLength !== cells * 6) {
    throw new Error(s.payloadLength);
  }
  const view = new DataView(buffer);
  const maxima = new Uint32Array(cells);
  const counts = new Uint16Array(cells);
  for (let index = 0; index < cells; index += 1) {
    maxima[index] = view.getUint32(index * 4, true);
    counts[index] = view.getUint16(cells * 4 + index * 2, true);
    if (counts[index] > maxCount) throw new Error(s.unknownFormat);
  }
  return { maxima, counts, sentinel };
}

export async function decodeChannels(grid, channels, expected, s) {
  if (channels.length !== expected) throw new Error(s.unknownFormat);
  const result = [];
  for (const channel of channels) {
    result.push(await decodeValues(grid, channel.values, s));
  }
  return result;
}
