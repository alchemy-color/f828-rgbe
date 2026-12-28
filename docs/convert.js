// F828 RGBE in the browser: the same pipeline as scripts/f828_to_3ch.py + wbcal.py, using web/calib.json.
// raw 4ch -> (demosaic | exact half size) -> P (raw / n_ref) -> 3-channel DNG (Bayer or linear),
// AsShotNeutral + dual calibration (Std A / D65), BaselineExposure, orientation, sRGB preview.

export const ORIENT = {0: 1, 90: 6, 180: 3, 270: 8};
const XYZ_D50_TO_SRGB = [[3.1339, -1.6169, -0.4906], [-0.9788, 1.9161, 0.0335], [0.0719, -0.2290, 1.4052]];
const BRAD = [[0.9555766, -0.0230393, 0.0631636], [-0.0282895, 1.0099416, 0.0210077], [0.0122982, -0.0204830, 1.3299098]];
const SRGB_D65 = [[3.2404542, -1.5371385, -0.4985314], [-0.9692660, 1.8760108, 0.0415560], [0.0556434, -0.2040259, 1.0572252]];
const mm = (A, B) => A.map(r => B[0].map((_, j) => r.reduce((s, v, k) => s + v * B[k][j], 0)));
const mv = (A, v) => A.map(r => r.reduce((s, x, k) => s + x * v[k], 0));
const XYZ_D50_TO_SRGB_THUMB = mm(SRGB_D65, BRAD);
const diag = v => v.map((x, i) => v.map((_, j) => (i === j ? x : 0)));
function inv3(m) {
  const [[a, b, c], [d, e, f], [g, h, i]] = m, A = e * i - f * h, B = -(d * i - f * g), C = d * h - e * g, det = a * A + b * B + c * C;
  return [[A, -(b * i - c * h), b * f - c * e], [B, a * i - c * g, -(a * f - c * d)], [C, -(a * h - b * g), a * e - b * d]].map(r => r.map(x => x / det));
}
function pinv34(P) {   // right pseudo-inverse of a 3x4: P^T (P P^T)^-1
  const PT = P[0].map((_, j) => P.map(r => r[j])); return mm(PT, inv3(mm(P, PT)));
}
export function percentile(arr, q) {   // numpy 'linear'
  const a = Float32Array.from(arr).sort(), k = (a.length - 1) * q / 100, f = Math.floor(k), c = Math.min(a.length - 1, f + 1);
  return a[f] + (a[c] - a[f]) * (k - f);
}

// ---------- raw -> 4 channels ----------
// half: exact (H/2, W/2, 4). full: demosaic(); Float32Array (H*W*4).
// C (with d.focal): lateral CA correction, R, B and E read at their shifted positions (scripts/lens.py).
export function caCoef(C, f) {   // [R, G, B, E] x [k1, k3, k5]
  const nd = C.ca.nodes, lf = Math.log(Math.min(nd[nd.length - 1], Math.max(nd[0], f))); let i = 0; while (i < nd.length - 2 && Math.log(nd[i + 1]) < lf) i++;
  const t = (lf - Math.log(nd[i])) / (Math.log(nd[i + 1]) - Math.log(nd[i])), g = c => [0, 1, 2].map(j => (1 - t) * C.ca.k[c][i][j] + t * C.ca.k[c][i + 1][j]);
  return [g('R'), [0, 0, 0], g('B'), g('E')];
}
function load4CA(d, C) {
  const {raw, W, H, black, white, pattern} = d, h = H & ~1, w = W & ~1, cy = (h - 1) / 2, cx = (w - 1) / 2, r0 = 1 / (cy * cy + cx * cx), K = caCoef(C, d.focal);
  let gy = 0, gx = 0; for (let y = 0; y < 2; y++) for (let x = 0; x < 2; x++) if (pattern[y][x] === 1) { gy = y; gx = x; }
  const ow = w / 2, oh = h / 2, ph = oh, pw = ow, out = new Float32Array(oh * ow * 4);
  for (let dy = 0; dy < 2; dy++) for (let dx = 0; dx < 2; dx++) {
    const c = pattern[dy][dx], [k1, k3, k5] = K[c], b = black[c], sc = 1 / (white - b);
    for (let i = 0; i < oh; i++) for (let j = 0, o = i * ow * 4 + c; j < ow; j++, o += 4) {
      const Y = 2 * i + gy - cy, X = 2 * j + gx - cx, r2 = (Y * Y + X * X) * r0, m = 1 + k1 + r2 * (k3 + r2 * k5);
      const sy = Math.min(ph - 1, Math.max(0, (cy + Y * m - dy) / 2)), sx = Math.min(pw - 1, Math.max(0, (cx + X * m - dx) / 2));
      const y0 = Math.floor(sy), x0 = Math.floor(sx), ay = sy - y0, ax = sx - x0, p = (2 * y0 + dy) * W + 2 * x0 + dx, xn = x0 < pw - 1 ? 2 : 0, yn = y0 < ph - 1 ? 2 * W : 0;
      out[o] = (((raw[p] * (1 - ax) + raw[p + xn] * ax) * (1 - ay) + (raw[p + yn] * (1 - ax) + raw[p + yn + xn] * ax) * ay) - b) * sc;
    }
  }
  const lim = white - 64, clip = new Uint8Array(oh * ow); for (let i = 0; i < oh; i++) for (let j = 0; j < ow; j++) { const p = 2 * i * W + 2 * j; if (raw[p] >= lim || raw[p + 1] >= lim || raw[p + W] >= lim || raw[p + W + 1] >= lim) clip[i * ow + j] = 1; }
  return {img: out, w: ow, h: oh, clip};
}
// Full size: the same as scripts/demosaic.py (explained there). Green and emerald together carry the detail, the other
// colours follow as differences to that full-resolution green. C (with d.focal): lateral CA correction, as load4CA.
// d may be a strip of the photo (pool.js): y0 = its first row (even), fullH = the photo's height, mean = meansOf(the photo).
export function meansOf(d) {      // mean of each colour, black 0, clip 1
  if (d.mean) return d.mean; const {raw, W, H, black, white, pattern} = d, h = H & ~1, w = W & ~1, m = [];
  for (let dy = 0; dy < 2; dy++) for (let dx = 0; dx < 2; dx++) { const c = pattern[dy][dx]; let s = 0; for (let y = dy; y < h; y += 2) for (let x = dx; x < w; x += 2) s += raw[y * W + x] - black[c]; m[c] = s / (white - black[c]) / (h * w / 4); }
  return d.mean = m;
}
function demosaic(d, C) {
  const {raw, W, H, black, white, pattern, y0: top = 0} = d, h = H & ~1, w = W & ~1, fh = (d.fullH || H) & ~1, mean = meansOf(d), N = W * H, K = C && d.focal ? caCoef(C, d.focal) : null, at = [];
  for (let y = 0; y < 2; y++) for (let x = 0; x < 2; x++) at[pattern[y][x]] = [y, x];
  const sc = black.map(b => 1 / (white - b));
  const gain = mean.map(v => Math.min(8, Math.max(0.125, mean[1] / Math.max(v, 1e-6)))), P = 6, S = W + 2 * P, R = H + 2 * P;      // P: mirrored margin
  const mir = (i, n) => i < 0 ? -i : i >= n ? 2 * n - 2 - i : i, lim = white - 64; let clipN = 0;
  const v = new Float32Array(S * R), G = new Float32Array(N), [gy, gx] = at[1];
  for (let y = 0; y < R; y++) { const yy = mir(y - P, H), pr = pattern[yy & 1]; for (let x = 0; x < S; x++) { const xx = mir(x - P, W), c = pr[xx & 1], r = raw[yy * W + xx]; v[y * S + x] = (r - black[c]) * sc[c] * gain[c]; } }
  for (let i = 0; i < N; i++) if (raw[i] >= lim) clipN++;
  // emerald minus green over 7x7 pixels, taken off the emerald: q
  const q = new Float32Array(v), ey = 1 - gy, ex = 1 - gx;
  for (let y = 3; y < R - 3; y++) if ((y & 1) === ey) for (let x = 3; x < S - 3; x++) if ((x & 1) === ex) { const p = y * S + x; let e = 0, g = 0;
    for (let i = -2; i <= 2; i += 2) { const o = p + i * S; e += (i ? 0.3 : 0.4) * (0.3 * (v[o - 2] + v[o + 2]) + 0.4 * v[o]); }
    for (let i = -3; i <= 3; i += 2) { const o = p + i * S; g += (i * i > 1 ? 0.1 : 0.4) * (0.1 * (v[o - 3] + v[o + 3]) + 0.4 * (v[o - 1] + v[o + 1])); }
    q[p] = v[p] - (e - g); }
  // how much changes down and across, over 3x3 pixels; two rows at a time are kept
  const row = () => [new Float32Array(S), new Float32Array(S)], rows = [row(), row(), row()];
  const change = (y, [a, b]) => { for (let x = 2, p = y * S + 2; x < S - 2; x++, p++) { a[x] = Math.abs(q[p + S] - q[p - S]) + Math.abs(2 * v[p] - v[p - 2 * S] - v[p + 2 * S]); b[x] = Math.abs(q[p + 1] - q[p - 1]) + Math.abs(2 * v[p] - v[p - 2] - v[p + 2]); } };
  change(P - 1, rows[0]); change(P, rows[1]);
  for (let y = 0; y < H; y++) { const Y = y + P; change(Y + 1, rows[2]); const sum = (k, x) => { let s = 0; for (const r of rows) { const a = r[k]; s += a[x - 1] + a[x] + a[x + 1]; } return s / 9 + 1e-3; };
    for (let x = 0; x < W; x++) { const X = x + P, p = Y * S + X; if (((y ^ gy) & 1) === ((x ^ gx) & 1)) { G[y * W + x] = q[p]; continue; }
      const u = q[p - S], l = q[p + S], a = q[p - 1], b = q[p + 1], c = 2 * v[p], s0 = sum(0, X), s1 = sum(1, X), w0 = 1 / (s0 * s0), w1 = 1 / (s1 * s1);
      const g = (w0 * (0.5 * (u + l) + 0.25 * (c - v[p - 2 * S] - v[p + 2 * S])) + w1 * (0.5 * (a + b) + 0.25 * (c - v[p - 2] - v[p + 2]))) / (w0 + w1);
      const lo = Math.min(u, l, a, b), hi = Math.max(u, l, a, b), s = 0.5 * (hi - lo); G[y * W + x] = Math.min(hi + s, Math.max(lo - s, g)); }
    rows.push(rows.shift()); }
  const cy = (fh - 1) / 2 - top, cx = (w - 1) / 2, r0 = 1 / (((fh - 1) / 2) ** 2 + cx * cx), ph = h / 2, pw = w / 2, cl = (i, n) => i < 0 ? 0 : i >= n ? n - 1 : i, out = new Float32Array(N * 4);
  const cub = (t, k) => { k[0] = ((-0.5 * t + 1) * t - 0.5) * t; k[1] = (1.5 * t - 2.5) * t * t + 1; k[2] = ((-1.5 * t + 2) * t + 0.5) * t; k[3] = (0.5 * t - 0.5) * t * t; }, ky = [0, 0, 0, 0], kx = [0, 0, 0, 0];
  for (let i = 0; i < N; i++) out[i * 4 + 1] = Math.min(G[i] / gain[1], 1);
  for (const c of [0, 2, 3]) { const [dy, dx] = at[c], [k1, k3, k5] = K ? K[c] : [0, 0, 0], D = new Float32Array(ph * pw), g1 = 1 / gain[c];
    for (let i = 0; i < ph; i++) for (let j = 0; j < pw; j++) { const y = 2 * i + dy, x = 2 * j + dx; let g;      // this colour minus green, where the lens put green's image of the same spot
      if (!K) g = G[y * W + x]; else { const Y = y - cy, X = x - cx, r2 = (Y * Y + X * X) * r0, m = 1 / (1 + k1 + r2 * (k3 + r2 * k5)), sy = cy + Y * m, sx = cx + X * m, y0 = Math.floor(sy), x0 = Math.floor(sx);
        cub(sy - y0, ky); cub(sx - x0, kx); g = 0; for (let a = 0; a < 4; a++) { const o = cl(y0 + a - 1, H) * W; g += ky[a] * (kx[0] * G[o + cl(x0 - 1, W)] + kx[1] * G[o + cl(x0, W)] + kx[2] * G[o + cl(x0 + 1, W)] + kx[3] * G[o + cl(x0 + 2, W)]); } }
      D[i * pw + j] = v[(y + P) * S + x + P] - g; }
    for (let y = 0, p = 0; y < H; y++) for (let x = 0; x < W; x++, p++) { let sy = y, sx = x;
      if (K) { const Y = y - cy, X = x - cx, r2 = (Y * Y + X * X) * r0, m = 1 + k1 + r2 * (k3 + r2 * k5); sy = cy + Y * m; sx = cx + X * m; }
      sy = Math.min(ph - 1, Math.max(0, (sy - dy) / 2)); sx = Math.min(pw - 1, Math.max(0, (sx - dx) / 2)); const y0 = Math.floor(sy), x0 = Math.floor(sx), ay = sy - y0, ax = sx - x0, a = y0 * pw + x0, xn = x0 < pw - 1 ? 1 : 0, yn = y0 < ph - 1 ? pw : 0;
      out[p * 4 + c] = Math.min(1, (G[p] + (D[a] * (1 - ax) + D[a + xn] * ax) * (1 - ay) + (D[a + yn] * (1 - ax) + D[a + yn + xn] * ax) * ay) * g1); } }
  return {img: out, w: W, h: H, clipFrac: clipN / N};
}
export function load4(d, half, C = null) {
  if (!half) return demosaic(d, C);
  if (C && d.focal) return load4CA(d, C);
  const {raw, W, H, black, white, pattern} = d, oh = H >> 1, ow = W >> 1, sc = black.map(b => 1 / (white - b)), out = new Float32Array(oh * ow * 4), clip = new Uint8Array(oh * ow);
  for (let i = 0; i < oh; i++) for (let j = 0; j < ow; j++) for (let dy = 0; dy < 2; dy++) for (let dx = 0; dx < 2; dx++) {
    const c = pattern[dy][dx], v = raw[(2 * i + dy) * W + 2 * j + dx];
    out[(i * ow + j) * 4 + c] = (v - black[c]) * sc[c]; if (v >= white - 64) clip[i * ow + j] = 1;
  }
  return {img: out, w: ow, h: oh, clip};
}

