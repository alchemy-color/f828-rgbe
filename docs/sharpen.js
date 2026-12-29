// The Sharpen slider: port of scripts/sharpen.py (explained there). Works on the brightness of the finished picture.
import {gauss} from './blotch.js?v=82';
export const REACH = 34;                                 // rows and columns a part needs around it
const RADIUS = {1: .9, 2: 1.3}, STEP = {1: [.5, .5, .5, .5, .5], 2: [.47, .53, .6, .72, .93]}, LEFT = {1: [1.08, .51], 2: [1, .465]}, ISOS = [64, 100, 200, 400, 800];
// 2x -> 1x by plain averages (w x h x 3 -> half); put(i, value) takes each sample
export function shrink(a, w, h, put) { const r = 3 * w; for (let y = 0, i = 0; y < h; y += 2) for (let x = 0, o = y * r; x < w; x += 2, o += 6) for (let k = 0; k < 3; k++, i++) put(i, (a[o + k] + a[o + k + 3] + a[o + k + r] + a[o + k + r + 3]) / 4); }
export function strength(amount, iso, size) { const l = Math.log2, x = Math.min(800, Math.max(64, iso)), i = Math.min(3, ISOS.findLastIndex(v => v <= x)), t = l(x / ISOS[i]) / l(ISOS[i + 1] / ISOS[i]), s = STEP[size]; return 2 * amount * (s[i] + (s[i + 1] - s[i]) * t); }
// Y: brightness (w x h, a clipped neutral = 1) -> what to multiply each pixel by. noise: decoder.js noise()
export function gain(Y, w, h, {k, noise: [fw, rd], luma, size}) {
  const N = w * h, y = new Float32Array(N), e = new Float32Array(N), p = new Float32Array(N); for (let i = 0; i < N; i++) { p[i] = Math.max(Y[i], 0); y[i] = Math.max(Y[i], 1e-5); e[i] = Math.sqrt(y[i]); }
  const v = gauss(p, w, h, 3, 4), b = gauss(e, w, h, RADIUS[size], 4); let q = gauss(e, w, h, 2 * size, 4); for (let i = 0; i < N; i++) q[i] = (e[i] - q[i]) ** 2; q = gauss(q, w, h, 2 * size, 4);
  const [f, left] = LEFT[size], c = f * Math.hypot(left, 1 - luma), out = p, lo = new Float32Array(w), hi = new Float32Array(w);
  for (let r = 0; r < h; r++) {
    const o = r * w, u = Math.max(0, r - 1) * w, d = Math.min(h - 1, r + 1) * w; for (let x = 0; x < w; x++) { lo[x] = Math.min(y[u + x], y[o + x], y[d + x]); hi[x] = Math.max(y[u + x], y[o + x], y[d + x]); }
    for (let x = 0; x < w; x++) { const i = o + x, a = x ? x - 1 : 0, z = x < w - 1 ? x + 1 : x, m = Math.min(lo[a], lo[x], lo[z]), M = Math.max(hi[a], hi[x], hi[z]), g = .25 * (M - m), s = Math.max(v[i], 1e-4);
      const on = Math.min(1, Math.max(0, Math.sqrt(q[i]) / (c * Math.sqrt(s / fw + rd * rd) / (2 * Math.sqrt(s + rd))) - 1.2)), t = Math.max(e[i] + k * (e[i] - b[i]), 0) ** 2;
      out[i] = Math.max(0, Math.min(M + g, Math.max(m - g, y[i] + on * (t - y[i])))) / y[i]; }
  }
  return out;
}
