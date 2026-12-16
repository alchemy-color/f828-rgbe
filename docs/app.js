// F828 RGBE web app: Lightroom-style UI around srf.js (decode) and convert.js (colour + DNG). Runs fully in the page.
import {decode, readMeta, thumbBlob} from './srf.js?v=7';
import * as K from './convert.js?v=7';
import * as DN from './denoise.js?v=7';

const SAMPLE = ['../samples/DSC01867.SRF', 'https://raw.githubusercontent.com/alchemy-color/f828-rgbe/main/samples/DSC01867.SRF'];
const $ = s => document.querySelector(s);
const esc = s => String(s).replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
let C = null, photos = [], cur = -1, wbMode = 'asshot', mode = 'bayer', view = 'photo', infoMode = +(localStorage.getItem('f828info') ?? 1);
let L = null, Lkey = null, dec = null, Lfull = null;   // current photo's decoded raw, half image, full image (when zoomed)

// ---------- loading ----------
async function addFiles(list) {
  const start = photos.length;
  for (const f of list) {
    const buf = await f.arrayBuffer(); let meta;
    try { meta = readMeta(buf); } catch (e) { log(`${f.name}: ${e.message}`, 'bad'); continue; }
    const t = thumbBlob(buf, meta);
    photos.push({name: f.name, buf, meta, thumb: t ? URL.createObjectURL(t) : '', rot: 0, pick: null, sel: false, done: false});
  }
  renderStrip(); if (photos.length > start) show(start);
}
$('#files').addEventListener('change', e => { addFiles([...e.target.files]); e.target.value = ''; });
['#addbtn', '#openbtn'].forEach(s => $(s).addEventListener('click', e => { e.preventDefault(); e.stopPropagation(); $('#files').click(); }));
$('#samplebtn').addEventListener('click', async () => {
  busy('Downloading the sample raw (17 MB)…');
  for (const u of SAMPLE) {
    try { const r = await fetch(u); if (!r.ok) continue; const b = await r.blob(); busy(); await addFiles([new File([b], 'DSC01867.SRF')]); return; } catch (e) { /* next */ }
  }
  busy(); log('Could not download the sample.', 'bad');
});
document.addEventListener('dragover', e => { e.preventDefault(); $('#drop').classList.add('over'); });
document.addEventListener('dragleave', e => { if (!e.relatedTarget) $('#drop').classList.remove('over'); });
document.addEventListener('drop', e => { e.preventDefault(); $('#drop').classList.remove('over'); addFiles([...e.dataTransfer.files].filter(f => /\.srf$/i.test(f.name))); });

function busy(t) { $('#busy').textContent = t || ''; $('#busy').style.display = t ? 'block' : 'none'; }
const tick = () => new Promise(r => setTimeout(r, 0));

// ---------- filmstrip ----------
function renderStrip() {
  $('#count').textContent = photos.length; $('#nshown').textContent = photos.length + ' photo' + (photos.length === 1 ? '' : 's');
  $('#drop').style.display = photos.length ? 'none' : 'flex';
  $('#list').innerHTML = photos.map((p, i) => `<div class="item${i === cur ? ' cur' : ''}${p.sel ? ' sel' : ''}" data-i="${i}" title="${esc(p.name)} · ${esc(p.meta.date)}">
    <img src="${p.thumb}" style="${p.rot ? `transform:rotate(${p.rot}deg)${p.rot % 180 ? ' scale(.57)' : ''}` : ''}"><input type="checkbox" ${p.sel ? 'checked' : ''} title="Tick for Convert selected">
    <span class="badges">${p.rot ? '<span class="badge wb">↻</span>' : ''}${p.pick ? '<span class="badge wb">WB</span>' : ''}${p.done ? '<span class="badge">DNG</span>' : ''}</span>
    <span class="nm">${esc(p.name.replace(/\.srf$/i, ''))}</span></div>`).join('');
  const n = photos.filter(p => p.sel).length; $('#sel').textContent = `Convert selected (${n})`; $('#nsel').textContent = n ? n + ' ticked' : '';
}
$('#list').addEventListener('click', e => { const it = e.target.closest('.item'); if (!it) return; const i = +it.dataset.i;
  if (e.target.tagName === 'INPUT') { photos[i].sel = e.target.checked; renderStrip(); return; } show(i); });