// ---------- white balance (wbcal.py) ----------
export function cctOf(C, n4) {
  const {T, n} = C.neutral_T; let best = [1e9, C.ref_T];
  for (let i = 0; i < T.length; i++) {
    const m = n[i]; let e = 0; for (let c = 0; c < 4; c++) e += Math.abs(Math.log((m[c] / m[1]) / (n4[c] / n4[1])));
    if (e < best[0]) best = [e, T[i]];
  }
  return best[1];
}
export function neutral(C, wb) {
  if (Array.isArray(wb)) { const mx = Math.max(...wb); return wb.map(v => v / mx); }
  if (C.presets[wb]) return C.presets[wb].slice();
  return C.presets.daylight.slice();
}
// Temp / Tint (Lightroom-style): temperature on the curve-predicted neutral table, tint = distance from the Planckian
// locus in CIE 1960 uv (Duv = tint / 3000, + = the light is greener, so the photo turns magenta). The tint's effect on
// the camera neutral comes from the dual-illuminant ColorMatrix blended at that temperature.
function planckUV(T) {   // Krystek 1985
  return [(0.860117757 + 1.54118254e-4 * T + 1.28641212e-7 * T * T) / (1 + 8.42420235e-4 * T + 7.08145163e-7 * T * T),
          (0.317398726 + 4.22806245e-5 * T + 4.20481691e-8 * T * T) / (1 - 2.89741816e-5 * T + 1.61456053e-7 * T * T)];
}
function xyzTT(T, tint) {
  const [u, v] = planckUV(T), [u2, v2] = planckUV(T + 10); let nu = -(v2 - v), nv = u2 - u; const l = Math.hypot(nu, nv);
  nu /= l; nv /= l; if (nv < 0) { nu = -nu; nv = -nv; }
  const d = tint / 3000, uu = u + d * nu, vv = v + d * nv, den = 2 * uu - 8 * vv + 4, x = 3 * uu / den, y = 2 * vv / den;
  return [x / y, 1, (1 - x - y) / y];
}
function tableN(C, T) {
  const {T: Ts, n} = C.neutral_T, t = Math.min(Ts[Ts.length - 1], Math.max(Ts[0], T)); let i = 0;
  while (i < Ts.length - 2 && Ts[i + 1] < t) i++;
  const f = (t - Ts[i]) / (Ts[i + 1] - Ts[i]); return n[i].map((v, c) => v + f * (n[i + 1][c] - v));
}
export function neutralTT(C, T, tint) {   // camera neutral (4, max 1) for a temperature and tint
  const g = Math.min(1, Math.max(0, (1 / T - 1 / 6504) / (1 / 2856 - 1 / 6504))), A = C.CM4['17'], D = C.CM4['21'];   // 4x3 XYZ -> RGBE
  const CM = A.map((r, i) => r.map((v, j) => g * v + (1 - g) * D[i][j]));
  const a = mv(CM, xyzTT(T, tint)), b = mv(CM, xyzTT(T, 0)), n = tableN(C, T).map((v, c) => v * a[c] / b[c]), mx = Math.max(...n);
  return n.map(v => v / mx);
}
export function ttOf(C, n4) {   // nearest {T, tint} for a camera neutral (presets, picked greys)
  const err = m => { let e = 0; for (let c = 0; c < 4; c++) e += Math.abs(Math.log((m[c] / m[1]) / (n4[c] / n4[1]))); return e; };
  let best = [1e9, 5500, 0];
  for (let mired = 83; mired <= 500; mired += 4) for (let ti = -150; ti <= 150; ti += 6) {
    const T = 1e6 / mired, e = err(neutralTT(C, T, ti)); if (e < best[0]) best = [e, T, ti]; }
  for (const [dm, dt] of [[2, 3], [1, 1], [0.4, 0.5]]) { const [, T0, t0] = best;
    for (let i = -2; i <= 2; i++) for (let j = -2; j <= 2; j++) { const T = 1e6 / (1e6 / T0 + i * dm), ti = t0 + j * dt, e = err(neutralTT(C, T, ti)); if (e < best[0]) best = [e, T, ti]; } }
  return {T: Math.round(best[1] / 10) * 10, tint: Math.round(best[2])};
}
export function pick(L, x, y, r = 6) {   // grey pick on the half image at 0..1 coordinates -> neutral or error
  const X = Math.floor(x * L.w), Y = Math.floor(y * L.h), ch = [[], [], [], []]; let clipped = false;
  for (let yy = Math.max(0, Y - r); yy <= Math.min(L.h - 1, Y + r); yy++) for (let xx = Math.max(0, X - r); xx <= Math.min(L.w - 1, X + r); xx++) {
    for (let c = 0; c < 4; c++) ch[c].push(L.img[(yy * L.w + xx) * 4 + c]); if (L.clip[yy * L.w + xx]) clipped = true;
  }
  const n = ch.map(a => percentile(a, 50));
  if (n.some(v => v <= 0.002)) return {error: 'too dark to pick'};
  if (clipped) return {error: 'clipped area'};
  const mx = Math.max(...n); return {n: n.map(v => v / mx), level: mx};
}
export const asShot = (p, n) => { const a = mv(p.P, n.map((v, i) => v / p.n_ref[i])), mx = Math.max(...a); return a.map(v => v / mx); };
export function sceneFM(C, p, n) {
  const T = cctOf(C, n), s1 = p.slots['17'], s2 = p.slots['21'];
  const g = Math.min(1, Math.max(0, (1 / T - 1 / s2.T) / (1 / s1.T - 1 / s2.T)));
  return {FM: s1.FM.map((r, i) => r.map((v, j) => g * v + (1 - g) * s2.FM[i][j])), T};
}
export function renderMatrix(C, p, n) {   // 3x4: scene-white-balanced 4ch -> XYZ D50
  const {FM, T} = sceneFM(C, p, n), a = asShot(p, n);
  return {M: mm(mm(mm(FM, diag(a.map(v => 1 / v))), p.P), diag(n.map((v, i) => v / p.n_ref[i]))), T};
}

