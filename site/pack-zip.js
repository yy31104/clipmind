"use strict";
// Only the single-root, single-disk archives written by clipmind.handoff.
// No extraction to disk. ZIP64 and repacked archives can use the folder reader.
// Format: PKWARE APPNOTE sections 4.3.7, 4.3.12 and 4.3.16.
const ClipMindZip = (() => {
  const MiB = 1024 * 1024;
  const decoder = new TextDecoder("utf-8", {fatal: true});
  const table = Uint32Array.from({length: 256}, (_, n) => {
    for (let j = 0; j < 8; j++) n = (n >>> 1) ^ ((n & 1) ? 0xedb88320 : 0);
    return n;
  });

  function check(condition) {
    if (!condition) throw new Error("Invalid or unsupported ZIP. Unzip the original export and open its pack folder.");
  }

  async function header(file, offset, length) {
    check(offset >= 0 && offset + length <= file.size);
    const data = await file.slice(offset, offset + length).arrayBuffer();
    const view = new DataView(data);
    return {
      u16: at => view.getUint16(at, true),
      u32: at => view.getUint32(at, true),
      text: (at, size) => decoder.decode(new Uint8Array(data, at, size)),
    };
  }

  async function read(file, centralAt, entry) {
    const {path, offset, method, flags, size, packed, crc, nameSize} = entry;
    check(size <= 64 * MiB && packed <= 65 * MiB);
    const local = await header(file, offset, 30 + nameSize);
    check(local.u32(0) === 0x04034b50 && local.u16(6) === flags &&
      local.u16(8) === method && local.u32(14) === crc && local.u32(18) === packed &&
      local.u32(22) === size && local.u16(26) === nameSize && local.text(30, nameSize) === path);
    const start = offset + 30 + nameSize + local.u16(28);
    check(start + packed <= centralAt);
    let stream = file.slice(start, start + packed).stream();
    if (method === 8) {
      try {
        stream = stream.pipeThrough(new DecompressionStream("deflate-raw"));
      } catch {
        throw new Error("This browser cannot read compressed ZIPs. Unzip the file and open its pack folder.");
      }
    }
    const reader = stream.getReader();
    const bytes = new Uint8Array(size);
    let position = 0, sum = 0xffffffff;
    try {
      while (true) {
        const {value, done} = await reader.read();
        if (done) break;
        // Bound actual output, even if a damaged directory understates it.
        check(position + value.length <= size);
        bytes.set(value, position);
        for (let i = 0; i < value.length; i++) sum = table[(sum ^ value[i]) & 255] ^ (sum >>> 8);
        position += value.length;
      }
    } finally { await reader.cancel().catch(() => {}); }
    if (position !== size || (~sum >>> 0) !== crc)
      throw new Error("ZIP checksum mismatch. Try a fresh export.");
    return bytes;
  }

  async function open(file) {
    const end = await header(file, file.size - 22, 22);
    const count = end.u16(10), length = end.u32(12), at = end.u32(16);
    check(end.u32(0) === 0x06054b50 && end.u32(4) === 0 && end.u16(8) === count &&
      count > 0 && count < 0xffff && length <= 8 * MiB && at + length === file.size - 22 &&
      end.u16(20) === 0);
    const dir = await header(file, at, length);
    const files = new Map();
    let pos = 0, root;
    for (let i = 0; i < count; i++) {
      check(pos + 46 <= length && dir.u32(pos) === 0x02014b50);
      const nameSize = dir.u16(pos + 28);
      const next = pos + 46 + nameSize + dir.u16(pos + 30) + dir.u16(pos + 32);
      check(nameSize > 0 && nameSize <= 2048 && next <= length && dir.u16(pos + 34) === 0);
      const path = dir.text(pos + 46, nameSize);
      const entry = {
        path, nameSize, flags: dir.u16(pos + 8), method: dir.u16(pos + 10),
        crc: dir.u32(pos + 16), packed: dir.u32(pos + 20), size: dir.u32(pos + 24),
        offset: dir.u32(pos + 42),
      };
      check((entry.flags & ~0x800) === 0 && [0, 8].includes(entry.method) && entry.offset < at);
      pos = next;
      const parts = path.split("/");
      root ??= parts[0];
      check(root && root === parts[0] && parts.length > 1 && !/[\\:\u0000]/.test(path) &&
        !parts.some(part => part === ".." || part === "."));
      if (path.endsWith("/")) continue;
      const relative = parts.slice(1).join("/");
      check(!files.has(relative) && !parts.includes(""));
      // Save only metadata. Inflate an image when it is selected.
      files.set(relative, {
        size: entry.size,
        text: async () => decoder.decode(await read(file, at, entry)),
        image: async () => new Blob([await read(file, at, entry)], {
          type: /\.png$/i.test(path) ? "image/png" : "image/jpeg",
        }),
      });
    }
    check(pos === length);
    return files;
  }
  return {open};
})();