$('#selall').addEventListener('click', () => { photos.forEach(p => p.sel = true); renderStrip(); });
$('#selnone').addEventListener('click', () => { photos.forEach(p => p.sel = false); renderStrip(); });

// ---------- loupe ----------
function proj() { const m = $('#method').value, l = $('#light').value; return m === 'rgb' ? 'rgb-' + l : m === 'adobe' ? 'adobe' : m === 'edn' ? 'edn-' + l : l; }
function wbOf(p) { return wbMode === 'pick' && p.pick ? p.pick : wbMode === 'asshot' || wbMode === 'pick' ? (p.meta.wb || 'daylight') : wbMode; }
async function show(i) {
  if (i < 0 || i >= photos.length) return; cur = i; const p = photos[i];
  if (p.pick && wbMode !== 'pick') { wbMode = 'pick'; setSeg('#wbseg', 'pick'); } else if (!p.pick && wbMode === 'pick') { wbMode = 'asshot'; setSeg('#wbseg', 'asshot'); }
  renderStrip(); document.querySelector(`.item[data-i="${i}"]`)?.scrollIntoView({block: 'nearest', inline: 'center', behavior: 'smooth'});
  $('#capt').textContent = p.name; showInfo(); if (view !== 'photo') setView('photo'); zoom(true); await refresh();
}
async function refresh() {
  if (cur < 0) return; const p = photos[cur];
  $('#spin').textContent = 'rendering…'; await tick();
  try {
    if (Lkey !== p) { dec = decode(p.buf); dec.focal = p.meta.focal; L = K.load4(dec, true); Lfull = null; Lkey = p; }
    if (wantFull() && !Lfull) { $('#spin').textContent = 'full resolution…'; await tick(); Lfull = K.load4(dec, false); }
  } catch (e) { $('#spin').textContent = ''; log(`${p.name}: ${e.message}`, 'bad'); return; }
  const full = wantFull(), Lb = full ? Lfull : L;
  const n = K.neutral(C, wbOf(p)), pr = proj(), ev = $('#auto').checked ? null : (+$('#ev').value);
  let cam = null; const Lr = ednL(p, n, pr, Lb, full);
  if (dnAmt() > 0) { try { cam = await previewDN(p, n, pr, Lr, full); } catch (e) { log('Denoise: ' + e.message, 'bad'); } if (cur < 0 || photos[cur] !== p) return; }
  const {image, ev: e2} = K.render(C, Lr, pr, n, full && $('#auto').checked ? lastEV : ev, p.rot, cam);
  if (!full) lastEV = e2;
  const cv = document.createElement('canvas'); cv.width = image.width; cv.height = image.height; cv.getContext('2d').putImageData(image, 0, 0);
  const blob = await new Promise(r => cv.toBlob(r, 'image/jpeg', 0.92));
  const img = $('#prev'), old = img.src; img.onload = () => { histogram(image); applyZ(); if (old.startsWith('blob:')) URL.revokeObjectURL(old); };
  img.src = URL.createObjectURL(blob); img.style.display = 'block'; shownFull = full;
  if ($('#auto').checked) $('#ev').value = e2.toFixed(1);
  $('#evout').textContent = ($('#auto').checked ? 'auto ' : '') + (e2 > 0 ? '+' : '') + e2.toFixed(1);
  stats(p, n, pr); namePreview(); $('#spin').textContent = '';
}
// ---------- neural denoise ----------
const dnAmt = () => $('#dn').checked ? +$('#dnamt').value / 100 : 0;
let dnCache = {key: null, cam: null, full: null};
function camOf(L, pr, n) {      // white-balanced 3ch image + its ForwardMatrix
  const P = C.projections[pr], out = K.project3(C, L, pr), a = K.asShot(P, n), {FM} = K.sceneFM(C, P, n);
  for (let i = 0; i < out.length; i++) out[i] /= a[i % 3]; return {cam: out, M: FM, a};
}
const blend = (o, d, t) => { if (t >= 1) return d; const r = new Float32Array(o.length); for (let i = 0; i < o.length; i++) r[i] = o[i] + t * (d[i] - o[i]); return r; };
let ednCache = {key: null, L: null};
function ednL(p, n, pr, Lb, full) {   // preview image with the emerald direction smoothed (edn- projections only)
  if (!pr.startsWith('edn-')) return Lb;
  const key = [p.name, cur, pr, n.join(), full].join('|');
  if (ednCache.key !== key) ednCache = {key, L: K.emeraldDN(C, Lb, pr, n, !full)};
  return ednCache.L;
}
async function previewDN(p, n, pr, Lr, full) {
  const key = [p.name, cur, pr, n.join(), full].join('|');
  if (dnCache.key !== key) {
    const {cam, M} = camOf(Lr, pr, n);
    $('#spin').textContent = 'denoising…';
    const d = await DN.denoise(cam, Lr.w, Lr.h, M, 1, (k, m) => { $('#spin').textContent = `denoising ${k}/${m}`; });
    dnCache = {key, cam, full: d}; $('#dnnote').textContent = `Denoised pixels go into the DNG · ${DN.backendName() === 'webgpu' ? 'graphics card (WebGPU)' : 'processor (no WebGPU: slow)'}`;
  }
  return blend(dnCache.cam, dnCache.full, dnAmt());
}
$('#dn').addEventListener('change', () => { namePreview(); refresh(); });
let dnT; $('#dnamt').addEventListener('input', () => { $('#dnout').textContent = $('#dnamt').value; namePreview(); if ($('#dn').checked) { clearTimeout(dnT); dnT = setTimeout(refresh, 150); } });