// ---------- preview (gui/server.py render) ----------
// stored 3ch image of the DNG: P (raw / n_ref), Float32 W*H*3
export function project3(C, L, proj) {
  const p = C.projections[proj], PP = p.P.map(r => r.map((v, c) => v / p.n_ref[c])), N = L.w * L.h, out = new Float32Array(N * 3);
  for (let i = 0; i < N; i++) { const o = i * 4; for (let k = 0; k < 3; k++) out[i * 3 + k] = PP[k][0] * L.img[o] + PP[k][1] * L.img[o + 1] + PP[k][2] * L.img[o + 2] + PP[k][3] * L.img[o + 3]; }
  return out;
}
// ---------- your own DCP (e.g. Camera Raw's Adobe Standard for the F828): read in the page, never uploaded ----------
export function parseDCP(buf) {
  const v = new DataView(buf), le = v.getUint8(0) === 0x49, u16 = o => v.getUint16(o, le), u32 = o => v.getUint32(o, le);
  const SZ = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 7: 1, 9: 4, 10: 8, 11: 4, 12: 8}, off = u32(4), n = u16(off), t = {};
  for (let i = 0; i < n; i++) {
    const e = off + 2 + 12 * i, tag = u16(e), typ = u16(e + 2), cnt = u32(e + 4), tot = (SZ[typ] || 1) * cnt, d = tot <= 4 ? e + 8 : u32(e + 8);
    const at = k => typ === 3 ? u16(d + 2 * k) : typ === 4 ? u32(d + 4 * k) : typ === 9 ? v.getInt32(d + 4 * k, le) : typ === 11 ? v.getFloat32(d + 4 * k, le)
      : typ === 12 ? v.getFloat64(d + 8 * k, le) : typ === 5 ? u32(d + 8 * k) / u32(d + 8 * k + 4) : typ === 10 ? v.getInt32(d + 8 * k, le) / v.getInt32(d + 8 * k + 4, le) : v.getUint8(d + k);
    t[tag] = typ === 2 ? new TextDecoder('latin1').decode(new Uint8Array(buf, d, cnt)).split('\0')[0] : Array.from({length: cnt}, (_, k) => at(k));
  }
  if (!/DSC-F828/.test(t[50708] || '')) throw new Error(`this profile is for "${t[50708] || 'unknown'}", not the Sony DSC-F828`);
  if (t[50941] && t[50941][0] === 3) throw new Error('this profile does not allow embedding (EmbedPolicy)');
  const nm = t[50936] || 'Profile', look = {label: nm, name: 'F828 3ch ' + nm, curve: t[50940] || null, ev_offset: t[51109] ? t[51109][0] : 0, user: true};
  if (t[50938]) look.hsm = {dims: t[50937], t1: t[50938], t2: t[50939] || t[50938]};
  if (t[50982]) look.lut = {dims: t[50981], t: t[50982], enc: t[51108] ? t[51108][0] : null};
  return look;
}

