// The 4-channel 2x decoder: port of scripts/decoder.py (explained there). Raw mosaic (R G B E as the sensor recorded them) ->
// the DNG's 3 channels at 2x; demosaic, denoise and 2x in one network, trained for this camera (models/README.md).
import {alone, load, pause, tensor} from './denoise.js?v=81';
import {LUM, RAW, DECODED, lumps, lumpRow, gauss} from './blotch.js?v=81';

export const NAME = '4-channel decoder 3';                // written in the DNG; the same as scripts/decoder.py
const URL_ = new URL('models/decoder_x2.onnx?v=3', import.meta.url).href, TILE = 576, OVL = 32;
const reflect = (i, n) => { while (i < 0 || i >= n) i = i < 0 ? -i : 2 * (n - 1) - i; return i; }, rest = pause;
const starts = n => { const s = []; for (let i = 0; i <= n - TILE; i += TILE - 2 * OVL) s.push(i); if (s[s.length - 1] !== n - TILE) s.push(n - TILE); return s; };
// the sensor's noise as measured, see decoder.py: electrons at clip, read noise as a share of clip; and what the network is told (0, 0 at ISO 64)
const ISOS = [64, 100, 200, 400, 800], FULL = [7625, 5284, 2856, 1554, 898], READ = [.0008, .00117, .0022, .0042, .0080];
export function noise(iso, slow) {
  const l = Math.log2, x = Math.min(800, Math.max(64, iso)), i = Math.min(3, ISOS.findLastIndex(v => v <= x)), t = l(x / ISOS[i]) / l(ISOS[i + 1] / ISOS[i]), at = v => v[i] * (v[i + 1] / v[i]) ** t;
  return [at(FULL), at(READ) * (slow ? Math.SQRT2 : 1)];
}
let S = null;
async function run(t, m, l) { for (;;) {
  const o = (await S.s.run({m, d: t, l}))[S.s.outputNames[0]].data; let sum = 0; for (let i = 0; i < o.length; i++) sum += o[i];
  if (S.backend === 'webgpu' && !Number.isFinite(sum)) { S = await load(URL_, 'wasm'); continue; } return o; } }

// cubic B-spline coefficients of a (w x h x 3), in place: scipy spline_filter(order 3, mode 'nearest')
function spline(a, w, h) {
  const z = Math.sqrt(3) - 2, e = z / (z - 1), W = 3 * w, s = new Float64Array(W), far = n => Math.min(n, 24);
  for (let i = 0; i < a.length; i++) a[i] *= 36;
  for (let y = 0; y < h; y++) for (let k = 0; k < 3; k++) { const o = y * W + k, end = o + W - 3; let v = 0; for (let i = far(w) - 1; i >= 0; i--) v = z * (v + a[o + 3 * i]);      // left edge, mirrored
    v += a[o]; a[o] = v; for (let i = o + 3; i <= end; i += 3) a[i] = v = a[i] + z * v; a[end] = v *= e; for (let i = end - 3; i >= o; i -= 3) a[i] = v = z * (v - a[i]); }
  for (let y = far(h) - 1; y >= 0; y--) for (let i = 0, o = y * W; i < W; i++) s[i] = z * (s[i] + a[o + i]);
  for (let i = 0; i < W; i++) a[i] = s[i] += a[i];
  for (let y = 1, o = W; y < h; y++, o += W) for (let i = 0; i < W; i++) a[o + i] = s[i] = a[o + i] + z * s[i];
  for (let i = 0, o = (h - 1) * W; i < W; i++) a[o + i] = s[i] *= e;
  for (let y = h - 2; y >= 0; y--) for (let i = 0, o = y * W; i < W; i++) a[o + i] = s[i] = z * (s[i] - a[o + i]);
}
// 2x of a (w x h x 3), pixel centres kept -> row(Y, out): one row of it; order 1 or 3. The rows are asked for downwards.
export function doubler(a, w, h, order = 1) {
  if (order === 3) { a = new Float32Array(a); spline(a, w, h); }
  const B = t => order === 3 ? [(1 - t) ** 3 / 6, (4 - 6 * t * t + 3 * t ** 3) / 6, (4 - 6 * (1 - t) ** 2 + 3 * (1 - t) ** 3) / 6, t ** 3 / 6] : [0, 1 - t, t, 0], K = [B(.75), B(.25)], W = 6 * w, had = new Map();
  const wide = y => { y = Math.min(h - 1, Math.max(0, y)); let r = had.get(y); if (r) return r; if (had.size > 5) had.delete(had.keys().next().value); r = new Float32Array(W); const o = y * w * 3;
    const at = j => o + 3 * Math.min(w - 1, Math.max(0, j));
    for (let c = 0; c < 2; c++) { const [p, q, s, t] = K[c]; for (let X = c; X < 2 * w; X += 2) { const i = (X >> 1) - 1 + c, a0 = at(i - 1), a1 = at(i), a2 = at(i + 1), a3 = at(i + 2), x = 3 * X;
      r[x] = p * a[a0] + q * a[a1] + s * a[a2] + t * a[a3]; r[x + 1] = p * a[a0 + 1] + q * a[a1 + 1] + s * a[a2 + 1] + t * a[a3 + 1]; r[x + 2] = p * a[a0 + 2] + q * a[a1 + 2] + s * a[a2 + 2] + t * a[a3 + 2]; } }
    had.set(y, r); return r; };
  return (Y, out) => { const [p, q, s, t] = K[Y & 1], i = (Y >> 1) - (Y & 1 ? 0 : 1), a0 = wide(i - 1), a1 = wide(i), a2 = wide(i + 1), a3 = wide(i + 2); for (let j = 0; j < W; j++) out[j] = p * a0[j] + q * a1[j] + s * a2[j] + t * a3[j]; };
}
// scipy uniform_filter(5, mode 'nearest')
function box5(a, w, h) {
  const t = new Float64Array(w * h), o = new Float32Array(w * h), c = (v, n) => Math.min(n - 1, Math.max(0, v));
  for (let y = 0; y < h; y++) { const r = [-2, -1, 0, 1, 2].map(d => c(y + d, h) * w); for (let x = 0, p = y * w; x < w; x++, p++) t[p] = a[r[0] + x] + a[r[1] + x] + a[r[2] + x] + a[r[3] + x] + a[r[4] + x]; }
  for (let y = 0; y < h; y++) for (let x = 0, p = y * w; x < w; x++) o[p + x] = (t[p + c(x - 2, w)] + t[p + c(x - 1, w)] + t[p + x] + t[p + c(x + 1, w)] + t[p + c(x + 2, w)]) / 25;
  return o;
}
const cfa = (y, x) => (y & 1) === (x & 1) ? 1 : y & 1 ? 2 : 0;      // as the sensor: G R / B G
export const MARGIN = blotch => blotch > 0 ? 128 : 2 * OVL;      // sensor pixels a part needs around it

