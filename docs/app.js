// F828 RGBE web app: Lightroom-style UI around srf.js (decode) and convert.js (colour + DNG). Runs fully in the page.
import {decode, readMeta, thumbBlob} from './srf.js?v=43';
import * as K from './convert.js?v=43';
import * as G from './gpu.js?v=43';
import * as DN from './denoise.js?v=43';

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
    photos.push({name: f.name, buf, meta, thumb: t ? URL.createObjectURL(t) : '', rot: 0, pick: null, tt: null, sel: false, done: false});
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
window.projKey = () => proj();
function proj() { return 'adobe'; }   // one colour method: Camera Raw's own 4-colour space, so the DNG renders like the SRF
function wbOf(p) { return wbMode === 'pick' && p.pick ? p.pick : wbMode === 'asshot' || wbMode === 'pick' ? (p.meta.wb || 'daylight') : wbMode; }
async function show(i) {
  if (i < 0 || i >= photos.length) return; cur = i; const p = photos[i];
  if (p.pick && wbMode !== 'pick') { wbMode = 'pick'; setSeg('#wbseg', 'pick'); } else if (!p.pick && wbMode === 'pick') { wbMode = 'asshot'; setSeg('#wbseg', 'asshot'); }
  renderStrip(); document.querySelector(`.item[data-i="${i}"]`)?.scrollIntoView({block: 'nearest', inline: 'center', behavior: 'smooth'});
  setPicking(false); $('#capt').textContent = p.name; showInfo(); if (view !== 'photo') setView('photo'); zoom(true); await refresh();
}
// live slider updates on the graphics card: one render per frame, the latest value wins
let liveBusy = false, livePending = false;
function live(ms) { if (!gpuOn) return setTimeout(refresh, ms); livePending = true; if (!liveBusy) liveRun(); }
async function liveRun() { liveBusy = true; while (livePending) { livePending = false; await new Promise(r => requestAnimationFrame(r)); await refresh(); } liveBusy = false; }
async function refresh() {
  if (cur < 0) return; const p = photos[cur];
  if (!gpuOn || Lkey !== p) { $('#spin').textContent = 'rendering…'; await tick(); }
  try {
    if (Lkey !== p) { dec = decode(p.buf); dec.focal = p.meta.focal; L = K.load4(dec, true); Lfull = null; Lkey = p; }
    if (wantFull() && !Lfull) { $('#spin').textContent = 'full resolution…'; await tick(); Lfull = K.load4(dec, false); }
  } catch (e) { $('#spin').textContent = ''; log(`${p.name}: ${e.message}`, 'bad'); return; }
  const full = wantFull(), Lb = full ? Lfull : L;
  const n = K.neutral(C, wbOf(p)), pr = proj(), ev = $('#auto').checked ? null : (+$('#ev').value);
  let cam = null; const Lr = ednL(p, n, pr, Lb, full);
  if (dnAmt() > 0) { try { cam = await previewDN(p, n, pr, Lr, full); } catch (e) { log('Denoise: ' + e.message, 'bad'); } if (cur < 0 || photos[cur] !== p) return; }
  const aev = $('#autoev').checked, prof = {look: $('#look').value, ev: (+$('#xev').value || 0) + ($('#auto').checked || aev ? 0 : +$('#ev').value), auto: aev};   // as Camera Raw opens the DNG
  const cvs = $('#prev'); let e2;
  if (gpuOn) {                                          // graphics card: straight into the preview canvas
    const r = G.render(cvs, C, Lr, pr, n, p.rot, cam, prof); e2 = r.ev; histogram({data: G.pixels(r.w, r.h)});
  } else {                                              // processor fallback
    const {image, ev: ee} = K.render(C, Lr, pr, n, full && $('#auto').checked ? lastEV : ev, p.rot, cam, prof); e2 = ee;
    if (cvs.width !== image.width || cvs.height !== image.height) { cvs.width = image.width; cvs.height = image.height; }
    cvs.getContext('2d').putImageData(image, 0, 0); histogram(image);
  }
  if (!full) lastEV = e2;
  cvs.style.display = 'block'; shownFull = full; applyZ();
  const pe = $('#auto').checked ? 0 : aev ? Math.round((e2 - (+$('#xev').value || 0)) * 10) / 10 : +$('#ev').value; $('#ev').value = pe;
  if (document.activeElement !== $('#evout')) $('#evout').value = pe.toFixed(1);
  stats(p, n, pr); namePreview(); $('#spin').textContent = '';
}
// GPU preview (WebGL2) when the browser has it; ?cpu in the address forces the processor path
const gpuOn = !/[?&]cpu\b/.test(location.search) && G.init($('#prev'));
// ---------- neural denoise ----------
const dnAmt = () => $('#dn').checked ? +$('#dnamt').value / 100 : 0;
let dnCache = {key: null, cam: null, job: null};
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
  if (dnCache.key !== key) {     // one run per image: refreshes during a run wait for it instead of starting another
    const {cam, M} = camOf(Lr, pr, n);
    $('#spin').textContent = 'denoising…';
    const job = DN.denoise(cam, Lr.w, Lr.h, M, 1, (k, m) => { $('#spin').textContent = `denoising ${k}/${m}`; });
    dnCache = {key, cam, job};
    job.then(() => { $('#dnnote').textContent = `Denoised pixels go into the DNG · ${DN.backendName() === 'webgpu' ? 'graphics card (WebGPU)' : 'processor (no WebGPU: slow)'}`; },
             () => { if (dnCache.job === job) dnCache = {key: null}; });
  }
  const c = dnCache; return blend(c.cam, await c.job, dnAmt());
}
$('#dn').addEventListener('change', () => { namePreview(); refresh(); });
let dnT; $('#dnamt').addEventListener('input', () => { $('#dnout').value = $('#dnamt').value; namePreview(); if ($('#dn').checked) { clearTimeout(dnT); dnT = setTimeout(refresh, 150); } });