// ---------- profile preview: the DNG as Camera Raw renders it (dng_reference: ProPhoto linear -> HueSatMap -> RGB tone) ----------
const PP_TO_XYZ = [[0.7976749, 0.1351917, 0.0313534], [0.2880402, 0.7118741, 0.0000857], [0, 0, 0.8252100]];
const XYZ_D50_TO_PP = inv3(PP_TO_XYZ), PP_TO_SRGB = mm(XYZ_D50_TO_SRGB, PP_TO_XYZ);
function curveLUT(flat) {   // DCP ProfileToneCurve pairs -> 4096-entry table (linear interpolation, like the DNG SDK's spline at this density)
  const t = new Float32Array(4097); let j = 0;
  for (let i = 0; i <= 4096; i++) { const x = i / 4096; while (j < flat.length / 2 - 2 && flat[2 * j + 2] < x) j++;
    const x0 = flat[2 * j], y0 = flat[2 * j + 1], x1 = flat[2 * j + 2], y1 = flat[2 * j + 3]; t[i] = y0 + (y1 - y0) * Math.min(1, Math.max(0, (x - x0) / Math.max(x1 - x0, 1e-9))); }
  return t;
}
// prof: {look: index | '' | 'lin', ev}: what the DNG's profile does, at Camera Raw exposure ev (0 = as the DNG opens)
export function profileOf(C, proj, n, prof) {
  const lin = prof.look === 'lin', look = prof.look !== '' && !lin ? C.looks[+prof.look] : null, p0 = C.projections[proj];
  const p = look ? {...p0, slots: p0.look_slots} : p0;
  const be = (C.native_ev ?? p0.native_ev ?? -1.28) - Math.log2(Math.max(...mv(p0.P, n.map((v, i) => v / p0.n_ref[i]))));   // the DNG's BaselineExposure
  const out = {p, gain: 2 ** (be + (look ? look.ev_offset || 0 : 0) + (prof.ev || 0)),
    curve: lin ? null : curveLUT(look && look.curve ? look.curve : C.acr_curve), hsm: null, lut: null};
  if (look && look.lut) out.lut = {HD: look.lut.dims[0], SD: look.lut.dims[1], VD: look.lut.dims[2] || 1, t: Float32Array.from(look.lut.t), srgb: look.lut.enc === 1};
  // highlight roll-off when exposure is added (slider or Auto): built in render() from the photo's own raw maximum
  if ((prof.ev || 0) > 0.05 || prof.auto) out.shoulder = true;
  if (look && look.hsm) {
    const T = cctOf(C, n), s1 = p.slots['17'], s2 = p.slots['21'], w = Math.min(1, Math.max(0, (1 / T - 1 / s2.T) / (1 / s1.T - 1 / s2.T)));
    out.hsm = {HD: look.hsm.dims[0], SD: look.hsm.dims[1], VD: look.hsm.dims[2] || 1, t: Float32Array.from(look.hsm.t1, (v, i) => w * v + (1 - w) * look.hsm.t2[i])};
  }
  return out;
}
const srgbE = x => x <= 0.0031308 ? 12.92 * x : 1.055 * x ** (1 / 2.4) - 0.055;
function hsmApply(o, i, H) {   // in place on o[i..i+2]: Adobe HSV, interpolated in hue x sat (x value for 3-D look tables)
  const r = o[i], g = o[i + 1], b = o[i + 2], mx = Math.max(r, g, b), mn = Math.min(r, g, b), d = mx - mn;
  if (mx <= 0) return;
  let h = d > 0 ? (mx === r ? (g - b) / d : mx === g ? 2 + (b - r) / d : 4 + (r - g) / d) : 0; if (h < 0) h += 6;
  let s = d / mx; const hs = h * H.HD / 6, h0 = Math.floor(hs) % H.HD, hf = hs - Math.floor(hs), h1 = (h0 + 1) % H.HD;
  const ss = s * (H.SD - 1), s0 = Math.min(Math.floor(ss), H.SD - 2), sf = ss - s0, t = H.t, HS = H.HD * H.SD;
  let v0 = 0, vf = 0; if (H.VD > 1) { const vv = Math.min(1, H.srgb ? srgbE(Math.min(1, mx)) : mx) * (H.VD - 1); v0 = Math.min(Math.floor(vv), H.VD - 2); vf = vv - v0; }
  const at = (hh, sv, vi, k) => t[(vi * HS + hh * H.SD + sv) * 3 + k];   // DNG order: value, hue, saturation
  const e2 = (vi, k) => (1 - hf) * (1 - sf) * at(h0, s0, vi, k) + (1 - hf) * sf * at(h0, s0 + 1, vi, k) + hf * (1 - sf) * at(h1, s0, vi, k) + hf * sf * at(h1, s0 + 1, vi, k);
  const e = k => H.VD > 1 ? (1 - vf) * e2(v0, k) + vf * e2(v0 + 1, k) : e2(0, k);
  h = ((h + e(0) * 6 / 360) % 6 + 6) % 6; s = Math.min(1, s * e(1)); const v = mx * e(2);
  const k = Math.floor(h), f = h - k, P = v * (1 - s), Q = v * (1 - s * f), Tt = v * (1 - s * (1 - f));
  const c = [[v, Tt, P], [Q, v, P], [P, v, Tt], [P, Q, v], [Tt, P, v], [v, P, Q]][k % 6]; o[i] = c[0]; o[i + 1] = c[1]; o[i + 2] = c[2];
}
function toneApply(o, i, T) {   // Adobe RGB tone: curve on max and min, the middle channel keeps its place between them
  const c = [0, 1, 2].map(k => Math.min(1, Math.max(0, o[i + k]))), lut = x => { const f = x * 4096, j = Math.min(4095, Math.floor(f)); return T[j] + (T[j + 1] - T[j]) * (f - j); };
  const ix = [0, 1, 2].sort((a, b) => c[a] - c[b]), lo = c[ix[0]], md = c[ix[1]], hi = c[ix[2]], L0 = lut(lo), H0 = lut(hi);
  o[i + ix[0]] = L0; o[i + ix[2]] = H0; o[i + ix[1]] = hi > lo ? L0 + (H0 - L0) * (md - lo) / (hi - lo) : L0;
}
// cam: optional white-balanced 3ch image (project3 / AsShotNeutral, e.g. denoised) to render instead of the 4ch one
// prof: render through the DNG's profile (profileOf) instead of a plain linear sRGB view with auto exposure
// Highlight shoulder, designed on the tone curve's OUTPUT: below the knee (72 % out) nothing changes; above it the output
// rises along an exponential that starts with the curve's own slope and reaches white exactly at the photo's raw maximum,
// so every highlight keeps some separation and only clipped raw is white. Stored as a table: scene value -> the curve
// input that gives that output (inverse curve), plus a gentle fade of colour towards white near the top.
const every = (N, k) => Math.max(k, Math.round(k * N / 2.1e6) | 1);      // sampling step for the statistics: no more samples at full size than at half
function shoulderLUT(pf, A, px, v3, N) {
  const cv = pf.curve, c = x => cv ? cv[Math.max(0, Math.min(4096, Math.round(x * 4096)))] : Math.min(1, x);
  const inv = o => { if (!cv) return o; let lo = 0, hi = 4096; while (lo < hi) { const mid = (lo + hi) >> 1; if (cv[mid] < o) lo = mid + 1; else hi = mid; } return lo / 4096; };
  const ck = 0.72, k = inv(ck), sk = Math.max(0.05, (c(k + 0.01) - c(k - 0.01)) / 0.02);
  const st = every(N, 7), ms = new Float32Array(Math.ceil(N / st)); let mi = 0; for (let i = 0; i < N; i += st) { let m = 0; px(i); for (let q = 0; q < 3; q++) m = Math.max(m, (A[q][0] * v3[0] + A[q][1] * v3[1] + A[q][2] * v3[2]) * pf.gain); ms[mi++] = m; }
  ms.sort(); const S = Math.max(k * 1.5, ms[Math.floor(0.9995 * (ms.length - 1))]);
  const r = sk * (S - k) / (1 - ck); let a = 1e-4;
  if (r > 1.0001) { a = 1; for (let it = 0; it < 80; it++) { const ea = Math.exp(-a), g = a / (1 - ea) - r, d = (1 - ea - a * ea) / (1 - ea) ** 2; a = Math.max(1e-4, a - g / d); } }
  const NN = 2048, y = new Float32Array(NN), d = new Float32Array(NN), na = 1 - Math.exp(-a);
  for (let q = 0; q < NN; q++) { const t = q / (NN - 1), o = ck + (1 - ck) * (1 - Math.exp(-a * t)) / na; y[q] = inv(Math.min(0.9995, o));
    const u = Math.min(1, Math.max(0, ((o - ck) / (1 - ck) - 0.5) / 0.5)); d[q] = 0.5 * u * u * (3 - 2 * u); }
  return {k, S, y, d, n: NN};
}
// Previews only: clipped highlights of the white-balanced 3 channels rebuilt, as raw apps do
const ssR = (x, lo, hi) => { const t = Math.min(1, Math.max(0, (x - lo) / (hi - lo))); return t * t * (3 - 2 * t); };
function recover(v, a) {
  v[1] += ssR(v[1], 0.8, 0.95) * Math.max(0.5 * (v[0] + v[2]) - v[1], 0);
  const t = ssR(Math.min(v[0] * a[0], v[2] * a[2]), 0.85, 1); if (t > 0) { const m = (v[0] + v[1] + v[2]) / 3; for (let k = 0; k < 3; k++) v[k] += t * (m - v[k]); }
}
// The per-photo setup of a profile render (shared by the CPU loop below and the WebGL renderer in gpu.js):
// matrix to ProPhoto, auto exposure, highlight shoulder table.
export let AUTO_HI = 0.92; export const setAutoHi = v => { AUTO_HI = v; };
const LUM = [.25, .65, .1], grey = (v, m = LUM) => m[0] * v[0] + m[1] * v[1] + m[2] * v[2];      // brightness of white-balanced 3 channels (neural_dn.LUM)
// The B&W lens filter: red -1..1 (blue filter .. red filter), green -1..1 (magenta .. green) -> the shares of the white-balanced R, G, B, which
// add up to 1, so greys keep their brightness (as filter_mix in scripts/f828_to_3ch.py)
export function bwMix(red = 0, green = 0) {
  const e = red > 0 ? [2.3, -2.3, -6] : [4, 2, -4], f = green > 0 ? [-2, 1, -2] : [-1, 2.5, -1.5], m = LUM.map((v, k) => v * 2 ** (e[k] * red + f[k] * green)), s = m[0] + m[1] + m[2]; return m.map(v => v / s);
}
const mixOf = o => bwMix(...(o.filter || []));
export const greyTop = (p, n, m) => { const f = mv(p.P, p.n_ref.map(v => 1 / v)), w = mv(p.P, n.map((v, i) => v / p.n_ref[i])); return grey(f.map((v, i) => v / w[i]), m); };      // B&W: every sensor colour clipped = white
export function renderPlan(C, L, proj, n, cam, prof) {
  let pf = profileOf(C, proj, n, prof); const N = L.w * L.h;
  const pre = pf.p, a3 = asShot(pre, n), A = mm(XYZ_D50_TO_PP, sceneFM(C, pre, n).FM), nc = cam ? 3 : 4, src = cam || L.img;
  const B = cam ? null : mm(mm(diag(a3.map(v => 1 / v)), pre.P), diag(pre.n_ref.map(v => 1 / v)));      // 4 raw channels -> the DNG's white-balanced 3
  const v3 = [0, 0, 0], px = i => {                                                                     // pixel i as white-balanced 3 channels, highlights rebuilt; returns its green before that
    if (B) { const o = i * 4; for (let k = 0; k < 3; k++) v3[k] = B[k][0] * src[o] + B[k][1] * src[o + 1] + B[k][2] * src[o + 2] + B[k][3] * src[o + 3]; } else { v3[0] = src[i * 3]; v3[1] = src[i * 3 + 1]; v3[2] = src[i * 3 + 2]; }
    if (prof.bw) v3[0] = v3[1] = v3[2] = grey(v3, prof.mix);      // B&W: as the one channel of its DNG
    const g = v3[1]; recover(v3, a3); return g; };
  if (prof.auto) {   // auto exposure (preview): scene luminance before the tone curve; median -> 18 %, the shoulder keeps highlights
    // mid-tones to 18 %, but the brightest 0.5 % (brightest channel) may only reach AUTO_HI of the tone curve's output,
    // so sunlit whites keep their texture instead of piling up in the shoulder. Blown areas do not count: they are lost anyway
    let ys = [], ms = [], all = [], yr = PP_TO_XYZ[1];
    for (let i = 0, st = every(N, 11); i < N; i += st) { const g = px(i); let y = 0, mx = 0; for (let k = 0; k < 3; k++) { const s = Math.max(0, A[k][0] * v3[0] + A[k][1] * v3[1] + A[k][2] * v3[2]); y += yr[k] * s; mx = Math.max(mx, s); } ys.push(y * pf.gain); all.push(mx * pf.gain); if (g < 0.93) ms.push(mx * pf.gain); }
    if (ms.length < all.length / 100) ms = all;
    const cv = pf.curve, hiIn = cv ? Math.max(1, cv.findIndex(v => v >= AUTO_HI)) / 4096 : AUTO_HI;
    const m = percentile(ys, 50), h = percentile(ms, 99.5), e = Math.max(-3, Math.min(4, Math.min(Math.log2(0.18 / Math.max(m, 1e-5)), Math.log2(hiIn / Math.max(h, 1e-5)))));
    prof = {...prof, ev: (prof.ev || 0) + Math.round(e * 10) / 10}; pf = profileOf(C, proj, n, prof);
  }
  return {pf, prof, A, B, a3, px, v3, nc, src, sh: pf.shoulder ? shoulderLUT(pf, A, px, v3, N) : null};
}
export const PP_TO_SRGB_M = PP_TO_SRGB;
export function render(C, L, proj, n, ev = null, rot = 0, cam = null, prof = null) {
  const plan = prof ? renderPlan(C, L, proj, n, cam, prof) : null;
  let pf = plan && plan.pf;
  const p = pf ? pf.p : C.projections[proj], N = L.w * L.h, rgb = new Float32Array(N * 3), Y = new Float32Array(N);
  if (pf) {
    const {A, px, v3, sh} = plan; prof = plan.prof;
    for (let i = 0; i < N; i++) {
      px(i); for (let k = 0; k < 3; k++) rgb[i * 3 + k] = Math.max(0, (A[k][0] * v3[0] + A[k][1] * v3[1] + A[k][2] * v3[2]) * pf.gain);
      if (sh) { const j = i * 3, m = Math.max(rgb[j], rgb[j + 1], rgb[j + 2]);
        if (m > sh.k) { const q = Math.min(sh.n - 1, Math.round((m - sh.k) / (sh.S - sh.k) * (sh.n - 1))), y = sh.y[q], d = sh.d[q], f = y / m;
          for (let c = 0; c < 3; c++) rgb[j + c] = rgb[j + c] * f * (1 - d) + y * d; } }
      if (pf.hsm) hsmApply(rgb, i * 3, pf.hsm);
      if (pf.lut) hsmApply(rgb, i * 3, pf.lut);
      if (pf.curve) toneApply(rgb, i * 3, pf.curve); else for (let k = 0; k < 3; k++) rgb[i * 3 + k] = Math.min(1, rgb[i * 3 + k]);
      const r = rgb[i * 3], g = rgb[i * 3 + 1], b = rgb[i * 3 + 2];
      for (let k = 0; k < 3; k++) rgb[i * 3 + k] = PP_TO_SRGB[k][0] * r + PP_TO_SRGB[k][1] * g + PP_TO_SRGB[k][2] * b;
    }
  } else if (cam) {
    const {FM} = sceneFM(C, p, n), A = mm(XYZ_D50_TO_SRGB, FM);
    for (let i = 0; i < N; i++) { const v = [cam[i * 3], cam[i * 3 + 1], cam[i * 3 + 2]];
      Y[i] = FM[1][0] * v[0] + FM[1][1] * v[1] + FM[1][2] * v[2];
      for (let k = 0; k < 3; k++) rgb[i * 3 + k] = A[k][0] * v[0] + A[k][1] * v[1] + A[k][2] * v[2]; }
  } else {
    const {M} = renderMatrix(C, p, n), A = mm(XYZ_D50_TO_SRGB, M);
    for (let i = 0; i < N; i++) {
      const v = [0, 1, 2, 3].map(c => L.img[i * 4 + c] / n[c]);
      Y[i] = M[1][0] * v[0] + M[1][1] * v[1] + M[1][2] * v[2] + M[1][3] * v[3];
      for (let k = 0; k < 3; k++) rgb[i * 3 + k] = A[k][0] * v[0] + A[k][1] * v[1] + A[k][2] * v[2] + A[k][3] * v[3];
    }
  }
  if (pf) ev = prof.ev || 0;
  else if (ev === null) { const ys = Y.filter((_, i) => i % 7 === 0); const g = Math.min(0.18 / Math.max(percentile(ys, 50), 1e-4), 0.98 / Math.max(percentile(ys, 99.5), 1e-4)); ev = Math.log2(g); }
  const gain = pf ? 1 : 2 ** ev, out = new ImageData(...(rot % 180 ? [L.h, L.w] : [L.w, L.h])), D = out.data;
  const enc = new Uint8Array(4096); for (let i = 0; i < 4096; i++) { const x = i / 4095; enc[i] = Math.round(255 * (x <= 0.0031308 ? 12.92 * x : 1.055 * x ** (1 / 2.4) - 0.055)); }
  for (let y = 0; y < L.h; y++) for (let x = 0; x < L.w; x++) {
    const i = y * L.w + x; let X = x, YY = y;
    if (rot === 90) { X = L.h - 1 - y; YY = x; } else if (rot === 180) { X = L.w - 1 - x; YY = L.h - 1 - y; } else if (rot === 270) { X = y; YY = L.w - 1 - x; }
    const o = (YY * out.width + X) * 4;
    for (let k = 0; k < 3; k++) D[o + k] = enc[Math.max(0, Math.min(4095, Math.round(rgb[i * 3 + k] * gain * 4095)))];
    D[o + 3] = 255;
  }
  return {image: out, ev};
}