function stats(p, n, pr) {
  const P = C.projections[pr], {T} = K.sceneFM(C, P, n), chips = (a, d) => '<span class="chips">' + a.map((v, i) => `<span style="color:var(--c${'RGBE'[i]})">${(+v).toFixed(d)}</span>`).join('') + '</span>';
  $('#wbnote').textContent = T + ' K';
  $('#stats').innerHTML = `<div>White balance</div><div>${esc(Array.isArray(wbOf(p)) ? 'picked' : wbOf(p))} ≈ ${T} K <span class="dim">(camera: ${esc(p.meta.wb || 'auto')})</span></div>
    <div>Neutral R G B E</div><div>${chips(n, 3)}</div><div>Black level</div><div>${chips(dec.black, 0)}</div>
    <div>Lens</div><div>${p.meta.focal} mm</div><div>DNG camera</div><div class="mono">${esc('Sony ' + P.model)}</div>`;
}
function histogram(im) {
  const c = $('#histo'), dpr = devicePixelRatio || 1, W = c.clientWidth, H = c.clientHeight, d = im.data, N = 128, hs = [new Float32Array(N), new Float32Array(N), new Float32Array(N)];
  let lo = 0, hi = 0, n = 0;
  for (let k = 0; k < d.length; k += 16) { n++; for (let ch = 0; ch < 3; ch++) hs[ch][d[k + ch] >> 1]++; if (d[k] < 2 && d[k + 1] < 2 && d[k + 2] < 2) lo++; if (d[k] > 253 || d[k + 1] > 253 || d[k + 2] > 253) hi++; }
  const mx = Math.max(...hs.flatMap(a => [...a].slice(2, N - 2))) || 1;
  c.width = W * dpr; c.height = H * dpr; const g = c.getContext('2d'); g.scale(dpr, dpr); g.clearRect(0, 0, W, H);
  g.strokeStyle = '#2a2a2a'; for (let q = 1; q < 4; q++) { g.beginPath(); g.moveTo(W * q / 4, 0); g.lineTo(W * q / 4, H); g.stroke(); }
  g.globalCompositeOperation = 'lighter';
  ['rgba(200,60,60,.75)', 'rgba(60,180,60,.75)', 'rgba(70,110,220,.8)'].forEach((col, ch) => { g.fillStyle = col; g.beginPath(); g.moveTo(0, H);
    for (let b = 0; b < N; b++) g.lineTo(b / (N - 1) * W, H - Math.min(1, Math.sqrt(hs[ch][b] / mx)) * (H - 4)); g.lineTo(W, H); g.fill(); });
  g.globalCompositeOperation = 'source-over';
  $('#hl').textContent = `shadows clipped ${(100 * lo / n).toFixed(1)} %`; $('#hr').textContent = `highlights ${(100 * hi / n).toFixed(1)} %`;
}
// info overlay, like Lightroom's loupe info: I or the Info button cycles off / basic / full
function showInfo() {
  const el = $('#info'), p = photos[cur], ib = $('#infobtn');
  if (ib) { ib.classList.toggle('on', !!infoMode); ib.textContent = ['Info', 'Info 1', 'Info 2'][infoMode]; }
  if (!p || !infoMode || view !== 'photo') { el.style.display = 'none'; return; }
  const m = p.meta, exp = [m.shutter && m.shutter + ' s', m.f && 'ƒ/' + m.f, m.iso && 'ISO ' + m.iso,
    m.focal && m.focal + ' mm' + (m.focal35 ? ` (${m.focal35} mm eq.)` : ''), m.ec && m.ec !== '0' ? m.ec + ' EV' : ''].filter(Boolean).join('   ');
  el.innerHTML = infoMode === 1
    ? `<div class="t">${esc(p.name)}</div><div class="s">${esc(m.date)}</div><div class="s">${esc(exp)}</div>`
    : `<div class="t">${esc(p.name)}</div><div class="s">${esc(m.make)} ${esc(m.model)} · ${esc(m.size)} · ${(p.buf.byteLength / 1e6).toFixed(1)} MB</div><div class="s">${esc(exp)}</div>
       <div class="s">${esc([m.program, m.metering, 'WB ' + (m.wb || 'auto'), m.flash].filter(Boolean).join(' · '))}</div><div class="s">${esc(m.date)}</div>`;
  el.style.display = 'block';
}
$('#infobtn').addEventListener('click', () => { infoMode = (infoMode + 1) % 3; localStorage.setItem('f828info', infoMode); showInfo(); });

