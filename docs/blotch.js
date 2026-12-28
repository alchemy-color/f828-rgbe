// Luma / chroma split and the Blotches slider: port of scripts/neural_dn.py blend and scripts/blotch.py (explained there).
export const LUM = [0.25, 0.65, 0.1];                     // brightness of the white-balanced 3 channels
const SIG = [1, 2, 4, 8, 16], BETA = [.0203, .0077, .0022, .00057];
export const RAW = [1, 1, 1, 1], DECODED = [.06, .14, .38, .7];

// a -> b: the change in brightness (the same on all three channels) by l, the rest by c
export function blend(a, b, l, c) {
  if (l >= 1 && c >= 1) return b.slice(); const o = new Float32Array(a.length), [p, q, s] = LUM;
  for (let i = 0; i < o.length; i += 3) { const r = b[i] - a[i], g = b[i + 1] - a[i + 1], u = b[i + 2] - a[i + 2], y = (l - c) * (p * r + q * g + s * u); o[i] = a[i] + c * r + y; o[i + 1] = a[i + 1] + c * g + y; o[i + 2] = a[i + 2] + c * u + y; }
  return o;
}
// scipy gaussian_filter(a, sigma, mode='nearest', truncate=cut), one plane
export function gauss(a, w, h, sigma, cut) {
  const r = Math.floor(cut * sigma + .5), k = new Float64Array(r + 1), t = new Float32Array(w * h), out = new Float32Array(w * h), row = new Float64Array(w), line = new Float64Array(w + 2 * r); let s = 0;
  for (let i = 0; i <= r; i++) { k[i] = Math.exp(-.5 * (i / sigma) ** 2); s += i ? 2 * k[i] : k[i]; } for (let i = 0; i <= r; i++) k[i] /= s;
  for (let y = 0; y < h; y++) { for (let x = 0, p = y * w; x < w; x++) row[x] = k[0] * a[p + x];
    for (let i = 1; i <= r; i++) { const u = Math.max(0, y - i) * w, d = Math.min(h - 1, y + i) * w, g = k[i]; for (let x = 0; x < w; x++) row[x] += g * (a[u + x] + a[d + x]); } t.set(row, y * w); }
  for (let y = 0; y < h; y++) { const p = y * w; for (let x = -r; x < w + r; x++) line[x + r] = t[p + Math.min(w - 1, Math.max(0, x))];
    for (let x = 0; x < w; x++) row[x] = k[0] * line[x + r]; for (let i = 1; i <= r; i++) { const g = k[i], lo = r - i, hi = r + i; for (let x = 0; x < w; x++) row[x] += g * (line[x + lo] + line[x + hi]); } out.set(row, p); }
  return out;
}
// lo: the picture in 2x2 sensor pixels (w x h x 3, white-balanced) -> what to add to its red and blue, two planes.
// p: C.projections[...]; [full, read]: decoder.js noise() at the photo's ISO; white: the value a clipped neutral has in lo; blur: gauss, or the workers' (pool.js)
export async function lumps(lo, w, h, n, p, amount, [full, read], left, white, blur) {
  const N = w * h, wb = p.P.map(r => r.reduce((s, v, k) => s + v * n[k] / p.n_ref[k], 0)), A = p.P.map((r, i) => r.map((v, k) => v / p.n_ref[k] / wb[i])), m = [0, 1, 2, 3].map(k => LUM.reduce((s, v, i) => s + v * A[i][k], 0));
  const q = m.map((v, k) => (A[0][k] - v) ** 2 + (A[2][k] - v) ** 2), k1 = white * q.reduce((s, v, k) => s + v * n[k], 0) / full, k0 = white ** 2 * q.reduce((s, v) => s + v, 0) * read ** 2;
  const Y = new Float32Array(N), c = [new Float32Array(N), new Float32Array(N)]; for (let i = 0, j = 0; i < N; i++, j += 3) { const y = Y[i] = LUM[0] * lo[j] + LUM[1] * lo[j + 1] + LUM[2] * lo[j + 2]; c[0][i] = lo[j] - y; c[1][i] = lo[j + 2] - y; }
  const [Ys, ...G] = await Promise.all([blur(Y, w, h, 2, 4), ...SIG.flatMap(s => c.map(a => blur(a, w, h, s, 3)))]), x = [new Float32Array(N), new Float32Array(N)];
  await Promise.all(BETA.map(async (beta, i) => {
    const [a, b, a1, b1] = G.slice(2 * i, 2 * i + 4), d = new Float32Array(N), f = new Float32Array(N), e2 = new Float32Array(N); for (let j = 0; j < N; j++) { d[j] = a[j] - a1[j]; f[j] = b[j] - b1[j]; e2[j] = d[j] * d[j] + f[j] * f[j]; }
    const e = await blur(e2, w, h, 1.5 * SIG[i + 1], 2), top = Math.min(1, 1.25 * amount);
    for (let j = 0; j < N; j++) { const y = Ys[j], t = Math.min(1, Math.max(0, Math.log2(Math.max(y / white, 1e-5) / .1) / 3)), v = k1 * Math.max(y, 0) + k0, z = Math.min(1, Math.max(0, 3 * amount * (1 - .6 * t) * beta * left[i] ** 2 * v / Math.max(e[j], 1e-20))) * top; x[0][j] -= d[j] * z; x[1][j] -= f[j] * z; }
  }));
  return x;
}
// Row Y (width W) of a lumps() plane seen at s pixels per lump pixel
export function lumpRow(a, w, h, s, Y, W, out) {
  const y = Math.min(h - 1, Math.max(0, (Y + .5) / s - .5)), y0 = Math.floor(y), ay = y - y0, p = y0 * w, q = Math.min(h - 1, y0 + 1) * w;
  for (let X = 0; X < W; X++) { const x = Math.min(w - 1, Math.max(0, (X + .5) / s - .5)), x0 = Math.floor(x), x1 = Math.min(w - 1, x0 + 1), ax = x - x0; out[X] = (a[p + x0] * (1 - ax) + a[p + x1] * ax) * (1 - ay) + (a[q + x0] * (1 - ax) + a[q + x1] * ax) * ay; }
}
// scripts/blotch.py reduce, in place on a (W x H x 3, white-balanced); half: a is the half-size picture
export async function reduce(a, W, H, half, n, p, amount, noise, blur = gauss) {
  if (!(amount > 0)) return a; const s = half ? 1 : 2, w = Math.floor(W / s), h = Math.floor(H / s), white = Math.max(...p.P.map(r => r.reduce((t, v, k) => t + v * n[k] / p.n_ref[k], 0))); let lo = a;
  if (s > 1) { lo = new Float32Array(w * h * 3); for (let y = 0, o = 0; y < h; y++) for (let x = 0; x < w; x++) for (let k = 0, i = (2 * y * W + 2 * x) * 3; k < 3; k++, i++) lo[o++] = (a[i] + a[i + 3] + a[i + 3 * W] + a[i + 3 * W + 3]) / 4; }
  const x = await lumps(lo, w, h, n, p, amount, noise, RAW, white, blur), r = new Float32Array(W), b = new Float32Array(W);
  for (let y = 0, i = 0; y < H; y++) { lumpRow(x[0], w, h, s, y, W, r); lumpRow(x[1], w, h, s, y, W, b); for (let X = 0; X < W; X++, i += 3) { a[i] += r[X]; a[i + 1] -= (LUM[0] * r[X] + LUM[2] * b[X]) / LUM[1]; a[i + 2] += b[X]; } }
  return a;
}