// ---------- DNG writer (f828_to_3ch.write_dng) ----------
const RAW_ONLY = new Set([51022, 254, 256, 257, 258, 259, 262, 273, 277, 278, 279, 284, 33421, 33422, 50710, 50711, 50713, 50714, 50717]);
const srat = (v, d = 1000000) => v.flat().map(x => [Math.round(x * d), d]);
function enc(typ, val) {
  if (typ === 1 || typ === 7) return Uint8Array.from(val);
  if (typ === 2) return new TextEncoder().encode(val);
  const n = typ === 3 ? 2 : typ === 4 || typ === 11 ? 4 : 8, b = new DataView(new ArrayBuffer(n * val.length));
  val.forEach((v, i) => {
    if (typ === 3) b.setUint16(2 * i, v, true); else if (typ === 4) b.setUint32(4 * i, v, true);
    else if (typ === 5) { b.setUint32(8 * i, v[0], true); b.setUint32(8 * i + 4, v[1], true); }
    else if (typ === 10) { b.setInt32(8 * i, v[0], true); b.setInt32(8 * i + 4, v[1], true); }
    else if (typ === 11) b.setFloat32(4 * i, v, true);
  });
  return new Uint8Array(b.buffer);
}
function ifd(T, start, img, sub = null, ptrs = {}) {
  T = [...T].sort((a, b) => a[0] - b[0]); const n = T.length, dataOff = start + 2 + 12 * n + 4, blob = [], offs = {};
  let bl = 0;
  for (const [tag, typ, val] of T) { const rb = enc(typ, val); if (rb.length > 4) { if (bl % 2) { blob.push(new Uint8Array(1)); bl++; } offs[tag] = dataOff + bl; blob.push(rb); bl += rb.length; } }
  if (bl % 2) { blob.push(new Uint8Array(1)); bl++; }
  const imgOff = dataOff + bl, head = new DataView(new ArrayBuffer(2 + 12 * n + 4));
  head.setUint16(0, n, true);
  T.forEach(([tag, typ, val], i) => {
    if (tag === 273) val = [imgOff]; if (tag === 330) val = [sub];
    if (ptrs[tag] !== undefined) val = [ptrs[tag]];
    const rb = enc(typ, val), cnt = typ === 2 || typ === 1 || typ === 7 ? rb.length : val.length, e = 2 + 12 * i;
    head.setUint16(e, tag, true); head.setUint16(e + 2, typ, true); head.setUint32(e + 4, cnt, true);
    if (rb.length <= 4) rb.forEach((b, k) => head.setUint8(e + 8 + k, b)); else head.setUint32(e + 8, offs[tag], true);
  });
  const parts = [new Uint8Array(head.buffer), ...blob, img]; let len = parts.reduce((s, p) => s + p.length, 0);
  if (len % 2) { parts.push(new Uint8Array(1)); len++; }
  return {parts, len};
}
export function writeDNG(q, w, h, cfa, extra, model, thumb, orientation, date = '') {
  const spp = cfa || q.length === w * h ? 1 : 3, img = new Uint8Array(q.buffer, q.byteOffset, q.byteLength);
  const T = [[254, 4, [0]], [256, 4, [w]], [257, 4, [h]], [258, 3, Array(spp).fill(16)], [259, 3, [1]], [262, 3, [cfa ? 32803 : 34892]],
    [271, 2, 'SONY\0'], [272, 2, model + '\0'], [273, 4, [0]], [274, 3, [orientation]], [277, 3, [spp]], [278, 4, [h]],
    [279, 4, [img.length]], [284, 3, [1]], [305, 2, 'f828_to_3ch (web)\0'],
    [50706, 1, [1, 4, 0, 0]], [50707, 1, [1, 3, 0, 0]], [50708, 2, 'Sony ' + model + '\0'],
    [50714, 4, Array(spp).fill(0)], [50717, 4, Array(spp).fill(65535)]];
  if (cfa) T.push([33421, 3, [2, 2]], [33422, 1, [1, 0, 2, 1]], [50710, 1, [0, 1, 2]], [50711, 3, [1]], [50713, 3, [1, 1]]);
  T.push(...extra);
  const exif = date ? [[306, 2, date + '\0'], [34665, 4, [0]]] : null;
  if (exif) T.push(...exif);
  const timg = thumb.data, T0 = T.filter(t => !RAW_ONLY.has(t[0])).concat([[254, 4, [1]], [256, 4, [thumb.w]], [257, 4, [thumb.h]],
    [258, 3, [8, 8, 8]], [259, 3, [1]], [262, 3, [2]], [273, 4, [0]], [277, 3, [3]], [278, 4, [thumb.h]], [279, 4, [timg.length]], [284, 3, [1]], [330, 4, [0]]]);
  const T1 = T.filter(t => RAW_ONLY.has(t[0]));
  const a = ifd(T0, 8, timg, 0, {34665: 0}), exifOff = 8 + a.len;
  const ex = exif ? ifd([[36867, 2, date + '\0'], [36868, 2, date + '\0']], exifOff, new Uint8Array(0)) : {parts: [], len: 0};
  const sub = exifOff + ex.len;
  const b = ifd(T0, 8, timg, sub, exif ? {34665: exifOff} : {}), c = ifd(T1, sub, img);
  const hdr = new Uint8Array([0x49, 0x49, 42, 0, 8, 0, 0, 0]);
  return new Blob([hdr, ...b.parts, ...ex.parts, ...c.parts], {type: 'image/x-adobe-dng'});
}
export const lensOf = (C, focal) => C.lens[Math.min(51, Math.max(7.1, Math.round(focal * 10) / 10)).toFixed(1)];
function opcodeList3(C, focal, N = 3) {   // WarpRectilinear: lens distortion, the same for all planes
  const p = lensOf(C, focal), dv = new DataView(new ArrayBuffer(4 + 16 + 4 + N * 48 + 16)); let o = 0;
  const u = v => { dv.setUint32(o, v, false); o += 4; }, d = v => { dv.setFloat64(o, v, false); o += 8; };
  u(1); u(1); u(0x01030000); u(0); u(4 + N * 48 + 16); u(N);
  for (let i = 0; i < N; i++) { p.k.forEach(d); d(0); d(0); }
  d(0.5); d(0.5);
  return {bytes: Array.from(new Uint8Array(dv.buffer)), zoom: 1 / p.zoom};
}