// ---------- zoom + move ----------
// Z.r = screen (device) pixels per sensor pixel; Fit computes it. Past 55 % the loupe re-renders at full resolution.
let Z = {fit: true, r: 0, tx: 0, ty: 0}, lastZ = '', drag = null, moved = false, lastEV = 0, shownFull = false, zT;
const LEVELS = [0.125, 0.25, 0.5, 1, 2, 4];
function sensorWH() { if (!L) return [1, 1]; const w = L.w * 2, h = L.h * 2; return photos[cur] && photos[cur].rot % 180 ? [h, w] : [w, h]; }
function vbox() { return $('#view').getBoundingClientRect(); }
function fitR() { const v = vbox(), [w, h] = sensorWH(); return Math.min(v.width / w, v.height / h) * devicePixelRatio; }
const curR = () => (Z.fit ? fitR() : Z.r);
function wantFull() { return !Z.fit && Z.r > 0.55; }
function applyZ() {
  const img = $('#prev'), v = vbox(), [sw, sh] = sensorWH(), r = curR(), w = sw * r / devicePixelRatio, h = sh * r / devicePixelRatio;
  Z.tx = w <= v.width ? (v.width - w) / 2 : Math.min(0, Math.max(v.width - w, Z.tx));
  Z.ty = h <= v.height ? (v.height - h) / 2 : Math.min(0, Math.max(v.height - h, Z.ty));
  img.style.width = w + 'px'; img.style.height = h + 'px'; img.style.transform = `translate(${Z.tx}px,${Z.ty}px)`;
  $('#view').classList.toggle('zoomed', !Z.fit && (w > v.width || h > v.height));
  $('#zpct').textContent = L ? Math.round(r * 100) + ' %' : '';
  document.querySelectorAll('#zoomctl button').forEach(b => b.classList.toggle('on', b.dataset.z === 'fit' ? Z.fit : !Z.fit && Math.abs(+b.dataset.z - Z.r) < 1e-6));
  const zk = [Z.fit, Z.r, Z.tx, Z.ty].join(); if (zk !== lastZ) { lastZ = zk; $('#mark').style.display = 'none'; }   // the pick mark stays only while the view does
  if (L && wantFull() !== shownFull) { clearTimeout(zT); zT = setTimeout(refresh, 200); }   // switch preview resolution
}
function zoom(fit) { if (fit === true) Z = {fit: true, r: 0, tx: 0, ty: 0}; applyZ(); }
function zoomTo(r, cx, cy) {     // keep the point under (cx, cy) (default: view centre) where it is
  if (!L) return;
  const v = vbox(), r0 = curR(); r = Math.min(8, Math.max(fitR(), r));
  if (cx === undefined) { cx = v.left + v.width / 2; cy = v.top + v.height / 2; }
  const px = cx - v.left, py = cy - v.top;
  if (Z.fit) { const [sw, sh] = sensorWH(), w = sw * r0 / devicePixelRatio, h = sh * r0 / devicePixelRatio; Z.tx = (v.width - w) / 2; Z.ty = (v.height - h) / 2; }
  Z.tx = px - (px - Z.tx) * r / r0; Z.ty = py - (py - Z.ty) * r / r0;
  Z.fit = r <= fitR() * 1.001; Z.r = r; applyZ();
}
const step = d => { const r = curR(); return d > 0 ? LEVELS.find(l => l > r * 1.01) || 8 : [...LEVELS].reverse().find(l => l < r * 0.99) || fitR(); };
$('#zoomctl').addEventListener('click', e => { const b = e.target.closest('button'); if (!b || !L) return; const z = b.dataset.z;
  if (z === 'fit') zoom(true); else if (z === '+' || z === '-') zoomTo(step(z === '+' ? 1 : -1)); else zoomTo(+z); });