function stats(p, n, pr) {
  const P = C.projections[pr], {T} = K.sceneFM(C, P, n), chips = (a, d) => '<span class="chips">' + a.map((v, i) => `<span style="color:var(--c${'RGBE'[i]})">${(+v).toFixed(d)}</span>`).join('') + '</span>';
  syncTT(p, n);
  $('#stats').innerHTML = `<div>White balance</div><div>${esc(Array.isArray(wbOf(p)) ? 'custom' : wbOf(p))} ≈ ${T} K <span class="dim">(camera: ${esc(p.meta.wb || 'auto')})</span></div>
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
// white-balance picker: an explicit tool (button / W); clicks on the photo pick only while it is on
let picking = false;
function setPicking(on) { picking = !!on && cur >= 0; $('#pickbtn').classList.toggle('on', picking); $('#view').classList.toggle('picking', picking);
  $('#capt').textContent = picking ? 'Click a grey or white area · Esc cancels' : (photos[cur] ? photos[cur].name : ''); }
$('#pickbtn').addEventListener('click', () => setPicking(!picking));
$('#prev').addEventListener('click', e => {
  if (moved) { moved = false; return; }
  if (!picking) return;
  const p = photos[cur], rc = e.target.getBoundingClientRect(), xd = (e.clientX - rc.left) / rc.width, yd = (e.clientY - rc.top) / rc.height;
  const [x, y] = p.rot === 90 ? [yd, 1 - xd] : p.rot === 180 ? [1 - xd, 1 - yd] : p.rot === 270 ? [1 - yd, xd] : [xd, yd];
  const r = K.pick(L, x, y); if (r.error) { log(`${p.name}: ${r.error}`, 'bad'); return; }
  p.pick = r.n; p.tt = null; wbMode = 'pick'; setSeg('#wbseg', 'pick'); setPicking(false);
  log(`${p.name}: white balance picked ≈ ${K.sceneFM(C, C.projections[proj()], K.neutral(C, r.n)).T} K`, 'ok');
  const vr = $('#view').getBoundingClientRect(), m = $('#mark'); m.style.left = (e.clientX - vr.left) + 'px'; m.style.top = (e.clientY - vr.top) + 'px'; m.style.display = 'block';
  renderStrip(); refresh();
});
function rotate(d) { if (cur < 0) return; const p = photos[cur]; p.rot = (p.rot + d + 360) % 360; renderStrip(); zoom(true); refresh(); }
$('#rotl').addEventListener('click', () => rotate(-90)); $('#rotr').addEventListener('click', () => rotate(90));

// ---------- controls ----------
function seg(id, cb) { $(id).addEventListener('click', e => { const b = e.target.closest('button'); if (!b) return; setSeg(id, b.dataset.v); cb(b.dataset.v); }); }
function setSeg(id, v) { $(id).querySelectorAll('button').forEach(x => x.classList.toggle('on', x.dataset.v === v)); }
seg('#wbseg', v => { if (v === 'pick' && !(photos[cur] && photos[cur].pick)) { setSeg('#wbseg', wbMode); setPicking(true); return; } setPicking(false); wbMode = v; $('#mark').style.display = 'none'; refresh(); });
seg('#modeseg', v => { mode = v; comboNote(); namePreview(); });
seg('#viewseg', v => setView(v));
function setView(v) { view = v; setSeg('#viewseg', v); $('#help').style.display = v === 'help' ? 'block' : 'none'; $('#tech').style.display = v === 'tech' ? 'block' : 'none'; if (v === 'tech') drawTech(); $('#view').style.visibility = v === 'photo' ? 'visible' : 'hidden'; showInfo(); }
$('#auto').addEventListener('change', () => { if ($('#auto').checked) $('#autoev').checked = false; refresh(); });
$('#autoev').addEventListener('change', () => { if ($('#autoev').checked) $('#auto').checked = false; refresh(); });
let evT; $('#ev').addEventListener('input', () => { $('#auto').checked = false; $('#autoev').checked = false; clearTimeout(evT); evT = live(120); });
$('#ev').addEventListener('dblclick', () => $('#evreset').click());
['#half', '#xev', '#lens'].forEach(s => $(s).addEventListener('input', () => { comboNote(); namePreview(); }));
let xevT; $('#xev').addEventListener('input', () => { clearTimeout(xevT); xevT = live(200); });
function comboNote() { $('#combonote').textContent = $('#half').checked && mode === 'bayer' ? 'Half size + Bayer keeps 1 of 3 exact values per pixel: use Linear 3ch with Half size.' : ''; }
function opts(p) {
  const ev = +$('#xev').value || 0, wb = wbOf(p);
  const lk = $('#look').value, lkName = lk === '' ? 'calibrated' : lk === 'lin' ? 'calibrated-linear' : C.looks[+lk].label.toLowerCase().replace(/ /g, '-');
  return {mode, proj: proj(), wb, half: $('#half').checked, ev, lens: $('#lens').checked, rotate: p.rot, name: p.name, look: lk,
    tokens: [mode, Array.isArray(wb) ? (p.tt ? p.tt.T + 'K' + (p.tt.tint ? (p.tt.tint > 0 ? '+' : '') + p.tt.tint : '') : 'grey') : wb, lkName, $('#lens').checked ? 'lens' : '', dnAmt() ? 'nr' + Math.round(dnAmt() * 100) : '', ev ? (ev > 0 ? '+' : '') + ev.toFixed(1) + 'EV' : ''].filter(Boolean)};
}
const fileName = p => p.name.replace(/\.srf$/i, '') + '_' + opts(p).tokens.join('_') + '.dng';
function namePreview() { $('#namePreview').textContent = cur >= 0 ? '→ ' + fileName(photos[cur]) : ''; }
document.addEventListener('keydown', e => {
  if (['INPUT', 'SELECT'].includes(e.target.tagName) && e.target.type !== 'checkbox' && e.target.type !== 'range') return;
  if (e.key === 'ArrowRight' || e.key === 'ArrowDown') { e.preventDefault(); show(Math.min(photos.length - 1, cur + 1)); }
  if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') { e.preventDefault(); show(Math.max(0, cur - 1)); }
  if (e.key === ' ' && cur >= 0) { e.preventDefault(); photos[cur].sel = !photos[cur].sel; renderStrip(); }
  if ((e.metaKey || e.ctrlKey) && e.shiftKey && (e.key === 'c' || e.key === 'C')) { e.preventDefault(); wbCopy(); return; }
  if ((e.metaKey || e.ctrlKey) && e.shiftKey && (e.key === 'v' || e.key === 'V')) { e.preventDefault(); wbPaste(); return; }
  if (e.key === 'w' || e.key === 'W') setPicking(!picking);
  if (e.key === 'Escape' && picking) setPicking(false);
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
  // a folder for the batch; Chrome refuses some (Downloads and the home folder themselves, anything in ~/Library such as
  // iCloud Drive), and its refusal looks like a cancel: then save as ordinary downloads instead of nothing
  if (window.showDirectoryPicker && list.length > 1) {
    try { dir = await window.showDirectoryPicker({mode: 'readwrite', startIn: 'downloads', id: 'f828-out'}); }
    catch (e) { log('No folder chosen, so the DNGs are saved as downloads. To save into a folder, pick a subfolder (e.g. one inside Downloads): the browser does not allow Downloads itself, your home folder or iCloud Drive.'); }
  }
  for (const p of list) { try { await convertOne(p, dir); } catch (e) { log(`${p.name}: ${e.message}`, 'bad'); } }
  busy(); renderStrip();
});
function log(s, cls) { const ph = $('#log .dim'); if (ph) ph.remove(); const d = document.createElement('div'); if (cls) d.className = cls; d.textContent = s; $('#log').prepend(d); }


// ---------- Tech view (ported from gui/index.html; data: tech.json from scripts/export_web.py) ----------
let tech = null;
const COLS = {R: '#e0564a', G: '#5cc45c', B: '#4f86e8', E: '#2fc6b0'};
function plot(canvas, series, opt = {}) {
  const dpr = devicePixelRatio || 1, W = canvas.clientWidth, H = opt.h || 240;
  canvas.width = W * dpr; canvas.height = H * dpr; canvas.style.height = H + 'px';
  const g = canvas.getContext('2d'); g.scale(dpr, dpr);
  const pad = {l: 34, r: 10, t: 8, b: 22}, x0 = opt.x0 || 380, x1 = opt.x1 || 730;
  let y0 = opt.y0 ?? Math.min(0, ...series.flatMap(s => s.y)), y1 = opt.y1 ?? Math.max(...series.flatMap(s => s.y)) * 1.05;
  const X = x => pad.l + (x - x0) / (x1 - x0) * (W - pad.l - pad.r), Y = y => H - pad.b - (y - y0) / (y1 - y0) * (H - pad.t - pad.b);
  g.strokeStyle = '#2a2a2a'; g.fillStyle = '#777'; g.font = '10px -apple-system, sans-serif'; g.lineWidth = 1;
  for (let x = Math.ceil(x0 / 50) * 50; x <= x1; x += 50) { g.beginPath(); g.moveTo(X(x), pad.t); g.lineTo(X(x), H - pad.b); g.stroke(); g.fillText(x, X(x) - 9, H - 7); }
  const step = (y1 - y0) > 1.5 ? 0.5 : 0.2;
  for (let y = Math.ceil(y0 / step) * step; y <= y1; y += step) { g.beginPath(); g.moveTo(pad.l, Y(y)); g.lineTo(W - pad.r, Y(y)); g.stroke(); g.fillText(y.toFixed(1), 4, Y(y) + 3); }
  if (y0 < 0) { g.strokeStyle = '#555'; g.beginPath(); g.moveTo(pad.l, Y(0)); g.lineTo(W - pad.r, Y(0)); g.stroke(); }
  if (opt.band) { g.fillStyle = 'rgba(47,198,176,.08)'; g.fillRect(X(opt.band[0]), pad.t, X(opt.band[1]) - X(opt.band[0]), H - pad.t - pad.b); }
  for (const s of series) {
    g.strokeStyle = s.c; g.lineWidth = s.w || 2; g.setLineDash(s.dash || []); g.beginPath();
    s.y.forEach((v, i) => { const xx = X(s.x[i]), yy = Y(v); i ? g.lineTo(xx, yy) : g.moveTo(xx, yy); }); g.stroke();
  }
  g.setLineDash([]);
}
function legend(items) { return '<div class="legend">' + items.map(([c, t, dash]) => `<span><i style="background:${dash ? 'repeating-linear-gradient(90deg,' + c + ' 0 4px,transparent 4px 7px)' : c}"></i>${t}</span>`).join('') + '</div>'; }
function mtable(m, rows, cols, hl) {
  const mx = Math.max(...m.flat().map(Math.abs));
  return `<table class="t"><tr><th></th>${cols.map(c => `<th>${c}</th>`).join('')}</tr>` + m.map((r, i) => `<tr><td>${rows[i]}</td>${r.map(v => {
    const a = Math.min(1, Math.abs(v) / mx) * .55; const bg = v >= 0 ? `rgba(63,181,138,${a})` : `rgba(217,83,79,${a})`;
    return `<td style="background:${hl ? bg : 'none'}">${(+v).toFixed(3)}</td>`; }).join('')}</tr>`).join('') + '</table>';
}
async function drawTech() {
  if (!tech) tech = await (await fetch('tech.json?v=43')).json();
  const T = $('#tech'), s = tech.ssf, proj = window.projKey(), pj = tech.projections[proj] || tech.projections.adobe;
  if (!s) { T.innerHTML = '<p class="note">No sensitivity estimate yet: run scripts/ssf_estimate.py.</p>'; return; }
  const wl = s.wl, ch = ['R', 'G', 'B', 'E'];
  const sim = s.simulation, simCols = Object.keys(sim[0]).filter(k => !['light', 'CCT'].includes(k));
  const charts = tech.charts || [];
  const cmfFits = s.luther_fit, lr = s['luther_residual_%'];
  T.innerHTML = `
  <h2>How the 4 sensor channels become 3</h2>
  <p class="note">${esc(s.note)} Peaks ${Object.entries(s.peaks_nm).map(([k, v]) => k + ' ' + v + ' nm').join(', ')}; UV cut ≈ ${s.envelope_nm.uv_cut} nm, IR cut ≈ ${s.envelope_nm.ir_cut} nm. Shaded band = Sony's patent range for the emerald peak (480–570 nm).</p>
  <div class="cards">
    <div class="card"><h3>1 · F828 sensitivities: estimated (solid) vs measured, Lelong 2008 (dashed)</h3><canvas id="c1"></canvas>
      ${legend([...ch.map(c => [COLS[c], c === 'E' ? 'E (emerald)' : c]), ['#999', 'measured at ONERA (Lelong et al. 2008, Sensors 8:3557, Fig. 3b), traced; each scaled to the estimate', 1]])}
      <p class="note">Both predict the chart raws equally well (rel. rms 7.5–8.1 %), so the shapes agree; the measured curves' channel heights do not match this camera's white balance, so they are shown scaled.</p></div>
    <div class="card"><h3>2 · The DNG's 3 channels: P × (white-balanced 4ch) · ${esc(tech.labels[proj] || proj)}</h3><canvas id="c2"></canvas>
      ${legend([[COLS.R, 'virtual R'], [COLS.G, 'virtual G'], [COLS.B, 'virtual B'], ['#666', 'original 4ch (faint)']])}</div>
    <div class="card"><h3>3 · 4 → 3 projection matrix P (rows = DNG channels)</h3>${mtable(pj.P, ['R′', 'G′', 'B′'], ch, true)}
      <p class="note">Each DNG channel is a weighted sum of the white-balanced R, G, B, E. Green = adds, red = subtracts. The one direction P discards is its null space.</p>
      <h3 style="margin-top:10px">DNG matrix M (ForwardMatrix, 3ch → XYZ D50) · noise gain ${pj.noise_gain}</h3>${mtable(pj.M, ['X', 'Y', 'Z'], ['R′', 'G′', 'B′'], false)}
      <p class="note">M·P = the 3×4 matrix Camera Raw would use on the 4 channels (Adobe projection: exactly Adobe's ForwardMatrix).</p></div>
    <div class="card"><h3>4 · Luther condition: best fit to the CIE colour-matching functions</h3><canvas id="c4"></canvas>
      ${legend([['#ddd', 'CIE x̄ ȳ z̄'], [COLS.E, '4 channels', 1], ['#d9a441', 'DNG 3ch (Adobe)', 1], ['#c77dff', 'DNG 3ch (optimised, daylight)', 1]])}
      <table class="t" style="margin-top:8px"><tr><th>Curves</th><th>misfit to x̄ȳz̄ (%)</th></tr>
      ${Object.entries(lr).map(([k, v]) => `<tr${v === Math.min(...Object.values(lr)) ? ' class="best"' : ''}><td>${esc(k)}</td><td>${v.toFixed(1)}</td></tr>`).join('')}</table>
      <p class="note">0 % = a perfect colorimeter. The emerald channel lowers the misfit by about a third, but only a high-gain (noisy) matrix uses all of it.</p></div>
  </div>

  <h2>Simulated colour error (ΔE00 mean / p90)</h2>
  <p class="note">${s.n_reflectances} reflectances under each light, using the estimated curves. Each variant gets its own best white-preserving matrix for that light. The "optimised" projection here is the daylight one, scored under every light. Noise-free: real photos add noise.</p>
  <div class="card"><table class="t"><tr><th>Light</th><th>CCT</th>${simCols.map(c => `<th>${esc(c)}</th>`).join('')}</tr>
    ${sim.map(r => { const best = Math.min(...simCols.map(c => r[c].mean)); return `<tr><td>${esc(r.light)}</td><td>${r.CCT} K</td>${simCols.map(c => `<td${r[c].mean === best ? ' style="color:var(--acc)"' : ''}>${r[c].mean.toFixed(2)} / ${r[c].p90.toFixed(2)}</td>`).join('')}</tr>`; }).join('')}
  </table></div>

  <h2>Measured on the test charts (ΔE00 mean / p90, leave-one-out fits)</h2>
  <p class="note">Real raws, reference = i1Pro 3 readings of the charts under the daylight measured at the shoot (296, 297). Includes the shots' own errors (uneven light, gloss).</p>
  <div class="card"><table class="t"><tr><th>Shot</th>${charts.length ? Object.keys(charts[0]).filter(k => charts[0][k] && charts[0][k].mean !== undefined).map(k => `<th>${esc(k)}</th>`).join('') : ''}</tr>
    ${charts.map(r => `<tr><td>${esc(r.shot)} · ${esc(r.chart)} · ${r.n_patches}</td>${Object.keys(r).filter(k => r[k] && r[k].mean !== undefined).map(k => `<td>${r[k].mean.toFixed(2)} / ${r[k].p90.toFixed(2)}</td>`).join('')}</tr>`).join('')}
  </table></div>

  <h2>Fit quality of the estimate</h2>
  <div class="card"><table class="t"><tr><th>Channel</th><th>peak nm</th><th>fit error (rel. rms %)</th><th>Passport predicted from SG (%)</th></tr>
    ${ch.map(c => `<tr><td style="color:${COLS[c]}">${c}</td><td>${s.peaks_nm[c]}</td><td>${s.fit[c]['fit_rel_rms_%']}</td><td>${s.fit[c]['passport_predicted_from_SG_rel_rms_%']}</td></tr>`).join('')}
  </table><p class="note">Model: two Gaussians per channel × a shared UV/IR-cut edge, fitted to ${s.n_patches} chart patches. An estimate, not a monochromator measurement: treat shapes beyond the main peaks as uncertain.</p></div>`;
  const S4 = s.S4, xs = wl;
  const meas = tech.measured ? tech.measured.S4.map((y, i) => { const k = Math.max(...S4[i]) / Math.max(...y); return {x: xs, y: y.map(v => v * k), c: COLS[ch[i]], dash: [5, 3], w: 1.5}; }) : [];
  plot($('#c1'), [...S4.map((y, i) => ({x: xs, y, c: COLS[ch[i]]})), ...meas], {y0: 0, band: [480, 570]});
  const S3 = pj.S3 || s.S3_virtual;
  plot($('#c2'), [...S4.map((y, i) => ({x: xs, y: y.map(v => v / Math.max(...S4.flat())), c: '#3a3a3a', w: 1})),
                   ...S3.map((y, i) => ({x: xs, y, c: COLS[ch[i]]}))]);
  const cmf = s.cmf, mxc = Math.max(...cmf.flat());
  const n = a => a.map(r => r.map(v => v / mxc));
  plot($('#c4'), [...n(cmf).map(y => ({x: xs, y, c: '#ddd', w: 2})),
                   ...n(cmfFits['4 channels']).map(y => ({x: xs, y, c: COLS.E, dash: [5, 3], w: 1.5})),
                   ...n(cmfFits['DNG 3ch, Adobe projection']).map(y => ({x: xs, y, c: '#d9a441', dash: [5, 3], w: 1.5})),
                   ...n(cmfFits['DNG 3ch, optimised projection']).map(y => ({x: xs, y, c: '#c77dff', dash: [2, 3], w: 1.5}))]);
}
window.addEventListener('resize', () => view === 'tech' && drawTech());

// ---------- start ----------
(async () => {
  C = await (await fetch('calib.json?v=43')).json();
  (C.looks || []).forEach((l, i) => $('#look').add(new Option(l.label, i)));
  $('#look').add(new Option('Adobe Standard: load yours…', 'load'));
  { const i = (C.looks || []).findIndex(l => /^Real/.test(l.label)); if (i >= 0) $('#look').value = String(i); }   // default look: Real SOOC
  let lastLook = $('#look').value;
  $('#look').addEventListener('change', () => {
    if ($('#look').value === 'load') { $('#look').value = lastLook; $('#dcpfile').value = ''; $('#dcpfile').click(); return; }
    lastLook = $('#look').value; namePreview(); refresh(); });
  $('#dcpfile').addEventListener('change', async () => {   // the user's own Camera Raw profile: read here, kept in memory only
    const f = $('#dcpfile').files[0]; if (!f) return;
    try {
      const lk = K.parseDCP(await f.arrayBuffer()), i = C.looks.push(lk) - 1, o = new Option(lk.label, i);
      $('#look').add(o, $('#look').querySelector('option[value="load"]')); $('#look').value = lastLook = String(i);
      log(`Profile "${lk.label}" loaded from ${f.name} (kept in this page only).`, 'ok'); namePreview(); refresh();
    } catch (e) { log(`${f.name}: ${e.message}`, 'bad'); }
  });
  renderStrip();
})();

// reset buttons: preview exposure, denoise, DNG exposure (EV)
const fire = (s, t) => $(s).dispatchEvent(new Event(t));
$('#evreset').addEventListener('click', () => { $('#ev').value = 0; $('#auto').checked = false; $('#autoev').checked = true; fire('#autoev', 'change'); });   // back to the default: Auto
$('#dnreset').addEventListener('click', () => { $('#dnamt').value = 50; fire('#dnamt', 'input'); $('#dn').checked = false; fire('#dn', 'change'); });
$('#xevreset').addEventListener('click', () => { $('#xev').value = 0; fire('#xev', 'input'); });

// ---------- Temp / Tint (Lightroom-style), typed values, double-click resets, copy / paste white balance ----------
const M0 = 500, M1 = 1e6 / 12000;                                  // the Temp slider is even in mired, like Lightroom's feel
const tempToS = T => Math.round((M0 - 1e6 / T) / (M0 - M1) * 1000), sToTemp = s => Math.round(1e6 / (M0 - s / 1000 * (M0 - M1)) / 10) * 10;
let ttKey = '';
function syncTT(p, n) {                                            // sliders follow the white balance in use
  const t = (wbMode === 'pick' && p.tt) || (() => { const k = n.join(); if (k !== ttKey) { ttKey = k; syncTT.v = K.ttOf(C, n); } return syncTT.v; })();
  $('#wbnote').textContent = `${t.T} K · tint ${t.tint > 0 ? '+' : ''}${t.tint}`;
  if (document.activeElement !== $('#temp')) $('#temp').value = tempToS(t.T);
  if (document.activeElement !== $('#tint')) $('#tint').value = t.tint;
  if (document.activeElement !== $('#tempnum')) $('#tempnum').value = t.T;
  if (document.activeElement !== $('#tintnum')) $('#tintnum').value = t.tint;
}
let ttT;
function setTT(T, tint) {
  if (cur < 0) return; const p = photos[cur];
  T = Math.min(12000, Math.max(2000, Math.round(T / 10) * 10)); tint = Math.min(150, Math.max(-150, Math.round(tint)));
  p.tt = {T, tint}; p.pick = K.neutralTT(C, T, tint); wbMode = 'pick'; setSeg('#wbseg', 'pick'); $('#mark').style.display = 'none';
  $('#tempnum').value = T; $('#tintnum').value = tint; renderStrip(); namePreview(); clearTimeout(ttT); ttT = live(120);
}
$('#temp').addEventListener('input', () => setTT(sToTemp(+$('#temp').value), +$('#tint').value));
$('#tint').addEventListener('input', () => setTT(sToTemp(+$('#temp').value), +$('#tint').value));
$('#tempnum').addEventListener('change', () => { $('#temp').value = tempToS(+$('#tempnum').value); setTT(+$('#tempnum').value, +$('#tintnum').value); });
$('#tintnum').addEventListener('change', () => { $('#tint').value = +$('#tintnum').value; setTT(+$('#tempnum').value, +$('#tintnum').value); });
function wbReset() { if (cur < 0) return; const p = photos[cur]; p.pick = null; p.tt = null; wbMode = 'asshot'; setSeg('#wbseg', 'asshot'); $('#mark').style.display = 'none'; renderStrip(); refresh(); }
$('#wbreset').addEventListener('click', wbReset);
let wbClip = null;
function wbCopy() { if (cur < 0) return; const p = photos[cur]; wbClip = {mode: wbMode, pick: p.pick, tt: p.tt};
  log(`White balance copied from ${p.name} (${wbMode === 'pick' ? (p.tt ? p.tt.T + ' K, tint ' + p.tt.tint : 'custom') : wbMode}).`, 'ok'); }
function wbPaste() {
  if (!wbClip) { log('Copy a white balance first (Copy, or ⌘/Ctrl + Shift + C).', 'bad'); return; }
  const tgt = photos.filter(p => p.sel).length ? photos.filter(p => p.sel) : cur >= 0 ? [photos[cur]] : [];
  for (const p of tgt) { if (wbClip.mode === 'pick') { p.pick = wbClip.pick && wbClip.pick.slice(); p.tt = wbClip.tt && {...wbClip.tt}; } else { p.pick = null; p.tt = null; } }
  if (wbClip.mode !== 'pick') wbMode = wbClip.mode; if (cur >= 0) show(cur);
  log(`White balance pasted onto ${tgt.length} photo${tgt.length === 1 ? '' : 's'}.`, 'ok');
}
$('#wbcopy').addEventListener('click', wbCopy); $('#wbpaste').addEventListener('click', wbPaste);
// typed values (Enter or leaving the field applies; ↑ ↓ step)
$('#evout').addEventListener('change', () => { const v = Math.min(6, Math.max(-4, +$('#evout').value || 0)); $('#ev').value = v; $('#auto').checked = false; $('#autoev').checked = false; refresh(); });
$('#dnout').addEventListener('change', () => { const v = Math.min(100, Math.max(5, Math.round((+$('#dnout').value || 50) / 5) * 5)); $('#dnamt').value = v; fire('#dnamt', 'input'); });
document.querySelectorAll('.slider .num').forEach(el => el.addEventListener('keydown', e => { if (e.key === 'Enter') { el.blur(); } }));
// double-click a slider's name to reset it (Lightroom)
document.querySelectorAll('.slider > span').forEach(sp => sp.addEventListener('dblclick', () => {
  const id = sp.parentElement.querySelector('input[type=range]').id;
  if (id === 'ev') $('#evreset').click(); else if (id === 'dnamt') { $('#dnamt').value = 50; fire('#dnamt', 'input'); } else wbReset();
}));
['#temp', '#tint'].forEach(s => $(s).addEventListener('dblclick', wbReset));
$('#dnamt').addEventListener('dblclick', () => { $('#dnamt').value = 50; fire('#dnamt', 'input'); });
