// GPU preview: the same profile render as convert.js render() (matrix -> highlight shoulder -> HueSatMap -> LookTable ->
// Adobe RGB tone curve -> sRGB), run per pixel in a WebGL2 fragment shader straight into the preview canvas.
// The per-photo setup (auto exposure, shoulder table) comes from convert.js renderPlan(), so both paths match.
import * as K from './convert.js?v=79';

const VS = `#version 300 es
in vec2 p; void main() { gl_Position = vec4(p, 0., 1.); }`;
const FS = `#version 300 es
precision highp float; precision highp int; precision highp sampler2D;
uniform sampler2D src, shT, hsmT, lutT, curveT;
uniform vec4 B0, B1, B2; uniform vec3 A0, A1, A2, asn, mixv; uniform int nc, bw, rot, useSh, useHsm, useLut, useCurve; uniform ivec2 srcWH, outWH;
uniform float gain, shK, shS; uniform int shN; uniform mat3 toSRGB;
uniform ivec3 hsmD, lutD; uniform int lutSrgb;
out vec4 o;
float srgbE(float x) { return x <= 0.0031308 ? 12.92 * x : 1.055 * pow(x, 1. / 2.4) - 0.055; }
vec3 tbl(sampler2D t, ivec3 D, int h, int s, int v) { return texelFetch(t, ivec2(s, v * D.x + h), 0).rgb; }
vec3 hsm(vec3 c, sampler2D t, ivec3 D, int srgbV) {        // Adobe HSV table, as convert.js hsmApply
  float mx = max(c.r, max(c.g, c.b)), mn = min(c.r, min(c.g, c.b)), d = mx - mn;
  if (mx <= 0.) return c;
  float h = 0.; if (d > 0.) h = mx == c.r ? (c.g - c.b) / d : mx == c.g ? 2. + (c.b - c.r) / d : 4. + (c.r - c.g) / d; if (h < 0.) h += 6.;
  float s = d / mx, hs = h * float(D.x) / 6.; int h0 = int(floor(hs)) % D.x, h1 = (h0 + 1) % D.x; float hf = hs - floor(hs);
  float ss = s * float(D.y - 1); int s0 = min(int(floor(ss)), D.y - 2); float sf = ss - float(s0);
  int v0 = 0; float vf = 0.;
  if (D.z > 1) { float vv = min(1., srgbV == 1 ? srgbE(min(1., mx)) : mx) * float(D.z - 1); v0 = min(int(floor(vv)), D.z - 2); vf = vv - float(v0); }
  vec3 e0 = mix(mix(tbl(t, D, h0, s0, v0), tbl(t, D, h0, s0 + 1, v0), sf), mix(tbl(t, D, h1, s0, v0), tbl(t, D, h1, s0 + 1, v0), sf), hf), e = e0;
  if (D.z > 1) { vec3 e1 = mix(mix(tbl(t, D, h0, s0, v0 + 1), tbl(t, D, h0, s0 + 1, v0 + 1), sf), mix(tbl(t, D, h1, s0, v0 + 1), tbl(t, D, h1, s0 + 1, v0 + 1), sf), hf); e = mix(e0, e1, vf); }
  h = mod(mod(h + e.x * 6. / 360., 6.) + 6., 6.); s = min(1., s * e.y); float v = mx * e.z;
  int k = int(floor(h)); float f = h - float(k), P = v * (1. - s), Q = v * (1. - s * f), T = v * (1. - s * (1. - f));
  k = k % 6;
  return k == 0 ? vec3(v, T, P) : k == 1 ? vec3(Q, v, P) : k == 2 ? vec3(P, v, T) : k == 3 ? vec3(P, Q, v) : k == 4 ? vec3(T, P, v) : vec3(v, P, Q);
}
float curve(float x) { float f = x * 4096.; int j = min(4095, int(floor(f))); float a = texelFetch(curveT, ivec2(j, 0), 0).r, b = texelFetch(curveT, ivec2(j + 1, 0), 0).r; return a + (b - a) * (f - float(j)); }
vec3 tone(vec3 c) {                                        // Adobe RGB tone: curve on max and min, middle keeps its place
  c = clamp(c, 0., 1.); float lo = min(c.r, min(c.g, c.b)), hi = max(c.r, max(c.g, c.b)), L0 = curve(lo), H0 = curve(hi);
  vec3 r; for (int i = 0; i < 3; i++) r[i] = hi > lo ? L0 + (H0 - L0) * (c[i] - lo) / (hi - lo) : L0;
  return r;
}
vec3 recover(vec3 v) {                                     // clipped highlights rebuilt, as convert.js recover
  v.g += smoothstep(.8, .95, v.g) * max(.5 * (v.r + v.b) - v.g, 0.);
  return mix(v, vec3((v.r + v.g + v.b) / 3.), smoothstep(.85, 1., min(v.r * asn.r, v.b * asn.b)));
}
void main() {
  ivec2 q = ivec2(gl_FragCoord.xy); q.y = outWH.y - 1 - q.y; ivec2 s;
  if (rot == 90) s = ivec2(q.y, srcWH.y - 1 - q.x); else if (rot == 180) s = ivec2(srcWH.x - 1 - q.x, srcWH.y - 1 - q.y);
  else if (rot == 270) s = ivec2(srcWH.x - 1 - q.y, q.x); else s = q;
  vec4 t = texelFetch(src, s, 0); vec3 v = nc == 4 ? vec3(dot(B0, t), dot(B1, t), dot(B2, t)) : t.rgb; if (bw == 1) v = vec3(dot(v, mixv)); v = recover(v);
  vec3 c = max(vec3(dot(A0, v), dot(A1, v), dot(A2, v)) * gain, 0.);
  if (useSh == 1) { float m = max(c.r, max(c.g, c.b));
    if (m > shK) { int i = min(shN - 1, int(floor((m - shK) / (shS - shK) * float(shN - 1) + .5))); vec2 yd = texelFetch(shT, ivec2(i, 0), 0).rg;
      c = c * (yd.x / m) * (1. - yd.y) + yd.x * yd.y; } }
  if (useHsm == 1) c = hsm(c, hsmT, hsmD, 0);
  if (useLut == 1) c = hsm(c, lutT, lutD, lutSrgb);
  if (useCurve == 1) c = tone(c); else c = min(c, 1.);
  c = clamp(toSRGB * c, 0., 1.);
  o = vec4(srgbE(c.r), srgbE(c.g), srgbE(c.b), 1.);
}`;

