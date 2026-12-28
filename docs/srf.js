// Sony DSC-F828 .SRF reader for the browser (and node): decryption after dcraw's sony_load_raw / sony_decrypt
// (D. Coffin, public domain), TIFF/EXIF metadata and the embedded JPEG preview.
// Output: raw_image_visible as LibRaw (2460 x 3287); black = median of the masked columns (LibRaw: mean, see below).

const RAW_W = 3360, RAW_H = 2460, DATA_OFFSET = 862144, LEFT = 6, VIS_W = 3287, WHITE = 16368;
export const PATTERN = [[3, 0], [2, 1]];          // colours R,G,B,E = 0..3; row 0: E R, row 1: B G (visible frame)
export const DESC = 'RGBE';

function decryptor(key) {
  const pad = new Uint32Array(128); let p = 0;
  key >>>= 0;
  for (p = 0; p < 4; p++) { key = (Math.imul(key, 48828125) + 1) >>> 0; pad[p] = key; }
  pad[3] = (pad[3] << 1 | (pad[0] ^ pad[2]) >>> 31) >>> 0;
  for (p = 4; p < 127; p++) pad[p] = ((pad[p - 4] ^ pad[p - 2]) << 1 | (pad[p - 3] ^ pad[p - 1]) >>> 31) >>> 0;
  p = 127;
  // XOR big-endian 32-bit words of dv[off .. off + 4n) in place; the pad stream continues across calls
  return (dv, off, n) => {
    for (let i = 0; i < n; i++) {
      p++; const v = (pad[p & 127] ^ pad[(p + 64) & 127]) >>> 0; pad[(p - 1) & 127] = v;
      const o = off + 4 * i; dv.setUint32(o, (dv.getUint32(o, false) ^ v) >>> 0, false);
    }
  };
}

function tiff(buf) {
  const dv = new DataView(buf), le = dv.getUint16(0) === 0x4949;
  const u16 = o => dv.getUint16(o, le), u32 = o => dv.getUint32(o, le);
  const SZ = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 7: 1, 9: 4, 10: 8};
  function ifd(off) {
    const n = u16(off), t = {};
    for (let i = 0; i < n; i++) {
      const e = off + 2 + 12 * i, tag = u16(e), typ = u16(e + 2), cnt = u32(e + 4), sz = (SZ[typ] || 1) * cnt;
      const vo = sz > 4 ? u32(e + 8) : e + 8, val = [];
      if (typ === 2) { let s = ''; for (let k = 0; k < cnt; k++) { const c = dv.getUint8(vo + k); if (!c) break; s += String.fromCharCode(c); } t[tag] = s.trim(); continue; }
      for (let k = 0; k < Math.min(cnt, 64); k++) {
        if (typ === 3) val.push(u16(vo + 2 * k)); else if (typ === 4 || typ === 9) val.push(u32(vo + 4 * k));
        else if (typ === 5 || typ === 10) { const a = u32(vo + 8 * k), b = u32(vo + 8 * k + 4); val.push(typ === 10 ? (a | 0) / (b | 0) : a / b); }
        else val.push(dv.getUint8(vo + k));
      }
      t[tag] = cnt === 1 ? val[0] : val;
    }
    return {t, next: u32(off + 2 + 12 * n)};
  }
  const i0 = ifd(u32(4)), ex = i0.t[0x8769] ? ifd(i0.t[0x8769]).t : {}, i1 = i0.next ? ifd(i0.next).t : {};
  return {ifd0: i0.t, exif: ex, ifd1: i1};
}

const LIGHT = {1: 'daylight', 2: 'fluorescent', 3: 'tungsten', 4: 'flash', 9: 'daylight', 10: 'cloudy', 11: 'shade',
  12: 'fluorescent', 13: 'fluorescent', 14: 'fluorescent', 15: 'fluorescent', 17: 'tungsten'};

