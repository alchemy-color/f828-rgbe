// Neural denoise in the browser: port of scripts/neural_dn.py.
// Model: darktable's "rawdenoise-nind" linear variant (UtNet2 trained on RawNIND, B. Brummer / UCLouvain, GPL-3.0;
// see models/README.md). Lin Rec.2020 in and out, 512x512 tiles, 48 px feathered overlap, per-tile per-channel gain match.
// Runs on onnxruntime-web: WebGPU when the browser has it (checked for NaN on the first tile), else WebAssembly.
const ORT = 'https://cdn.jsdelivr.net/npm/onnxruntime-web@1.31.1/dist/';
const TILE = 512, OVL = 48;
const BRAD_D50_D65 = [[0.9555766, -0.0230393, 0.0631636], [-0.0282895, 1.0099416, 0.0210077], [0.0122982, -0.0204830, 1.3299098]];
const XYZ_2020 = [[1.7166512, -0.3556708, -0.2533663], [-0.6666844, 1.6164812, 0.0157685], [0.0176399, -0.0427706, 0.9421031]];
const mm = (A, B) => A.map(r => B[0].map((_, j) => r.reduce((s, v, k) => s + v * B[k][j], 0)));
function inv3(m) {
  const [[a, b, c], [d, e, f], [g, h, i]] = m, A = e * i - f * h, B = f * g - d * i, Cc = d * h - e * g, det = a * A + b * B + c * Cc;
  return [[A, c * h - b * i, b * f - c * e], [B, a * i - c * g, c * d - a * f], [Cc, b * g - a * h, a * e - b * d]].map(r => r.map(v => v / det));
}

let ort = null, sess = null, backend = '';
export const MODEL_URL = new URL('models/model_linear.onnx', import.meta.url).href;
export const backendName = () => backend;

async function session(url, force) {
  if (sess && !force) return sess;
  if (!ort) { ort = await import(ORT + 'ort.webgpu.min.mjs'); ort.env.wasm.wasmPaths = ORT; ort.env.logLevel = 'error'; }
  const eps = force === 'wasm' || !navigator.gpu ? ['wasm'] : ['webgpu', 'wasm'];
  sess = await ort.InferenceSession.create(url || MODEL_URL, {executionProviders: eps, graphOptimizationLevel: 'all'});
  backend = eps[0]; return sess;
}

const feather = n => { const w = new Float32Array(n).fill(1); for (let i = 0; i < OVL; i++) { const r = (i + 1) / (OVL + 1); w[i] = r; w[n - 1 - i] = r; } return w; };
const reflect = (i, n) => { while (i < 0 || i >= n) i = i < 0 ? -i : 2 * (n - 1) - i; return i; };
function starts(n) { const s = []; const step = TILE - 2 * OVL; for (let v = 0; v <= Math.max(1, n - TILE); v += step) s.push(v); if (s[s.length - 1] !== n - TILE) s.push(n - TILE); return s; }

// rgb: Float32 H*W*3 lin Rec.2020 -> denoised (same layout)
async function run(rgb, W, H, progress, url) {
  let s = await session(url);
  const Hp = Math.max(H, TILE), Wp = Math.max(W, TILE), ys = starts(Hp), xs = starts(Wp), fw = feather(TILE);
  const acc = new Float32Array(Hp * Wp * 3), wsum = new Float32Array(Hp * Wp), t = new Float32Array(3 * TILE * TILE), P = TILE * TILE;
  const n = ys.length * xs.length; let k = 0;
  for (const y0 of ys) for (const x0 of xs) {
    const m = [0, 0, 0];
    for (let y = 0; y < TILE; y++) { const sy = reflect(y0 + y, H); for (let x = 0; x < TILE; x++) {
      const si = (sy * W + reflect(x0 + x, W)) * 3, ti = y * TILE + x;
      for (let c = 0; c < 3; c++) { const v = rgb[si + c]; t[c * P + ti] = v; m[c] += v; } } }
    let o;
    for (;;) {
      o = (await s.run({[s.inputNames[0]]: new ort.Tensor('float32', t, [1, 3, TILE, TILE])}))[s.outputNames[0]].data;
      if (backend === 'webgpu' && !Number.isFinite(o[0] + o[P] + o[2 * P] + o[P >> 1])) { s = await session(url, 'wasm'); continue; }
      break;
    }
    const g = [0, 1, 2].map(c => { let so = 0; for (let i = c * P; i < (c + 1) * P; i++) so += o[i]; return (m[c] / P + 1e-6) / (so / P + 1e-6); });
    for (let y = 0; y < TILE; y++) for (let x = 0; x < TILE; x++) {
      const wt = fw[y] * fw[x], di = (y0 + y) * Wp + x0 + x, ti = y * TILE + x;
      for (let c = 0; c < 3; c++) acc[di * 3 + c] += o[c * P + ti] * g[c] * wt;
      wsum[di] += wt;
    }
    k++; if (progress) progress(k, n);
    await new Promise(r => setTimeout(r, 0));
  }
  const out = new Float32Array(H * W * 3);
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) { const di = y * Wp + x, oi = (y * W + x) * 3; for (let c = 0; c < 3; c++) out[oi + c] = acc[di * 3 + c] / wsum[di]; }
  return out;
}