let gl = null, prog = null, U = {}, cache = {src: null, tex: null}, tabCache = new Map();
export function init(canvas) {
  cache = {src: null, tex: null}; tabCache = new Map(); U = {};
  gl = canvas.getContext('webgl2', {preserveDrawingBuffer: true, antialias: false, premultipliedAlpha: false});
  if (!gl) return false;
  const sh = (t, s) => { const o = gl.createShader(t); gl.shaderSource(o, s); gl.compileShader(o); if (!gl.getShaderParameter(o, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(o)); return o; };
  try { prog = gl.createProgram(); gl.attachShader(prog, sh(gl.VERTEX_SHADER, VS)); gl.attachShader(prog, sh(gl.FRAGMENT_SHADER, FS)); gl.linkProgram(prog);
    if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(prog)); } catch (e) { console.warn('GPU preview off:', e.message); gl = null; return false; }
  gl.useProgram(prog);
  const b = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  const loc = gl.getAttribLocation(prog, 'p'); gl.enableVertexAttribArray(loc); gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
  for (const n of ['src', 'shT', 'hsmT', 'lutT', 'curveT', 'A0', 'A1', 'A2', 'B0', 'B1', 'B2', 'asn', 'mixv', 'nc', 'bw', 'rot', 'useSh', 'useHsm', 'useLut', 'useCurve', 'srcWH', 'outWH', 'gain', 'shK', 'shS', 'shN', 'toSRGB', 'hsmD', 'lutD', 'lutSrgb'])
    U[n] = gl.getUniformLocation(prog, n);
  gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1);
  return true;
}
export const ok = () => !!gl;