export function readMeta(buf) {
  const {ifd0, exif, ifd1} = tiff(buf);
  if (ifd0[0x110] !== 'DSC-F828') throw new Error('not a Sony DSC-F828 raw (' + (ifd0[0x110] || 'unknown camera') + ')');
  const t = exif[0x829a], dto = exif[0x9003] || '';
  return {
    make: ifd0[0x10f], model: ifd0[0x110], date: dto ? dto.slice(0, 10).replace(/:/g, '-') + dto.slice(10, 16) : '', dateExif: dto || '',
    shutter: t ? (t < 0.5 ? '1/' + Math.round(1 / t) : String(+t.toFixed(2))) : '', f: exif[0x829d] ? +exif[0x829d].toFixed(1) : '',
    slow: t >= .039,                        // 1/25 s or longer: the camera takes a dark frame off, which adds shadow noise
    iso: exif[0x8827] || '', focal: exif[0x920a] ? +exif[0x920a].toFixed(1) : null,
    ec: exif[0x9204] ? (exif[0x9204] > 0 ? '+' : '') + (+exif[0x9204].toFixed(1)) : '',
    wb: LIGHT[exif[0x9208]] || null,        // camera WB setting (LightSource); Auto stores none
    thumb: ifd1[0x201] && ifd1[0x202] ? [ifd1[0x201], ifd1[0x202]] : null,
    focal35: exif[0xa405] || (exif[0x920a] ? Math.round(exif[0x920a] * 3.94) : ''),   // F828: 7.1-51 mm = 28-200 mm eq.
    program: {1: 'Manual', 2: 'Program', 3: 'Aperture priority', 4: 'Shutter priority'}[exif[0x8822]] || '',
    metering: {1: 'Average', 2: 'Centre-weighted', 3: 'Spot', 5: 'Multi-segment'}[exif[0x9207]] || '',
    flash: exif[0x9209] === undefined ? '' : exif[0x9209] & 1 ? 'Flash fired' : 'No flash',
    size: VIS_W + ' × ' + RAW_H,
  };
}

export function thumbBlob(buf, meta) {
  return meta.thumb ? new Blob([new Uint8Array(buf, meta.thumb[0], meta.thumb[1])], {type: 'image/jpeg'}) : null;
}

// -> {raw: Uint16Array(H*W) visible, W, H, black[4], white, pattern}
export function decode(buf) {
  if (buf.byteLength < DATA_OFFSET + RAW_W * RAW_H * 2) throw new Error('file too short: not an F828 SRF, or damaged');
  const dv = new DataView(buf);
  const b = dv.getUint8(200896); let key = dv.getUint32(200896 + b * 4, false);
  const head = new DataView(buf.slice(164600, 164640));
  decryptor(key)(head, 0, 10);
  key = 0; for (let i = 26; i-- > 22;) key = (key << 8 | head.getUint8(i)) >>> 0;
  const data = new DataView(buf.slice(DATA_OFFSET, DATA_OFFSET + RAW_W * RAW_H * 2));
  const dec = decryptor(key);              // started on row 0, continued over all rows (dcraw: start = !row)
  dec(data, 0, RAW_W * RAW_H / 2);
  const full = new Uint16Array(RAW_W * RAW_H);
  for (let i = 0; i < full.length; i++) { const v = data.getUint16(2 * i, false); if (v >> 14) throw new Error('raw data error (damaged file?)'); full[i] = v; }
  // black per CFA colour: MEDIAN of the masked columns right of the image, [LEFT + VIS_W, RAW_W - 17). LibRaw takes
  // the mean, and a few of those columns catch light in bright frames: its R/G black grew with exposure, blue shadows.
  const hist = [0, 1, 2, 3].map(() => new Uint32Array(16384)), n = [0, 0, 0, 0];
  for (let r = 0; r < RAW_H; r++) for (let c = LEFT + VIS_W; c < RAW_W - 17; c++) {
    const col = PATTERN[r & 1][((c - LEFT) % 2 + 2) % 2]; hist[col][full[r * RAW_W + c]]++; n[col]++;
  }
  const black = hist.map((h, k) => { let acc = 0, v = 0; while (acc + h[v] <= n[k] / 2) acc += h[v++]; return v; });
  const raw = new Uint16Array(RAW_H * VIS_W);
  for (let r = 0; r < RAW_H; r++) raw.set(full.subarray(r * RAW_W + LEFT, r * RAW_W + LEFT + VIS_W), r * VIS_W);
  return {raw, W: VIS_W, H: RAW_H, black, white: WHITE, pattern: PATTERN};
}
