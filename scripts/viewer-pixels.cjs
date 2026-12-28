// Reads a PNG screenshot and reports how much of one rectangle differs from its most common colour.
// A blank viewer is one colour, so its share is 0. Used by smoke-resume.cjs to check the 3D view draws.
// Only 8-bit, non-interlaced RGB or RGBA PNGs are read; anything else is an error, not a guess.
const fs = require("node:fs");
const zlib = require("node:zlib");

function decodePng(file) {
  const buf = fs.readFileSync(file);
  if (buf.readUInt32BE(0) !== 0x89504e47) throw new Error("not a PNG");
  let pos = 8, width = 0, height = 0, channels = 0;
  const idat = [];
  while (pos < buf.length) {
    const len = buf.readUInt32BE(pos), type = buf.toString("ascii", pos + 4, pos + 8), data = buf.subarray(pos + 8, pos + 8 + len);
    if (type === "IHDR") {
      width = data.readUInt32BE(0); height = data.readUInt32BE(4);
      if (data[8] !== 8 || data[12] !== 0) throw new Error(`unsupported PNG: bit depth ${data[8]}, interlace ${data[12]}`);
      channels = { 2: 3, 6: 4 }[data[9]];
      if (!channels) throw new Error(`unsupported PNG colour type ${data[9]}`);
    } else if (type === "IDAT") idat.push(data);
    else if (type === "IEND") break;
    pos += 12 + len;
  }
  const raw = zlib.inflateSync(Buffer.concat(idat));
  const stride = width * channels;
  const out = Buffer.alloc(stride * height);
  for (let y = 0; y < height; y++) {
    const filter = raw[y * (stride + 1)], line = raw.subarray(y * (stride + 1) + 1, (y + 1) * (stride + 1));
    for (let x = 0; x < stride; x++) {
      const a = x >= channels ? out[y * stride + x - channels] : 0;
      const b = y > 0 ? out[(y - 1) * stride + x] : 0;
      const c = x >= channels && y > 0 ? out[(y - 1) * stride + x - channels] : 0;
      let v = line[x];
      if (filter === 1) v += a;
      else if (filter === 2) v += b;
      else if (filter === 3) v += (a + b) >> 1;
      else if (filter === 4) { const p = a + b - c, pa = Math.abs(p - a), pb = Math.abs(p - b), pc = Math.abs(p - c); v += pa <= pb && pa <= pc ? a : pb <= pc ? b : c; }
      else if (filter !== 0) throw new Error(`unknown PNG filter ${filter}`);
      out[y * stride + x] = v & 255;
    }
  }
  return { width, height, channels, pixels: out };
}

// rect is in CSS pixels; scale is the device pixel ratio of the screenshot.
function differingShare(file, rect, scale = 1) {
  const img = decodePng(file);
  const x0 = Math.max(0, Math.floor(rect.x * scale)), y0 = Math.max(0, Math.floor(rect.y * scale));
  const x1 = Math.min(img.width, Math.ceil((rect.x + rect.w) * scale)), y1 = Math.min(img.height, Math.ceil((rect.y + rect.h) * scale));
  if (x1 <= x0 || y1 <= y0) throw new Error(`the viewer area is outside the screenshot (${img.width}x${img.height})`);
  const colours = new Map();
  const at = (x, y) => { const i = (y * img.width + x) * img.channels; return (img.pixels[i] << 16) | (img.pixels[i + 1] << 8) | img.pixels[i + 2]; };
  const total = (x1 - x0) * (y1 - y0);
  for (let y = y0; y < y1; y++) for (let x = x0; x < x1; x++) { const c = at(x, y); colours.set(c, (colours.get(c) || 0) + 1); }
  let mode = 0, best = -1;
  for (const [c, n] of colours) if (n > best) { best = n; mode = c; }
  return { share: (total - best) / total, colours: colours.size, width: x1 - x0, height: y1 - y0 };
}

module.exports = { decodePng, differingShare };