// Written in the DNG's ImageDescription; raised when the same settings give different pixels (as f828_to_3ch.VERSION)
export const VERSION = 10;
// Is this DNG (its first bytes) this converter's, made with the same white balance, rotation and version? The name tells the rest.
export function sameSettings(buf, n, rotate, date = '', upscaler = '') {
  try {
    const v = new DataView(buf); if (v.getUint32(0, true) !== 0x2A4949) return false; const o = v.getUint32(4, true);
    for (let i = 0, k = v.getUint16(o, true); i < k; i++) { const e = o + 2 + 12 * i; if (v.getUint16(e, true) !== 270) continue;
      const j = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, v.getUint32(e + 8, true), v.getUint32(e + 4, true))).split('\0')[0].replace('F828 RGBE ', ''));
      return !(date && j.date && j.date !== date) && !(upscaler && j.upscaler !== upscaler) && j.f828_rgbe === VERSION && (j.rotate || 0) === (rotate || 0) % 360 && j.neutral_RGBE.every((x, q) => Math.abs(x - n[q]) < 2e-4); }
  } catch (e) { /* not ours */ }
  return false;
}

// ---------- the conversion ----------
// opt: {mode: 'bayer'|'linear', proj, wb: preset | [4 numbers], half, distortion, ca, rotate, name, meta}
export function lensWarpRGB(rgb, w, h, focal, C) {   // preview of the DNG's distortion opcode
  const k = lensOf(C, focal).k, src = new Float32Array(rgb), cx = (w - 1) / 2, cy = (h - 1) / 2, r0 = 1 / (cx * cx + cy * cy);
  for (let y = 0, j = 0; y < h; y++) for (let x = 0; x < w; x++, j += 3) {
    const dx = x - cx, dy = y - cy, r2 = (dx * dx + dy * dy) * r0, m = k[0] + r2 * (k[1] + r2 * (k[2] + r2 * k[3]));
    const sx = Math.min(w - 1, Math.max(0, cx + dx * m)), sy = Math.min(h - 1, Math.max(0, cy + dy * m)), x0 = Math.floor(sx), y0 = Math.floor(sy), ax = sx - x0, ay = sy - y0;
    const a = (y0 * w + x0) * 3, xn = x0 < w - 1 ? 3 : 0, yn = y0 < h - 1 ? 3 * w : 0;
    for (let c = 0; c < 3; c++) { const p = a + c; rgb[j + c] = (src[p] * (1 - ax) + src[p + xn] * ax) * (1 - ay) + (src[p + yn] * (1 - ax) + src[p + yn + xn] * ax) * ay; }
  }
  return rgb;
}

// Purple-fringe reduction on the white-balanced linear image, in place: f828_to_3ch.defringe3 (see there)
function boxN(a, w, h, r, times = 2) {   // scipy uniform_filter(2r+1, mode 'nearest'), applied `times`, in place
  const n = 2 * r + 1, line = new Float32Array(w), sum = new Float64Array(w), past = new Float32Array((r + 1) * w), last = new Float32Array(w);
  for (let t = 0; t < times; t++) {
    for (let y = 0; y < h; y++) { const o = y * w; for (let i = 0; i < w; i++) line[i] = a[o + i]; let s = 0; for (let i = -r; i <= r; i++) s += line[Math.min(w - 1, Math.max(0, i))];
      for (let i = 0; i < w; i++) { a[o + i] = s / n; s += line[Math.min(w - 1, i + r + 1)] - line[Math.max(0, i - r)]; } }
    // down the columns, a row at a time: the rows already overwritten are kept in `past`
    sum.fill(0); for (let i = -r; i <= r; i++) { const o = Math.min(h - 1, Math.max(0, i)) * w; for (let x = 0; x < w; x++) sum[x] += a[o + x]; }
    last.set(a.subarray((h - 1) * w, h * w));
    for (let y = 0; y < h; y++) { const o = y * w, e = (y + r + 1) * w, k = y % (r + 1), old = Math.max(0, y - r) % (r + 1) * w; past.set(a.subarray(o, o + w), k * w);
      if (y + r + 1 < h) for (let x = 0; x < w; x++) { const s = sum[x]; a[o + x] = s / n; sum[x] = s + (a[e + x] - past[old + x]); }
      else for (let x = 0; x < w; x++) { const s = sum[x]; a[o + x] = s / n; sum[x] = s + (last[x] - past[old + x]); } }
  }
  return a;
}
function maxN(src, w, h, r) {      // running maximum, radius r, 'nearest' borders
  const a = new Float32Array(src.length), out = new Float32Array(src.length), q = new Int32Array(w), n = 2 * r + 1;
  for (let y = 0; y < h; y++) { const o = y * w; let hd = 0, tl = 0;
    for (let i = 0; i < w + r; i++) { if (i < w) { const v = src[o + i]; while (tl > hd && src[o + q[tl - 1]] <= v) tl--; q[tl++] = i; } const c = i - r; if (c >= 0) { while (q[hd] < c - r) hd++; a[o + c] = src[o + q[hd]]; } } }
  // down the columns, a row at a time: blocks of n rows, the maximum from each row to its block's end and from the next block's start
  const end = new Float32Array(n * w), beg = new Float32Array(w), row = j => (j - r) * w, has = j => j >= r && j < h + r;
  for (let b = 0; b < h; b += n) {
    for (let k = n - 1; k >= 0; k--) { const e = k * w, p = row(b + k), v = has(b + k); for (let x = 0; x < w; x++) { let m = k < n - 1 ? end[e + w + x] : -Infinity; if (v && a[p + x] > m) m = a[p + x]; end[e + x] = m; } }
    beg.fill(-Infinity);
    for (let k = 0; k < n && b + k < h; k++) { const o = (b + k) * w, e = k * w;
      if (k && has(b + n + k - 1)) { const p = row(b + n + k - 1); for (let x = 0; x < w; x++) if (a[p + x] > beg[x]) beg[x] = a[p + x]; }
      for (let x = 0; x < w; x++) out[o + x] = end[e + x] > beg[x] ? end[e + x] : beg[x]; }
  }
  return out;
}
export function defringeRGB(rgb, w, h, half) { for (const _ of defringeSteps(rgb, w, h, half)); return rgb; }
export function* defringeSteps(rgb, w, h, half) {   // the same, yielding the fraction done after each filter, for a progress bar
  const [edge, near, wide] = half ? [2, 6, 12] : [4, 12, 24], N = w * h, F = () => new Float32Array(N);
  const ss = (x, lo, hi) => { const t = Math.min(1, Math.max(0, (x - lo) / (hi - lo))); return t * t * (3 - 2 * t); }, pos = v => v > 0 ? v : 0;
  let done = 0; const tick = () => ++done / 19;
  const green = i => { const g = pos(rgb[i * 3 + 1]); return g <= 0.93 ? g : g + ss(g, 0.93, 1) * pos(0.5 * (pos(rgb[i * 3]) + pos(rgb[i * 3 + 2])) - g); };   // blown green rebuilt from red and blue
  const known = F(), er = F(), g = F(), eb = F(), y = F();
  for (let i = 0; i < N; i++) { known[i] = ss(pos(rgb[i * 3 + 1]), 0.8, 0.95); er[i] = pos(rgb[i * 3]); g[i] = green(i); eb[i] = pos(rgb[i * 3 + 2]); }
  for (const a of [known, er, g, eb]) {              // the colours only lightly: more would wash out lines 1-2 px wide
    if (a === known) boxN(a, w, h, 1, 1); else if (!half) { const s = boxN(new Float32Array(a), w, h, 1, 1); for (let i = 0; i < N; i++) a[i] = 0.5 * (a[i] + s[i]); }
    yield tick(); }
  for (let i = 0; i < N; i++) { const v = y[i] = 0.2126 * er[i] + 0.7152 * g[i] + 0.0722 * eb[i], yp = v + 0.01; er[i] = (er[i] - g[i]) / yp; eb[i] = (eb[i] - g[i]) / yp; known[i] = 1 - known[i]; }
  const wb = F(), wd = F(), dark = g;
  let far = maxN(y, w, h, near); yield tick(); let top = maxN(y, w, h, edge); yield tick();
  for (let i = 0; i < N; i++) { const yp = y[i] + 0.01; dark[i] = Math.max(ss(top[i] / yp, 1.12, 1.4), ss(far[i] / yp, 1.8, 2.8)); }
  top = maxN(y, w, h, wide); yield tick();
  for (let i = 0; i < N; i++) { const q = ss(y[i] / Math.max(top[i], 1e-3), 0.5, 0.75); wb[i] = q * (1 - dark[i]); wd[i] = (1 - q) * (1 - dark[i]); dark[i] *= ss(far[i], 0.1, 0.25); }
  for (let i = 0; i < N; i++) far[i] = ss(pos(rgb[i * 3 + 1]), 0.93, 1);
  const red = maxN(far, w, h, near); yield tick();   // beside a blown area red clips last, so fringes there lean to pink
  far = null; const m = boxN(maxN(dark, w, h, 1), w, h, 1, 1); yield tick(); yield tick();
  const nb = boxN(new Float32Array(wb), w, h, wide); yield tick(); const nd = boxN(new Float32Array(wd), w, h, wide); yield tick();
  const own = [];                                    // the two sides' own colour excess, for R and B
  for (const e of [er, eb]) {
    const a = top, b = y, c = dark, o = F();         // (their old contents are no longer needed)
    for (let i = 0; i < N; i++) { const v = known[i] * pos(e[i]), d = wd[i] * v; a[i] = wb[i] * v; b[i] = d * v; c[i] = d; }
    for (const x of [a, b, c]) { boxN(x, w, h, wide); yield tick(); }
    for (let i = 0; i < N; i++) o[i] = Math.max(a[i] / (nb[i] + 1e-3), b[i] / (c[i] + 0.04 * nd[i] + 1e-3));
    own.push(o);
  }
  for (let i = 0; i < N; i++) {
    const xb = eb[i] - own[1][i]; if (xb <= 0.02 || m[i] <= 0) continue;
    const k = m[i] * ss(xb, 0.02, 0.09) * ss(er[i], -0.3, -0.08) * ss(eb[i] - er[i] + 0.35 * red[i], -0.15, -0.03); if (k <= 0) continue;
    const R = pos(rgb[i * 3]), B = pos(rgb[i * 3 + 2]), G = green(i), Y = 0.2126 * R + 0.7152 * G + 0.0722 * B;
    rgb[i * 3] -= k * pos(R - G - own[0][i] * Y); rgb[i * 3 + 2] -= k * pos(B - G - own[1][i] * Y);
  }
  return rgb;
}