$('#view').addEventListener('wheel', e => {
  if (!L || view !== 'photo') return; e.preventDefault();
  if (e.ctrlKey || e.metaKey || Z.fit) zoomTo(curR() * Math.exp(-e.deltaY * (e.ctrlKey ? 0.01 : 0.002)), e.clientX, e.clientY);   // pinch / ctrl+scroll, or scroll from Fit
  else { Z.tx -= e.deltaX; Z.ty -= e.deltaY; applyZ(); }
}, {passive: false});
$('#prev').addEventListener('dblclick', e => { if (Z.fit) zoomTo(1, e.clientX, e.clientY); else zoom(true); });
$('#prev').addEventListener('mousedown', e => { if (Z.fit) return; e.preventDefault(); drag = {x: e.clientX, y: e.clientY, tx: Z.tx, ty: Z.ty}; moved = false; $('#view').classList.add('drag'); });
window.addEventListener('mousemove', e => { if (!drag) return; if (Math.abs(e.clientX - drag.x) + Math.abs(e.clientY - drag.y) > 3) moved = true; Z.tx = drag.tx + e.clientX - drag.x; Z.ty = drag.ty + e.clientY - drag.y; applyZ(); });
window.addEventListener('mouseup', () => { drag = null; $('#view').classList.remove('drag'); });
window.addEventListener('resize', () => applyZ());
$('#prev').addEventListener('click', e => {
  if (moved) { moved = false; return; }
  const p = photos[cur], rc = e.target.getBoundingClientRect(), xd = (e.clientX - rc.left) / rc.width, yd = (e.clientY - rc.top) / rc.height;
  const [x, y] = p.rot === 90 ? [yd, 1 - xd] : p.rot === 180 ? [1 - xd, 1 - yd] : p.rot === 270 ? [1 - yd, xd] : [xd, yd];
  const r = K.pick(L, x, y); if (r.error) { log(`${p.name}: ${r.error}`, 'bad'); return; }
  p.pick = r.n; wbMode = 'pick'; setSeg('#wbseg', 'pick');
  const vr = $('#view').getBoundingClientRect(), m = $('#mark'); m.style.left = (e.clientX - vr.left) + 'px'; m.style.top = (e.clientY - vr.top) + 'px'; m.style.display = 'block';
  renderStrip(); refresh();
});
function rotate(d) { if (cur < 0) return; const p = photos[cur]; p.rot = (p.rot + d + 360) % 360; renderStrip(); zoom(true); refresh(); }
$('#rotl').addEventListener('click', () => rotate(-90)); $('#rotr').addEventListener('click', () => rotate(90));