// Fine texture the model smoothed away, put back where it is clearly more than noise: scripts/neural_dn.py keep_detail. In place on d.
function keepDetail(x, d, W, H) {
  const N = W * H, F = () => new Float32Array(N), line = new Float32Array(Math.max(W, H));
  const box = (a, r) => { const n = 2 * r + 1, run = (o, st, m) => { for (let i = 0; i < m; i++) line[i] = a[o + i * st]; let s = 0; for (let i = -r; i <= r; i++) s += line[Math.min(m - 1, Math.max(0, i))];
    for (let i = 0; i < m; i++) { a[o + i * st] = s / n; s += line[Math.min(m - 1, i + r + 1)] - line[Math.max(0, i - r)]; } };
    for (let i = 0; i < W; i++) run(i, W, H); for (let i = 0; i < H; i++) run(i * W, 1, W); return a; };
  const rY = F(), Y = F(), E = F(), lum = (a, j) => 0.2627 * a[j] + 0.6780 * a[j + 1] + 0.0593 * a[j + 2];
  for (let i = 0; i < N; i++) { Y[i] = lum(d, i * 3); rY[i] = lum(x, i * 3) - Y[i]; E[i] = rY[i] * rY[i]; }
  box(E, 2); const T = box(new Float32Array(Y), 2); for (let i = 0; i < N; i++) T[i] = (Y[i] - T[i]) ** 2; box(T, 2);      // energy removed, texture kept
  const pc = (a, q) => { const k = (a.length - 1) * q, f = Math.floor(k); return a[f] + (a[Math.min(a.length - 1, f + 1)] - a[f]) * (k - f); };
  const some = []; for (let y = 0; y < H; y += 7) for (let i = 0; i < W; i += 7) some.push(Y[y * W + i]);
  const lo = Math.max(pc(Float32Array.from(some).sort(), 0.01), 1e-4), level = v => Math.min(40, Math.max(0, 2 * Math.log2(Math.max(v, lo) / lo)));
  const bins = Array.from({length: 41}, () => []), at = [], noise = [];                                                  // per half stop
  for (let y = 0; y < H; y += 3) for (let i = 0; i < W; i += 3) { const p = y * W + i; bins[Math.floor(level(Y[p]))].push(p); }
  bins.forEach((b, k) => { if (b.length <= 300) return; const t = pc(Float32Array.from(b, p => T[p]).sort(), 0.2); at.push(k + 0.5); noise.push(pc(Float32Array.from(b.filter(p => T[p] <= t), p => E[p]).sort(), 0.5)); });
  if (!at.length) return d;
  const w = F(), last = at.length - 1;
  for (let i = 0; i < N; i++) { const l = level(Y[i]); let s; if (l <= at[0]) s = noise[0]; else if (l >= at[last]) s = noise[last]; else { let k = 0; while (at[k + 1] < l) k++; s = noise[k] + (noise[k + 1] - noise[k]) * (l - at[k]) / (at[k + 1] - at[k]); }
    const q = Math.min(1, Math.max(0, ((E[i] + 0.5 * T[i]) / Math.max(s, 1e-12) - 1.5) / 2.5)); w[i] = q * q * (3 - 2 * q); }
  box(w, 1);
  for (let i = 0; i < N; i++) for (let j = i * 3, k = 0; k < 3; k++, j++) d[j] += w[i] * (0.25 * rY[i] + 0.75 * (x[j] - d[j]));      // colour noise a little less
  return d;
}

// cam: Float32 W*H*3 white-balanced camera values (white = 1,1,1); M: camera -> XYZ D50. Returns blended by amount (0..1).
// one run at a time: onnxruntime crashes when two sessions or runs overlap (e.g. denoise toggled quickly)
let queue = Promise.resolve();
export function denoise(...args) { const r = queue.then(() => denoiseRun(...args)); queue = r.catch(() => {}); return r; }
async function denoiseRun(cam, W, H, M, amount, progress, url) {
  if (!(amount > 0)) return cam;
  const A = mm(mm(XYZ_2020, BRAD_D50_D65), M), Ai = inv3(A), N = W * H, rgb = new Float32Array(N * 3), G = [];
  for (let i = 0; i < N; i++) for (let k = 0; k < 3; k++) {
    rgb[i * 3 + k] = A[k][0] * cam[i * 3] + A[k][1] * cam[i * 3 + 1] + A[k][2] * cam[i * 3 + 2];
  }
  const step = Math.max(1, Math.floor(N / 200000)); for (let i = 0; i < N; i += step) G.push(rgb[i * 3 + 1]); G.sort((a, b) => a - b);
  const scale = Math.max(G[Math.min(G.length - 1, Math.floor(0.995 * (G.length - 1)))], 1e-3);
  for (let i = 0; i < rgb.length; i++) rgb[i] /= scale;
  const d = keepDetail(rgb, await run(rgb, W, H, progress, url), W, H), out = new Float32Array(N * 3);
  for (let i = 0; i < N; i++) for (let k = 0; k < 3; k++) {
    const v = (Ai[k][0] * d[i * 3] + Ai[k][1] * d[i * 3 + 1] + Ai[k][2] * d[i * 3 + 2]) * scale;
    out[i * 3 + k] = amount >= 1 ? v : cam[i * 3 + k] + amount * (v - cam[i * 3 + k]);
  }
  return out;
}