// Matrices, name, tone curve and tables of a profile: the same tags in the DNG and in a .dcp file
function profileTags(p, look, lin) {
  const s1 = p.slots['17'], s2 = p.slots['21'];
  const extra = [[50721, 10, srat(s1.CM)], [50722, 10, srat(s2.CM)], [50778, 3, [17]], [50779, 3, [21]], [50964, 10, srat(s1.FM)], [50965, 10, srat(s2.FM)]];
  if (!look) extra.push([50936, 2, lin ? 'F828 Calibrated linear\0' : 'F828 Calibrated\0'], [50941, 4, [0]]);
  if (lin) extra.push([50940, 11, [0, 0, 1, 1]]);   // ProfileToneCurve: identity (scene-linear)
  if (look) {
    extra.push([50936, 2, look.name + '\0'], [50941, 4, [0]], [50932, 2, 'com.adobe\0']);
    if (look.curve) extra.push([50940, 11, look.curve]);            // none (Adobe Standard): Camera Raw uses its own curve
    if (look.ev_offset) extra.push([51109, 10, srat([look.ev_offset], 1000)]);
    if (look.lut && look.lut.enc != null) extra.push([51108, 4, [look.lut.enc]]);
    if (look.hsm) extra.push([50937, 4, look.hsm.dims], [50938, 11, look.hsm.t1], [50939, 11, look.hsm.t2]);   // per illuminant (A / D65)
    if (look.lut) extra.push([50981, 4, look.lut.dims], [50982, 11, look.lut.t]);
  }
  return extra;
}
// A profile as a Camera Raw .dcp for the converted DNGs. sel: '' (Calibrated) | 'lin' | index in C.looks, as opt.look in convert()
export function makeDCP(C, sel, proj = 'adobe') {
  const lin = sel === 'lin', look = sel !== '' && !lin ? C.looks[+sel] : null, p0 = C.projections[proj], p = look ? {...p0, slots: p0.look_slots} : p0;
  const T = [[50708, 2, 'Sony ' + p.model + '\0'], ...profileTags(p, look, lin), [50942, 2, 'F828 RGBE project\0']];
  if (!look) T.push([50932, 2, 'com.adobe\0']);
  return new Blob([new Uint8Array([0x49, 0x49, 0x52, 0x43, 8, 0, 0, 0]), ...ifd(T, 8, new Uint8Array(0)).parts], {type: 'application/octet-stream'});
}

export function convert(C, dec, opt) { const g = convertSteps(C, dec, opt); let r; do r = g.next(); while (!r.done); return r.value; }
// What a conversion needs to know before the pixels
export function setup(C, opt) {
  const lin = opt.look === 'lin', look = opt.look != null && opt.look !== '' && !lin ? C.looks[+opt.look] : null;   // embedded look (Real / Standard SOOC)
  const p0 = C.projections[opt.proj], p = look ? {...p0, slots: p0.look_slots} : p0, n = neutral(C, opt.wb), {FM: M, T} = sceneFM(C, p, n);
  return {lin, look, p, n, M, T, asn: asShot(p, n), ca: opt.ca !== false && opt.lens !== false};
}
// The DNG's pixels of rows a..b, worked out from rows y0..y1 (a strip, pool.js, or everything) of a w x h photo: from the 4 colours (img) or
// a stored 3-channel image (O3, denoised). Yields the fraction done while it reduces purple fringing.
export function* pixels(C, S, opt, img, O3, {a, b, y0, y1, w, h}) {
  const {p, asn} = S, peak = p.peak, PP = p.P.map(r => r.map((v, c) => v / p.n_ref[c])), bayer = opt.mode === 'bayer', N = w * (y1 - y0), out = new Float32Array(N * 3);
  const qw = bayer ? w & ~1 : w, qh = bayer ? Math.min(b, h & ~1) - a : b - a, q = new Uint16Array(bayer ? qh * qw : qh * qw * 3); let neg = 0;
  const st = Math.max(1, Math.floor(w / 256)), tw = Math.ceil(w / st), t0 = Math.ceil(a / st), tl = new Float32Array(tw * (Math.ceil(b / st) - t0) * 3);
  if (O3) out.set(O3); else for (let i = 0, o = 0, j = 0; i < N; i++, o += 4, j += 3) for (let k = 0; k < 3; k++) out[j + k] = PP[k][0] * img[o] + PP[k][1] * img[o + 1] + PP[k][2] * img[o + 2] + PP[k][3] * img[o + 3];
  for (let y = t0 * st, t = 0; y < b; y += st) for (let x = 0; x < w; x += st, t += 3) { const j = ((y - y0) * w + x) * 3; for (let k = 0; k < 3; k++) tl[t + k] = Math.max(0, out[j + k] / asn[k]); }
  if (opt.defringe && !opt.clean) { for (let i = 0; i < out.length; i++) out[i] /= asn[i % 3]; yield 0; yield* defringeSteps(out, w, y1 - y0, opt.half); for (let i = 0; i < out.length; i++) out[i] *= asn[i % 3]; }
  for (let y = a; y < b; y++) for (let x = 0; x < w; x++) {
    const i = ((y - y0) * w + x) * 3; if (out[i] < 0 || out[i + 1] < 0 || out[i + 2] < 0) neg++;
    if (bayer) { if (y - a >= qh || x >= qw) continue;
      const k = (y & 1) === (x & 1) ? 1 : (y & 1) === 0 ? 0 : 2;      // as the sensor: G (E) R / B G
      q[(y - a) * qw + x] = Math.round(Math.min(1, Math.max(0, out[i + k] / peak)) * 65535);
    } else for (let k = 0; k < 3; k++) q[((y - a) * w + x) * 3 + k] = Math.round(Math.min(1, Math.max(0, out[i + k] / peak)) * 65535);
  }
  return {q, neg, tl};
}
export function join(parts, w, h, mode) {      // strips, in order -> one result
  const cat = (T, k) => { const o = new T(parts.reduce((s, r) => s + r[k].length, 0)); let i = 0; for (const r of parts) { o.set(r[k], i); i += r[k].length; } return o; };
  return {q: cat(Uint16Array, 'q'), tl: cat(Float32Array, 'tl'), neg: parts.reduce((s, r) => s + r.neg, 0), w, h};
}
export function* convertSteps(C, dec, opt) {   // the same, yielding [fraction, what] while it reduces purple fringing
  const S = setup(C, opt), L = opt.L || emeraldDN(C, load4(dec, opt.half, S.ca ? C : null), opt.proj, S.n, opt.half);   // opt.L: already loaded (and edn-filtered); opt.out3: precomputed (denoised) project3; opt.clean: with its fringing already reduced
  const g = pixels(C, S, opt, L.img, opt.out3 || null, {a: 0, b: L.h, y0: 0, y1: L.h, w: L.w, h: L.h}); let r; while (!(r = g.next()).done) yield [r.value, 'removing purple fringing'];
  return finish(C, dec, opt, S, {...r.value, w: L.w, h: L.h});
}
// BaselineNoise, BaselineSharpness: Camera Raw then does less of what was already done here (as adobe_tags in f828_to_3ch.py)
const adobeTags = (l, c, s) => [...(Math.max(l, c) > 0 ? [[50731, 5, srat([1 - .4 * (l + c)], 1000)]] : []), ...(s > 0 ? [[50732, 5, srat([Math.max(.01, 1 - 2 * s)], 1000)]] : [])];
// The pixels (pixels(), or join() of strips) -> the DNG
export function finish(C, dec, opt, {lin, look, p, n, M, T, asn}, {q, tl, neg, w: W, h: H}) {
  const wbName = Array.isArray(opt.wb) ? 'grey' : opt.wb, {P, n_ref: nr} = p, h = opt.mode === 'bayer' ? H & ~1 : H, w = opt.mode === 'bayer' ? W & ~1 : W;
  const bw = opt.mode === 'bw'; if (bw) for (let i = 0; i < tl.length; i += 3) tl[i] = tl[i + 1] = tl[i + 2] = grey([tl[i], tl[i + 1], tl[i + 2]], mixOf(opt));
  const thumbStep = Math.max(1, Math.floor(W / 256)), tw = Math.ceil(W / thumbStep), th = Math.ceil(H / thumbStep);
  // thumbnail: as Camera Raw renders it at As Shot (auto exposure)
  const A = mm(XYZ_D50_TO_SRGB_THUMB, M), tn = tw * th, Ys = new Float32Array(tn);
  for (let i = 0; i < tn; i++) Ys[i] = M[1][0] * tl[i * 3] + M[1][1] * tl[i * 3 + 1] + M[1][2] * tl[i * 3 + 2];
  const g = Math.min(0.18 / Math.max(percentile(Ys, 50), 1e-4), 0.98 / Math.max(percentile(Ys, 99.5), 1e-4));
  const tdata = new Uint8Array(tn * 3);
  for (let i = 0; i < tn; i++) for (let k = 0; k < 3; k++) {
    let x = (A[k][0] * tl[i * 3] + A[k][1] * tl[i * 3 + 1] + A[k][2] * tl[i * 3 + 2]) * g; x = Math.min(1, Math.max(0, x));
    tdata[i * 3 + k] = Math.floor((x <= 0.0031308 ? 12.92 * x : 1.055 * x ** (1 / 2.4) - 0.055) * 255 + 0.5);
  }
  const native = C.native_ev ?? p.native_ev ?? -1.28, extra = bw ? [[50730, 10, srat([native + Math.log2(greyTop(p, n, mixOf(opt)))], 1000)], [50827, 2, (opt.name || 'raw.SRF') + '\0'], ...adobeTags(opt.denoise || 0, opt.denoise || 0, opt.sharpen || 0)]      // a monochrome camera: no colour tags
    : [...profileTags(p, look, lin),
    [50728, 5, srat(asn)], [50730, 10, srat([native - Math.log2(Math.max(...mv(P, n.map((v, i) => v / nr[i]))))], 1000)], [50827, 2, (opt.name || 'raw.SRF') + '\0'], ...adobeTags(opt.denoise || 0, opt.chroma ?? opt.denoise ?? 0, opt.sharpen || 0)];
  const info = {f828_rgbe: VERSION, mode: opt.mode, proj: opt.proj, wb: wbName, wb_K: T, neutral_RGBE: n.map(v => +v.toFixed(5)), dcp: look ? look.label : null,
    half: !!opt.half, denoise: +(opt.denoise || 0).toFixed(2), ...((opt.chroma ?? opt.denoise ?? 0) !== (opt.denoise || 0) ? {chroma: +opt.chroma.toFixed(2)} : {}), ...(opt.blotch ? {blotch: +opt.blotch.toFixed(2)} : {}), ...(opt.sharpen ? {sharpen: +opt.sharpen.toFixed(2)} : {}), ...(bw && opt.filter?.some(v => v) ? {filter: opt.filter} : {}), defringe: !!opt.defringe, rotate: opt.rotate || 0,
    source: opt.name || '', date: opt.date || '', converter: 'web', ...(opt.meta || {})}; if (opt.upscale) info.upscale = 2; if (opt.upscaler) info.upscaler = opt.upscaler;
  const distortion = opt.distortion !== false && opt.lens !== false, chroma = opt.ca !== false && opt.lens !== false;
  if (dec.focal && (distortion || chroma)) {      // distortion: DNG opcode; CA: already in the pixels (load4)
    const lc = distortion ? opcodeList3(C, dec.focal, bw ? 1 : 3) : null; if (lc) extra.push([51022, 7, lc.bytes]);
    info.lens = {focal_mm: dec.focal, zoom: lc ? +lc.zoom.toFixed(4) : 1, distortion, ca: chroma};
  }
  extra.push([270, 2, 'F828 RGBE ' + JSON.stringify(info) + '\0']);
  const blob = writeDNG(q, w, h, opt.mode === 'bayer', extra, bw ? 'DSC-F828 BW' : p.model, {data: tdata, w: tw, h: th}, ORIENT[(opt.rotate || 0) % 360], opt.date || '');
  return {blob, wb_K: T, neg: neg / (W * H), w, h, model: 'Sony ' + (bw ? 'DSC-F828 BW' : p.model)};
}