function tex(unit, w, h, ifmt, fmt, data, old) {
  gl.activeTexture(gl.TEXTURE0 + unit); const t = old || gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, t);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
  gl.texImage2D(gl.TEXTURE_2D, 0, ifmt, w, h, 0, fmt, gl.FLOAT, data); return t;
}
function table(unit, key, w, h, data) {     // small float tables, kept while they are the same array
  const c = tabCache.get(unit);
  if (c && c.key === key) { gl.activeTexture(gl.TEXTURE0 + unit); gl.bindTexture(gl.TEXTURE_2D, c.t); return; }
  const t = tex(unit, w, h, gl.RGB32F, gl.RGB, data, c && c.t); tabCache.set(unit, {key, t});
}
function table1(unit, key, data, ifmt, fmt) {
  const c = tabCache.get(unit);
  if (c && c.key === key) { gl.activeTexture(gl.TEXTURE0 + unit); gl.bindTexture(gl.TEXTURE_2D, c.t); return; }
  const t = tex(unit, data.length / (fmt === gl.RG ? 2 : 1), 1, ifmt, fmt, data, c && c.t); tabCache.set(unit, {key, t});
}
const dummy = new Float32Array(3 * 4);

// Render the DNG through its profile into the canvas. Returns {ev, w, h} (ev = exposure used, as convert.js render()).
export function render(canvas, C, L, proj, n, rot, cam, prof) {
  const plan = K.renderPlan(C, L, proj, n, cam, prof), {pf, A, B, a3, nc, sh} = plan, W = rot % 180 ? L.h : L.w, H = rot % 180 ? L.w : L.h;
  if (canvas.width !== W || canvas.height !== H) { canvas.width = W; canvas.height = H; }
  gl.viewport(0, 0, W, H); gl.useProgram(prog);
  const src = cam || L.img;
  if (cache.src !== src) { cache.tex = tex(0, L.w, L.h, nc === 4 ? gl.RGBA16F : gl.RGB16F, nc === 4 ? gl.RGBA : gl.RGB, src, cache.tex); cache.src = src; }
  else { gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, cache.tex); }
  gl.uniform1i(U.src, 0);
  for (let k = 0; k < 3; k++) { gl.uniform3fv(U['A' + k], A[k]); if (B) gl.uniform4fv(U['B' + k], B[k]); }
  gl.uniform3fv(U.asn, a3); gl.uniform1i(U.nc, nc); gl.uniform1i(U.bw, prof.bw ? 1 : 0); gl.uniform3fv(U.mixv, prof.mix || [.25, .65, .1]); gl.uniform1i(U.rot, rot % 360);
  gl.uniform2i(U.srcWH, L.w, L.h); gl.uniform2i(U.outWH, W, H); gl.uniform1f(U.gain, pf.gain);
  gl.uniformMatrix3fv(U.toSRGB, false, [0, 1, 2].flatMap(j => [0, 1, 2].map(i => K.PP_TO_SRGB_M[i][j])));
  if (sh) { const yd = new Float32Array(sh.n * 2); for (let i = 0; i < sh.n; i++) { yd[2 * i] = sh.y[i]; yd[2 * i + 1] = sh.d[i]; }
    table1(1, sh, yd, gl.RG32F, gl.RG); gl.uniform1f(U.shK, sh.k); gl.uniform1f(U.shS, sh.S); gl.uniform1i(U.shN, sh.n); }
  else table1(1, 'none', new Float32Array(2), gl.RG32F, gl.RG);
  gl.uniform1i(U.shT, 1); gl.uniform1i(U.useSh, sh ? 1 : 0);
  const T = (unit, H2, uD) => { if (H2) { table(unit, H2.t, H2.SD, H2.HD * H2.VD, H2.t); gl.uniform3i(uD, H2.HD, H2.SD, H2.VD); } else table(unit, 'none', 1, 1, dummy.subarray(0, 3)); };
  T(2, pf.hsm, U.hsmD); gl.uniform1i(U.hsmT, 2); gl.uniform1i(U.useHsm, pf.hsm ? 1 : 0);
  T(3, pf.lut, U.lutD); gl.uniform1i(U.lutT, 3); gl.uniform1i(U.useLut, pf.lut ? 1 : 0); gl.uniform1i(U.lutSrgb, pf.lut && pf.lut.srgb ? 1 : 0);
  table1(4, pf.curve || 'none', pf.curve || new Float32Array(2), gl.R32F, gl.RED); gl.uniform1i(U.curveT, 4); gl.uniform1i(U.useCurve, pf.curve ? 1 : 0);
  gl.drawArrays(gl.TRIANGLES, 0, 3);
  return {ev: plan.prof.ev || 0, w: W, h: H};
}
// RGBA bytes of what was drawn (for the histogram); rows bottom-up, which a histogram does not mind
export function pixels(w, h) { const b = new Uint8Array(w * h * 4); gl.readPixels(0, 0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, b); return b; }