// ---------- controls ----------
function seg(id, cb) { $(id).addEventListener('click', e => { const b = e.target.closest('button'); if (!b) return; setSeg(id, b.dataset.v); cb(b.dataset.v); }); }
function setSeg(id, v) { $(id).querySelectorAll('button').forEach(x => x.classList.toggle('on', x.dataset.v === v)); }
seg('#wbseg', v => { if (v === 'pick' && !(photos[cur] && photos[cur].pick)) log('No grey picked for this photo yet: click a neutral area.', 'bad'); wbMode = v; $('#mark').style.display = 'none'; refresh(); });
seg('#modeseg', v => { mode = v; comboNote(); namePreview(); });
seg('#viewseg', v => setView(v));
function setView(v) { view = v; setSeg('#viewseg', v); $('#help').style.display = v === 'help' ? 'block' : 'none'; $('#view').style.visibility = v === 'photo' ? 'visible' : 'hidden'; showInfo(); }
$('#auto').addEventListener('change', refresh);
let evT; $('#ev').addEventListener('input', () => { $('#auto').checked = false; clearTimeout(evT); evT = setTimeout(refresh, 120); });
$('#ev').addEventListener('dblclick', () => { $('#auto').checked = true; refresh(); });
['#method', '#light'].forEach(s => $(s).addEventListener('change', () => {
  const m = $('#method').value; $('#lightrow').style.display = m === 'adobe' ? 'none' : '';
  $('#projnote').textContent = m === 'rgb' ? '' : m === 'adobe' ? 'Camera Raw\'s own 4-colour space; about 10 % noisier than R,G,B only.' : m === 'edn' ? 'Experimental: full 4-colour accuracy, its noisy direction smoothed; slight fringes at colour edges.' : 'Noise-limited 4-colour mix for this light.';
  namePreview(); refresh(); }));