// ---------- emerald denoise (scripts/emerald_dn.py) ----------
// The edn- projections use the full-accuracy 4ch matrix; its one noisy chroma direction u (mostly G - E, orthogonal to
// the neutral) is replaced by a guided-filtered copy, guide = luminance. Returns a new 4ch image (same layout as load4).
function box(src, W, H, r) {      // scipy uniform_filter(size 2r+1, mode 'reflect'), separable
  const n = 2 * r + 1, tmp = new Float32Array(W * H), out = new Float32Array(W * H);
  const ix = (i, m) => (i < 0 ? -i - 1 : i >= m ? 2 * m - 1 - i : i);
  for (let y = 0; y < H; y++) { const o = y * W; let s = 0; for (let k = -r; k <= r; k++) s += src[o + ix(k, W)];
    for (let x = 0; x < W; x++) { tmp[o + x] = s / n; s += src[o + ix(x + r + 1, W)] - src[o + ix(x - r, W)]; } }
  for (let x = 0; x < W; x++) { let s = 0; for (let k = -r; k <= r; k++) s += tmp[ix(k, H) * W + x];
    for (let y = 0; y < H; y++) { out[y * W + x] = s / n; s += tmp[ix(y + r + 1, H) * W + x] - tmp[ix(y - r, H) * W + x]; } }
  return out;
}
function guided(I, p, W, H, r, eps) {
  const N = W * H, Ip = new Float32Array(N), II = new Float32Array(N);
  for (let i = 0; i < N; i++) { Ip[i] = I[i] * p[i]; II[i] = I[i] * I[i]; }
  const mI = box(I, W, H, r), mp = box(p, W, H, r), mIp = box(Ip, W, H, r), mII = box(II, W, H, r), a = new Float32Array(N), b = new Float32Array(N);
  for (let i = 0; i < N; i++) { a[i] = (mIp[i] - mI[i] * mp[i]) / (mII[i] - mI[i] * mI[i] + eps); b[i] = mp[i] - a[i] * mI[i]; }
  const ma = box(a, W, H, r), mb = box(b, W, H, r), q = new Float32Array(N);
  for (let i = 0; i < N; i++) q[i] = ma[i] * I[i] + mb[i];
  return q;
}
export function chromaDir(fm, n) {   // unit 4-vector orthogonal to n that fm diag(1/n) amplifies most
  const nn = Math.hypot(...n), nh = n.map(v => v / nn), B = [];
  for (let e = 0; e < 4 && B.length < 3; e++) {
    let v = [0, 1, 2, 3].map(i => (i === e ? 1 : 0)); const d = v.reduce((s, x, i) => s + x * nh[i], 0); v = v.map((x, i) => x - d * nh[i]);
    for (const b of B) { const t = v.reduce((s, x, i) => s + x * b[i], 0); v = v.map((x, i) => x - t * b[i]); }
    const l = Math.hypot(...v); if (l > 1e-6) B.push(v.map(x => x / l));
  }
  const GB = fm.map(row => B.map(b => b.reduce((s, x, j) => s + x * row[j] / n[j], 0)));     // 3x3
  const A = [0, 1, 2].map(i => [0, 1, 2].map(j => GB.reduce((s, r) => s + r[i] * r[j], 0)));
  let w = [1, 0.7, 0.3]; for (let it = 0; it < 500; it++) { const z = mv(A, w), l = Math.hypot(...z); w = z.map(v => v / l); }
  return [0, 1, 2, 3].map(j => B.reduce((s, b, k) => s + w[k] * b[j], 0));
}
export function emeraldDN(C, L, proj, n, half) {
  const p = C.projections[proj]; if (!p || !p.fm_full) return L;
  const r = Math.max(1, Math.floor(C.edn.radius / (half ? 2 : 1))), u = chromaDir(p.fm_full, n), F1 = C.FM_adobe[1], N = L.w * L.h;
  const Y = new Float32Array(N), c = new Float32Array(N);
  for (let i = 0; i < N; i++) { const o = i * 4; let y = 0, s = 0;
    for (let k = 0; k < 4; k++) { y += F1[k] * L.img[o + k] / n[k]; s += u[k] * L.img[o + k]; } Y[i] = Math.max(0, y); c[i] = s; }
  const p99 = Math.max(percentile(Y, 99), 1e-6); for (let i = 0; i < N; i++) Y[i] /= p99;
  const cs = guided(Y, c, L.w, L.h, r, C.edn.eps), img = new Float32Array(L.img.length);
  for (let i = 0; i < N; i++) { const o = i * 4, d = cs[i] - c[i]; for (let k = 0; k < 4; k++) img[o + k] = L.img[o + k] + u[k] * d; }
  return {...L, img};
}
// Where the Luma slider starts: base (%) at ISO 64, eased off to 65 % of that at ISO 800, so that high ISO keeps some grain, and never above 80, where simulated and real photos match best. Brightening the photo
// by ev stops counts like raising the ISO (the sensor's shadow noise is the same number of electrons at every ISO). In steps of 5.
const EASE = [[0, 1], [.644, .92], [1.644, .82], [2.644, .72], [3.644, .65]];      // stops above ISO 64
export function lumaAt(base, iso = 64, ev = 0) {
  const x = Math.max(0, Math.log2((+iso || 64) / 64)) + Math.max(0, ev), i = EASE.findIndex(e => e[0] > x); let f = .65;
  if (i > 0) { const [a, p] = EASE[i - 1], [b, q] = EASE[i]; f = p + (q - p) * (x - a) / (b - a); }
  return Math.min(80, 5 * Math.round(base * f / 5));
}