// d: the opened raw; e: its plain demosaic, w x h x 3, white-balanced (clipped neutral = 1), for the part whose top left is x0, y0 (even; sizes even)
// bright: filled with the brightness of every 2x pixel (LUM), for sharpening
// -> Float32 at 2x, white-balanced: 3 channels, or with bayer the one each pixel of a Bayer DNG holds
export function decode(...a) { return alone(() => decodeRun(...a)); }
async function decodeRun(d, e, {x0 = 0, y0 = 0, w, h}, n, p, {luma = 1, chroma = 1, blotch = 0, iso = 64, slow = false, bayer = false, bright = null, blur = gauss, progress} = {}) {
  S = S || await load(URL_); const [fw, rd] = noise(iso, slow), lv = tensor(Float32Array.of(Math.log2(FULL[0] / fw) / 3, Math.log2(rd / READ[0]) / 3), [1, 2]);
  const Hp = Math.max(TILE, h + 2 * OVL), Wp = Math.max(TILE, w + 2 * OVL), ys = starts(Hp), xs = starts(Wp), T2 = 2 * TILE, o2 = 2 * OVL, W2 = 2 * w, H2 = 2 * h, half = TILE / 2, P = TILE * TILE, Q = T2 * T2, ch = bayer ? 1 : 3;
  const {raw, W, black, white, pattern} = d, sc = black.map((b, k) => 1 / (white - b) / n[k]), at = []; for (let y = 0; y < 2; y++) for (let x = 0; x < 2; x++) at[pattern[y][x]] = [y, x];
  const f = new Float32Array(T2).fill(1); for (let i = 0; i < o2; i++) f[i] = f[T2 - 1 - i] = (i + 1) / (o2 + 1);
  const sum = (m, v) => { const s = new Float32Array(2 * m); for (const a of v) for (let i = 0; i < T2; i++) s[2 * a + i] += f[i]; return s; }, wy = sum(Hp, ys), wx = sum(Wp, xs);
  const out = new Float32Array(W2 * H2 * ch), low = new Float32Array(w * h * 3), acc = new Float32Array(T2 * W2 * 3), tiles = ys.length * xs.length; let k = 0;
  const bufs = [0, 1].map(() => [new Float32Array(P), new Float32Array(3 * P)]), start = i => {      // tile i goes to the graphics chip while the one before is added up; two sets of buffers
    const Y0 = ys[Math.floor(i / xs.length)], X0 = xs[i % xs.length], [m, t] = bufs[i & 1];
    for (let c = 0; c < 4; c++) for (let i = 0; i < half; i++) { const sy = y0 + reflect(Y0 + 2 * i + at[c][0] - OVL, h); for (let j = 0; j < half; j++) m[(c * half + i) * half + j] = (raw[sy * W + x0 + reflect(X0 + 2 * j + at[c][1] - OVL, w)] - black[c]) * sc[c]; }
    for (let y = 0; y < TILE; y++) { const sy = reflect(Y0 + y - OVL, h) * w; for (let x = 0; x < TILE; x++) { const s = (sy + reflect(X0 + x - OVL, w)) * 3, i = y * TILE + x; t[i] = e[s]; t[P + i] = e[s + 1]; t[2 * P + i] = e[s + 2]; } }
    const o = run(tensor(t, [1, 3, TILE, TILE]), tensor(m, [1, 4, half, half]), lv); o.catch(() => {}); return o; };
  let going = start(0);
  for (let r = 0; r < ys.length; r++) {
    const top = 2 * ys[r] - o2;
    for (const X0 of xs) {
      const o = await going, left = 2 * X0 - o2; if (++k < tiles) going = start(k);
      for (let y = Math.max(0, -top); y < T2 && top + y < H2; y++) for (let x = Math.max(0, -left); x < T2 && left + x < W2; x++) { const g = f[y] * f[x], i = y * T2 + x, j = (y * W2 + left + x) * 3; acc[j] += o[i] * g; acc[j + 1] += o[Q + i] * g; acc[j + 2] += o[2 * Q + i] * g; }
      if (progress) progress(k, tiles); await rest();
    }
    const done = r + 1 < ys.length ? 2 * (ys[r + 1] - ys[r]) : T2;      // rows no later tile touches
    for (let y = Math.max(0, -top); y < done && top + y < H2; y++) { const Y = top + y; for (let X = 0, i = y * W2 * 3; X < W2; X++, i += 3) { const g = 1 / (wy[Y + o2] * wx[X + o2]), l = ((Y >> 1) * w + (X >> 1)) * 3, j = Y * W2 + X;
      for (let c = 0; c < 3; c++) { const v = acc[i + c] * g; low[l + c] += v / 4; if (!bayer) out[j * 3 + c] = v; } if (bayer) out[j] = acc[i + cfa(Y, X)] * g; if (bright) bright[j] = (LUM[0] * acc[i] + LUM[1] * acc[i + 1] + LUM[2] * acc[i + 2]) * g; } }
    acc.copyWithin(0, done * W2 * 3); acc.fill(0, (T2 - done) * W2 * 3);
  }
  const N = w * h, lw = w >> 1, lh = h >> 1, lo = blotch > 0 ? new Float32Array(lw * lh * 3) : null, put = luma < 1 || chroma < 1;      // lo: the result in 2x2 sensor pixels
  const tally = (y, row, wide) => { const g = wide ? 1 / 16 : 1 / 4, o = (wide ? y >> 2 : y >> 1) * lw * 3; for (let X = 0, q = wide ? 4 * lw : 2 * lw; X < q; X++) { const l = o + (wide ? X >> 2 : X >> 1) * 3; for (let c = 0; c < 3; c++) lo[l + c] += row[3 * X + c] * g; } };
  if (lo) for (let y = 0; y < 2 * lh; y++) tally(y, low.subarray(y * w * 3, (y + 1) * w * 3), false);
  if (put) {                                              // what the network took out of smooth areas, partly back
    const Y = new Float32Array(N); for (let i = 0; i < N; i++) Y[i] = LUM[0] * low[3 * i] + LUM[1] * low[3 * i + 1] + LUM[2] * low[3 * i + 2];
    let q = box5(Y, w, h); for (let i = 0; i < N; i++) q[i] = (Y[i] - q[i]) ** 2; q = box5(q, w, h); await rest();
    for (let i = 0; i < N; i++) { const g = 1 / (1 + q[i] / (6.25 * (Math.max(Y[i], 1e-4) / fw + rd * rd))), j = 3 * i, r = e[j] - low[j], s = e[j + 1] - low[j + 1], u = e[j + 2] - low[j + 2], y = LUM[0] * r + LUM[1] * s + LUM[2] * u, b = (chroma - luma) * y; low[j] = ((1 - chroma) * r + b) * g; low[j + 1] = ((1 - chroma) * s + b) * g; low[j + 2] = ((1 - chroma) * u + b) * g; }
    const get = doubler(low, w, h, 3), row = new Float32Array(3 * W2);
    for (let y = 0; y < H2; y++) { get(y, row); if (lo && y < 4 * lh) tally(y, row, true); if (bayer) for (let x = 0, i = y * W2; x < W2; x++, i++) out[i] += row[3 * x + cfa(y, x)]; else for (let j = 0, i = y * W2 * 3; j < row.length; j++, i++) out[i] += row[j]; if (bright) for (let x = 0, i = y * W2; x < W2; x++, i++) bright[i] += LUM[0] * row[3 * x] + LUM[1] * row[3 * x + 1] + LUM[2] * row[3 * x + 2]; if (y % 256 === 0) await rest(); }
  }
  if (lo) { const x = await lumps(lo, lw, lh, n, p, blotch, [fw, rd], RAW.map((r, i) => DECODED[i] + (1 - chroma) * (r - DECODED[i])), 1, blur), r = new Float32Array(W2), b = new Float32Array(W2);
    for (let y = 0; y < H2; y++) { lumpRow(x[0], lw, lh, 4, y, W2, r); lumpRow(x[1], lw, lh, 4, y, W2, b);
      for (let X = 0; X < W2; X++) { const g = -(LUM[0] * r[X] + LUM[2] * b[X]) / LUM[1], i = y * W2 + X; if (bayer) { const c = cfa(y, X); out[i] += c === 1 ? g : c ? b[X] : r[X]; } else { out[3 * i] += r[X]; out[3 * i + 1] += g; out[3 * i + 2] += b[X]; } } } }
  return out;
}