['#half', '#xev', '#lens'].forEach(s => $(s).addEventListener('input', () => { comboNote(); namePreview(); }));
function comboNote() { $('#combonote').textContent = $('#half').checked && mode === 'bayer' ? 'Half size + Bayer keeps 1 of 3 exact values per pixel: use Linear 3ch with Half size.' : ''; }
function opts(p) {
  const ev = +$('#xev').value || 0, wb = wbOf(p);
  return {mode, proj: proj(), wb, half: $('#half').checked, ev, lens: $('#lens').checked, rotate: p.rot, name: p.name,
    tokens: [mode, proj(), Array.isArray(wb) ? 'grey' : wb, 'matrix', $('#half').checked ? 'half' : 'full', $('#lens').checked ? 'lens' : '', dnAmt() ? 'nr' + Math.round(dnAmt() * 100) : '', ev ? (ev > 0 ? '+' : '') + ev.toFixed(1) + 'EV' : ''].filter(Boolean)};
}
const fileName = p => p.name.replace(/\.srf$/i, '') + '_' + opts(p).tokens.join('_') + '.dng';
function namePreview() { $('#namePreview').textContent = cur >= 0 ? '→ ' + fileName(photos[cur]) : ''; }
document.addEventListener('keydown', e => {
  if (['INPUT', 'SELECT'].includes(e.target.tagName) && e.target.type !== 'checkbox' && e.target.type !== 'range') return;
  if (e.key === 'ArrowRight' || e.key === 'ArrowDown') { e.preventDefault(); show(Math.min(photos.length - 1, cur + 1)); }
  if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') { e.preventDefault(); show(Math.max(0, cur - 1)); }
  if (e.key === ' ' && cur >= 0) { e.preventDefault(); photos[cur].sel = !photos[cur].sel; renderStrip(); }
  if (e.key === 'z' || e.key === 'Z') { if (Z.fit) zoomTo(1); else zoom(true); }
  if (e.key === '+' || e.key === '=') zoomTo(step(1)); if (e.key === '-' || e.key === '_') zoomTo(step(-1));
  if (e.key === 'i' || e.key === 'I') { infoMode = (infoMode + 1) % 3; localStorage.setItem('f828info', infoMode); showInfo(); }
  if (e.key === '[') rotate(-90); if (e.key === ']') rotate(90);
});

// ---------- convert + save ----------
async function convertOne(p, dir) {
  busy(`Converting ${p.name}…`); await tick();
  const d = p === Lkey ? dec : Object.assign(decode(p.buf), {focal: p.meta.focal});
  const t = performance.now(), o = opts(p), name = fileName(p);
  if (dnAmt() > 0) {
    const n = K.neutral(C, o.wb); o.denoise = dnAmt();
    o.L = K.emeraldDN(C, K.load4(d, o.half), o.proj, n, o.half);
    const {cam, M, a} = camOf(o.L, o.proj, n);
    const dd = await DN.denoise(cam, o.L.w, o.L.h, M, o.denoise, (k, m) => busy(`Denoising ${p.name}: tile ${k} of ${m}…`));
    for (let i = 0; i < dd.length; i++) dd[i] *= a[i % 3]; o.out3 = dd; busy(`Writing ${name}…`); await tick();
  }
  const r = K.convert(C, d, o);
  if (dir) { const fh = await dir.getFileHandle(name, {create: true}), w = await fh.createWritable(); await w.write(r.blob); await w.close(); }
  else { const a = document.createElement('a'); a.href = URL.createObjectURL(r.blob); a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 60000); }
  p.done = true; log(`${p.name} → ${name}  ${r.wb_K} K  ${r.w}×${r.h}  ${((performance.now() - t) / 1000).toFixed(1)}s`, 'ok');
}
$('#one').addEventListener('click', async () => { if (cur < 0) return; try { await convertOne(photos[cur]); } catch (e) { log(e.message, 'bad'); } busy(); renderStrip(); });
$('#sel').addEventListener('click', async () => {
  const list = photos.filter(p => p.sel); if (!list.length) return;
  let dir = null;
  if (window.showDirectoryPicker && list.length > 1) { try { dir = await window.showDirectoryPicker({mode: 'readwrite'}); } catch (e) { return; } }
  for (const p of list) { try { await convertOne(p, dir); } catch (e) { log(`${p.name}: ${e.message}`, 'bad'); } }
  busy(); renderStrip();
});
function log(s, cls) { const ph = $('#log .dim'); if (ph) ph.remove(); const d = document.createElement('div'); if (cls) d.className = cls; d.textContent = s; $('#log').prepend(d); }

// ---------- start ----------
(async () => {
  C = await (await fetch('calib.json?v=7')).json();
  for (const [k, v] of Object.entries(C.lights)) $('#light').add(new Option(v, k));
  $('#light').value = Object.keys(C.lights)[0]; renderStrip();
})();
