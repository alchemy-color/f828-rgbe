// The heavy work on all processor cores: the photo is cut into strips of rows, each done by a background worker (worker.js)
// with enough rows around it that the cuts do not show. Without workers everything runs in the page, as before.
import * as K from './convert.js?v=81';
import {decode} from './srf.js?v=81';
import {gauss} from './blotch.js?v=81';
import {gain, REACH} from './sharpen.js?v=81';

const N = Math.max(1, Math.min(8, (navigator.hardwareConcurrency || 4) - 1));
let ws = null, C = null, id = 0; const queue = [];
function lost() { const w = ws; ws = null; for (const x of w || []) { x.terminate(); if (x.job) x.job.no(new Error('worker')); } for (const j of queue.splice(0)) j.no(new Error('worker')); }
export function init(calib) {
  C = calib;
  try { ws = Array.from({length: N}, () => { const w = new Worker(new URL('./worker.js?v=81', import.meta.url), {type: 'module'}); w.postMessage({calib}); w.onerror = lost;
    w.onmessage = ({data: m}) => { const j = w.job; if (!j || m.id !== j.id) return; if (m.step !== undefined) { j.step && j.step(m.step); return; } w.job = null; next(); m.error ? j.no(new Error(m.error)) : j.yes(m.out); }; return w; });
  } catch (e) { ws = null; }
}
function next() { for (const w of ws || []) if (!w.job && queue.length) { const j = w.job = queue.shift(); w.postMessage({id: j.id, op: j.op, arg: j.arg}, j.move); } }
function run(op, arg, move = [], step = null) { return new Promise((yes, no) => { if (!ws) return no(new Error('worker')); queue.push({id: ++id, op, arg, move, step, yes, no}); next(); }); }
const gone = e => { if (e.message !== 'worker') throw e; };      // the workers are gone: do it here; other errors are real

// strips [a, b) of h rows with m rows around them, all starting on even rows
function cuts(h, m) { const n = Math.min(N, Math.max(1, Math.floor(h / 64))), at = k => k === n ? h : Math.round(h * k / n / 2) * 2;
  return Array.from({length: n}, (_, k) => { const a = at(k), b = at(k + 1); return {a, b, y0: Math.max(0, a - m), y1: Math.min(h, b + m)}; }); }
async function strips(op, list, arg, step) {
  const f = list.map(() => 0); return Promise.all(list.map((c, i) => { const [x, move] = arg(c); return run(op, {...c, ...x}, move, step && (v => { f[i] = v; step(f.reduce((s, q) => s + q, 0) / f.length); })); })); }
const rawOf = (d, c) => { const raw = d.raw.slice(c.y0 * d.W, c.y1 * d.W); return {d: {raw, W: d.W, H: c.y1 - c.y0, y0: c.y0, fullH: d.H, mean: K.meansOf(d), black: d.black, white: d.white, pattern: d.pattern, focal: d.focal}}; };

// a raw file -> {dec, L}: decoded, and its half-size image
export async function open(file, focal, ca) {
  try { return await run('open', {file, focal, ca}); } catch (e) { gone(e); }
  const dec = Object.assign(decode(await file.arrayBuffer()), {focal}); return {dec, L: K.load4(dec, true, ca ? C : null)};
}
// the full-size image, as K.load4(d, false, C)
export async function full(d, ca) {
  try { const r = await strips('full', cuts(d.H, 16), c => { const x = rawOf(d, c); return [{...x, ca}, [x.d.raw.buffer]]; });
    const img = new Float32Array(d.W * d.H * 4); let o = 0, clip = 0; for (const s of r) { img.set(s.img, o); o += s.img.length; clip += s.clip; } return {img, w: d.W, h: d.H, clipFrac: clip / (d.W * d.H)};
  } catch (e) { gone(e); return K.load4(d, false, ca ? C : null); }
}
// purple fringing of a white-balanced 3-channel image, in place, as K.defringeRGB
export async function defringe(cam, w, h, half, step) {
  try { const r = await strips('defringe', cuts(h, 80), c => { const x = cam.slice(c.y0 * w * 3, c.y1 * w * 3); return [{cam: x, w, half}, [x.buffer]]; }, step); let o = 0; for (const s of r) { cam.set(s, o); o += s.length; }
  } catch (e) { gone(e); for (const f of K.defringeSteps(cam, w, h, half)) { step(f); await new Promise(r => setTimeout(r, 0)); } }
  return cam;
}
// blotch.js gauss, in a worker
export async function blur(a, w, h, sigma, cut) { try { return await run('blur', {a, w, h, sigma, cut}); } catch (e) { gone(e); return gauss(a, w, h, sigma, cut); } }
// brightness -> what sharpening multiplies each pixel by, in place (sharpen.js gain)
export async function sharpen(Y, w, h, set) {
  try { const r = await strips('sharpen', cuts(h, REACH), c => { const x = Y.slice(c.y0 * w, c.y1 * w); return [{Y: x, w, set}, [x.buffer]]; }); let o = 0; for (const s of r) { Y.set(s, o); o += s.length; }
  } catch (e) { gone(e); Y.set(gain(Y, w, h, set)); }
  return Y;
}
// raw or denoised image -> DNG, as K.convert
export async function convert(d, opt, step) {
  const o = {...opt, L: null, out3: null}, S = K.setup(C, opt); let out3 = opt.out3 || null, w = d.W, h = d.H;
  if (opt.half) { const L = K.load4(d, true, S.ca ? C : null); w = L.w; h = L.h; out3 = out3 || K.project3(C, L, opt.proj); }
  try {
    const r = await strips('convert', cuts(h, out3 ? 80 : 96), c => { if (!out3) { const x = rawOf(d, c); return [{...x, w, h, opt: o}, [x.d.raw.buffer]]; } const x = out3.slice(c.y0 * w * 3, c.y1 * w * 3); return [{out3: x, w, h, opt: o}, [x.buffer]]; }, opt.defringe ? step : null);
    return K.finish(C, d, opt, S, K.join(r, w, h, opt.mode));
  } catch (e) { gone(e); }
  const g = K.convertSteps(C, d, {...opt, L: opt.L || null}); let s; while (!(s = g.next()).done) { step(s.value[0]); await new Promise(r => setTimeout(r, 0)); } return s.value;
}
