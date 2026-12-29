// One background worker of pool.js: a strip of a photo, or a raw to open.
import * as K from './convert.js?v=82';
import {decode} from './srf.js?v=82';
import {gauss} from './blotch.js?v=82';
import {gain} from './sharpen.js?v=82';
let C = null;
const ops = {
  blur({a, w, h, sigma, cut}) { const x = gauss(a, w, h, sigma, cut); return [x, [x.buffer]]; },
  sharpen({Y, w, set, a, b, y0, y1}) { const x = gain(Y, w, y1 - y0, set).slice((a - y0) * w, (b - y0) * w); return [x, [x.buffer]]; },
  async open({file, focal, ca}) { const dec = Object.assign(decode(await file.arrayBuffer()), {focal}), L = K.load4(dec, true, ca ? C : null); return [{dec, L}, [dec.raw.buffer, L.img.buffer, L.clip.buffer]]; },
  full({d, ca, a, b, y0}) { const L = K.load4(d, false, ca ? C : null), img = L.img.slice((a - y0) * d.W * 4, (b - y0) * d.W * 4), lim = d.white - 64; let clip = 0;
    for (let i = (a - y0) * d.W, e = (b - y0) * d.W; i < e; i++) if (d.raw[i] >= lim) clip++; return [{img, clip}, [img.buffer]]; },
  defringe({cam, w, half, a, b, y0, y1}, step) { for (const f of K.defringeSteps(cam, w, y1 - y0, half)) step(f); const x = cam.slice((a - y0) * w * 3, (b - y0) * w * 3); return [x, [x.buffer]]; },
  convert(s, step) { const S = K.setup(C, s.opt), g = K.pixels(C, S, s.opt, s.d ? K.load4(s.d, false, S.ca ? C : null).img : null, s.out3 || null, s); let r; while (!(r = g.next()).done) step(r.value); return [r.value, [r.value.q.buffer, r.value.tl.buffer]]; },
};
onmessage = async ({data: m}) => {
  if (m.calib) { C = m.calib; return; }
  try { const [out, move] = await ops[m.op](m.arg, f => postMessage({id: m.id, step: f})); postMessage({id: m.id, out}, move); } catch (e) { postMessage({id: m.id, error: e.message || String(e)}); }
};
