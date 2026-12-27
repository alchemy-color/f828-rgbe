// F828 RGBE web app: Lightroom-style UI around srf.js (decode) and convert.js (colour + DNG). Runs fully in the page.
import {decode, readMeta, thumbBlob} from './srf.js?v=68';
import * as K from './convert.js?v=68';
import * as G from './gpu.js?v=68';
import * as DN from './denoise.js?v=68';
import * as P from './pool.js?v=68';
import * as D4 from './decoder.js?v=68';
import {blend, reduce} from './blotch.js?v=68';

const SAMPLE = ['../samples/DSC01867.SRF', 'https://raw.githubusercontent.com/alchemy-color/f828-rgbe/main/samples/DSC01867.SRF'];
const $ = s => document.querySelector(s);
let converting = false, dest = 'beside';                  // dest: 'beside' (next to the original) | 'folder' (destDir) | 'download' (only where the browser cannot choose folders)
const PICK = !!window.showDirectoryPicker;                // Chrome, Edge
let destDir = null;                                       // the chosen folder's handle
const esc = s => String(s).replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
let C = null, photos = [], cur = -1, wbMode = 'asshot', mode = 'bayer', view = 'photo', infoMode = +(localStorage.getItem('f828info') ?? 1);
let Lca = null, L = null, Lkey = null, dec = null, Lfull = null;   // current photo's decoded raw, half image, full image (when zoomed)
const opened = new Map(), KEEP = 5;                      // photos already decoded, per CA setting: the ones just seen and the next one
let going = 1;                                           // direction last moved in
// Finished preview steps (full-size image, denoise, fringing + distortion), so a switch set back shows at once: slot -> {key, val, bytes}.
// The least used go first when they pass BUDGET. A slot holds one picture: while a slider moves, only its last one stays.
const steps = new Map(), BUDGET = matchMedia('(pointer: coarse)').matches ? 150e6 : navigator.deviceMemory >= 8 ? 900e6 : 500e6, ids = new WeakMap(); let idN = 0;
const idOf = p => { if (!ids.has(p)) ids.set(p, ++idN); return ids.get(p); };
function had(slot, key) { const e = steps.get(slot); if (!e || e.key !== key) return; steps.delete(slot); steps.set(slot, e); return e.val; }
function keep(slot, key, val, bytes) {
  steps.delete(slot); steps.set(slot, {key, val, bytes}); let n = 0; for (const e of steps.values()) n += e.bytes;
  for (const [s, e] of steps) { if (n <= BUDGET || steps.size < 2) break; steps.delete(s); n -= e.bytes; } return val;
}
const unkeep = (slot, val) => { if (steps.get(slot)?.val === val) steps.delete(slot); };
function open(p, ca) {
  const k = idOf(p) + '|' + ca; let o = opened.get(k); opened.delete(k); if (!o) { o = {ca, job: P.open(p.file, p.meta.focal, ca)}; o.job.then(() => { o.ready = true; }, () => { if (opened.get(k) === o) opened.delete(k); }); }
  opened.set(k, o); while (opened.size > KEEP) opened.delete(opened.keys().next().value); return o;
}
const wantCA = p => !!($('#ca').checked && p.meta.focal);      // CA is corrected while the raw is read
function ahead() { const p = photos[cur + going]; const has = q => opened.has(idOf(q) + '|' + wantCA(q)); if (p && !converting && !has(p)) { const now = photos[cur]; open(p, wantCA(p)).job.catch(() => {}); if (has(now)) open(now, wantCA(now)); } }

// ---------- loading ----------
// list: File, or {file, dir} with the folder's handle (Open folder…), which is what lets a DNG be saved next to its raw
async function addFiles(list) {
  const start = photos.length; let first = -1, done = 0;
  for (const it of list) {
    const f = it.file || it, dir = it.dir || null, old = photos.findIndex(p => p.name === f.name && p.file.size === f.size && p.file.lastModified === f.lastModified);
    if (old >= 0) { if (dir) photos[old].dir = dir; if (first < 0) first = old; continue; }      // already open
    load(done++ / list.length, `Opening ${done} of ${list.length}…`);
    const buf = await f.arrayBuffer(); let meta;
    try { meta = readMeta(buf); } catch (e) { log(`${f.name}: ${e.message}`, 'bad'); continue; }
    const t = thumbBlob(buf, meta);
    photos.push({name: f.name, file: f, dir, meta, thumb: t ? URL.createObjectURL(t) : '', rot: 0, pick: null, tt: null, sel: false, done: false});
  }
  loadEnd(); await markDone();
  renderStrip(); if (photos.length > start) show(start); else if (first >= 0) show(first);
}
// Open folder…: Chrome / Edge give a folder handle (DNGs can go next to the raws); elsewhere the files are only read
async function* walk(dir) { for await (const h of dir.values()) { if (h.kind === 'directory') yield* walk(h); else if (/\.srf$/i.test(h.name) && !h.name.startsWith('.')) yield {file: await h.getFile(), dir}; } }
async function addDir(dir) {
  const l = []; try { for await (const x of walk(dir)) l.push(x); } catch (e) { log(`${dir.name}: ${e.message}`, 'bad'); }
  l.sort((a, b) => a.file.name.localeCompare(b.file.name));
  if (l.length) { await addFiles(l); log(`Opened ${dir.name}: ${l.length} photo${l.length > 1 ? 's' : ''}`, 'ok'); } else log(`No .SRF raws in ${dir.name}`, 'bad');
}
async function openFolder() {
  if (!window.showDirectoryPicker) { $('#folder').click(); return; }
  let dir; try { dir = await window.showDirectoryPicker({mode: 'readwrite', id: 'f828-raws'}); }
  catch (e) { if (e.name !== 'AbortError') log('Could not open the folder: ' + e.message, 'bad'); return; }
  await addDir(dir);
}
$('#folder').addEventListener('change', async e => { const l = [...e.target.files].filter(f => /\.srf$/i.test(f.name)); e.target.value = '';
  if (l.length) await addFiles(l); else log('No .SRF raws in that folder', 'bad'); });
['#addfolder', '#openfolder'].forEach(s => $(s).addEventListener('click', e => { e.preventDefault(); e.stopPropagation(); openFolder(); }));
async function markDone() {        // DNG badge: the folder already holds a DNG of this raw
  const by = new Map(); for (const p of photos) if (p.dir) by.set(p.dir, [...(by.get(p.dir) || []), p]); if (destDir) by.set(destDir, photos);
  for (const [dir, ps] of by) { const names = []; try { for await (const k of dir.keys()) if (/\.dng$/i.test(k)) names.push(k); } catch (e) { continue; }
    if (subName()) try { for await (const k of (await dir.getDirectoryHandle(subName())).keys()) if (/\.dng$/i.test(k)) names.push(k); } catch (e) { /* not made yet */ }
    for (const p of ps) if (names.some(k => k.startsWith(p.name.replace(/\.srf$/i, '') + '_'))) p.done = true; }
}
$('#files').addEventListener('change', e => { addFiles([...e.target.files]); e.target.value = ''; });
['#addbtn', '#openbtn'].forEach(s => $(s).addEventListener('click', e => { e.preventDefault(); e.stopPropagation(); $('#files').click(); }));
$('#samplebtn').addEventListener('click', async () => {
  load(0, 'Downloading the sample raw…');
  for (const u of SAMPLE) {
    try { const r = await fetch(u); if (!r.ok) continue; const tot = +r.headers.get('Content-Length') || 17393344, rd = r.body.getReader(), parts = []; let n = 0;
      for (;;) { const {done, value} = await rd.read(); if (done) break; parts.push(value); n += value.length; load(n / tot, `Downloading the sample raw… ${Math.round(n / 1e6)} of ${Math.round(tot / 1e6)} MB`); }
      const b = new Blob(parts); loadEnd(); await addFiles([new File([b], 'DSC01867.SRF')]); return; } catch (e) { /* next */ }
  }
  loadEnd(); log('Could not download the sample.', 'bad');
});
document.addEventListener('dragover', e => { e.preventDefault(); $('#drop').classList.add('over'); });
document.addEventListener('dragleave', e => { if (!e.relatedTarget) $('#drop').classList.remove('over'); });
document.addEventListener('drop', e => { e.preventDefault(); $('#drop').classList.remove('over'); 
  const its = [...e.dataTransfer.items].filter(i => i.kind === 'file'), files = [...e.dataTransfer.files].filter(f => /\.srf$/i.test(f.name));
  if (its[0]?.getAsFileSystemHandle) Promise.all(its.map(i => i.getAsFileSystemHandle())).then(async hs => { for (const h of hs) if (h?.kind === 'directory') await addDir(h); if (files.length) addFiles(files); });
  else addFiles(files); });

// ---------- progress and the save card, over the loupe ----------
const ic = n => `<svg class="i"><use href="#i-${n}"/></svg>`, TICK = ic('check');
let toastT; function toast(s, cls) { const t = $('#toast'); t.textContent = s; t.className = 'pill on' + (cls === 'bad' ? ' bad' : ''); clearTimeout(toastT); toastT = setTimeout(() => t.classList.remove('on'), cls === 'bad' ? 6000 : 2600); }
document.addEventListener('click', e => document.querySelectorAll('details.menu[open]').forEach(m => { if (!m.contains(e.target) || e.target.closest('.pop button')) m.open = false; }));
const plural = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`;
function load(f, text) { const e = $('#load'); e.classList.add('on'); e.querySelector('i').style.width = Math.round(100 * Math.min(1, Math.max(0.03, f))) + '%'; e.querySelector('span').textContent = /^(Reading|Decoding|Rendering|Drawing)/.test(text) ? '' : text; }
function loadEnd() { $('#load').classList.remove('on'); $('#load i').style.width = '0'; }
let cardT, stopSaving = false;
function cardHide() { clearTimeout(cardT); $('#card').className = ''; }
function cardSaving(k, n, name, f, what) {              // photo k of n; f = how far this one is, 0..1
  const c = $('#card'); clearTimeout(cardT);
  if (c.className !== 'on') { c.className = 'on'; c.innerHTML = '<div class="ct"></div><div class="cs"></div><div class="bar"><i></i></div><div class="row"><span class="grow"></span><button class="btn">Stop</button></div>';
    c.querySelector('.btn').onclick = e => { stopSaving = true; e.target.disabled = true; e.target.textContent = 'Stopping…'; }; }
  c.querySelector('.ct').textContent = n > 1 ? `Saving ${k} of ${n}` : 'Saving'; c.querySelector('.cs').textContent = name; c.title = what; c.querySelector('i').style.width = Math.round(100 * (k - 1 + f) / n) + '%';
}
function cardDone({ok, old, errs, left, where, whereFull, action, onAction, verb = 'saved'}) {
  const c = $('#card'), bad = errs.length > 0; clearTimeout(cardT); c.className = 'on ' + (bad ? 'bad' : 'ok'); c.title = '';
  c.innerHTML = `<button class="ib close" title="Close" aria-label="Close">${ic('x')}</button><div class="ct">${ic(bad ? 'x' : 'check')}${ok ? `${plural(ok, 'DNG')} ${verb}` : bad ? 'Not saved' : old ? 'Already saved' : 'Nothing saved'}</div>`
    + (where && (ok || old) ? `<div class="cs" title="${esc(whereFull || where)}">${esc(where)}</div>` : '') + (old ? `<div class="cs dim">${old} already existed</div>` : '')
    + (left ? `<div class="cs dim">${left} not saved</div>` : '') + errs.slice(0, 3).map(e => `<div class="cs err">${esc(e)}</div>`).join('') + (errs.length > 3 ? `<div class="cs err">and ${errs.length - 3} more</div>` : '')
    + (action && (ok || old) ? `<div class="row"><button class="btn">${action}</button></div>` : '');
  c.querySelector('.close').onclick = cardHide; const a = c.querySelector('.row button'); if (a) a.onclick = onAction;
  if (!bad) cardT = setTimeout(cardHide, 15000);
}
window.addEventListener('beforeunload', e => { if (converting) e.preventDefault(); });
document.addEventListener('click', e => { if (e.detail) e.target.closest?.('button, summary')?.blur(); });      // after a mouse click, space goes on ticking photos
$('#list').addEventListener('wheel', e => { if (Math.abs(e.deltaY) > Math.abs(e.deltaX)) { e.preventDefault(); $('#list').scrollLeft += e.deltaY; } }, {passive: false});
const tick = () => new Promise(r => { const t = setTimeout(r, 60); requestAnimationFrame(() => setTimeout(() => { clearTimeout(t); r(); }, 0)); });   // let the bar paint before heavy work

// ---------- filmstrip ----------
function renderStrip() {
  $('#nshown').textContent = photos.length || '';
  $('#drop').style.display = photos.length ? 'none' : ''; document.body.classList.toggle('start', !photos.length);
  $('#list').innerHTML = photos.map((p, i) => `<div class="item${i === cur ? ' cur' : ''}${p.sel ? ' sel' : ''}" data-i="${i}" title="${esc(p.name)} · ${esc(p.meta.date)}">
    <div class="pic"><img src="${p.thumb}" style="${p.rot ? `transform:rotate(${p.rot}deg)${p.rot % 180 ? ' scale(.57)' : ''}` : ''}"><button class="tick" role="checkbox" aria-checked="${p.sel}" aria-label="Tick ${esc(p.name)}" title="Select (space)">${TICK}</button>
    <span class="badges">${p.pick ? `<span class="badge" title="Own white balance">${ic('pip')}</span>` : ''}${p.done ? '<span class="badge" title="A DNG of this raw was saved">Saved</span>' : ''}</span>
    </div><span class="nm">${esc(p.name.replace(/\.srf$/i, ''))}<i>.SRF</i></span></div>`).join('');
  const n = photos.filter(p => p.sel).length; $('#sel').disabled = !n || converting; $('#sel').textContent = converting ? 'Saving…' : n ? `Save ${plural(n, 'DNG')} to disk` : 'Save DNGs to disk'; saveNote(); $('#nsel').textContent = n ? n + ' selected' : ''; $('#selnone').hidden = !n; $('#selall').hidden = !photos.length;
}
function saveNote() {
  const s = photos.filter(p => p.sel), n = s.length, lone = dest === 'beside' ? s.filter(p => !p.dir).length : 0, el = $('#savenote'); el.classList.remove('warn');
  el.textContent = !n ? (photos.length ? 'Select photos below' : '')
    : lone ? 'Save will ask for a folder'
    : `${Math.round(n * (mode === 'linear' ? 49 : 16.4) * ($('#up').checked ? 4 : 1))} MB · ${dest === 'beside' ? 'next to the raw' + (n > 1 ? 's' : '') + (subName() ? ', in ' + subName() : '') : dest === 'folder' ? 'in ' + destDir.name + (subName() ? ' / ' + subName() : '') : 'Downloads folder'}`;
}
let lastTick = -1;
$('#list').addEventListener('click', e => { const it = e.target.closest('.item'); if (!it) return; const i = +it.dataset.i;
  if (e.target.closest('.tick')) { const on = !photos[i].sel, a = lastTick;
    if (e.shiftKey && a >= 0) for (let j = Math.min(a, i); j <= Math.max(a, i); j++) photos[j].sel = on; else photos[i].sel = on; lastTick = i; renderStrip(); return; } show(i); });
$('#selall').addEventListener('click', () => { photos.forEach(p => p.sel = true); renderStrip(); });
$('#selnone').addEventListener('click', () => { photos.forEach(p => p.sel = false); renderStrip(); });

// ---------- loupe ----------
window.projKey = () => proj();
function proj() { return 'adobe'; }   // one colour method: Camera Raw's own 4-colour space, so the DNG renders like the SRF
function wbOf(p) { return p.pick && (wbMode === 'pick' || p !== photos[cur]) ? p.pick   // a photo keeps its own white balance unless a preset is chosen while it is on screen
   : wbMode === 'asshot' || wbMode === 'pick' ? (p.meta.wb || 'daylight') : wbMode; }
async function show(i) {
  if (i < 0 || i >= photos.length) return; if (cur >= 0 && i !== cur) going = i < cur ? -1 : 1; cur = i; const p = photos[i];
  if (p.pick && wbMode !== 'pick') { wbMode = 'pick'; setSeg('#wbseg', 'pick'); } else if (!p.pick && wbMode === 'pick') { wbMode = 'asshot'; setSeg('#wbseg', 'asshot'); }
  renderStrip(); document.querySelector(`.item[data-i="${i}"]`)?.scrollIntoView({block: 'nearest', inline: 'center', behavior: 'smooth'});
  CMP.close(); setPicking(false); showInfo(); if (view !== 'photo') setView('photo'); zoom(true); await refresh();
}
// live slider updates on the graphics card: one render per frame, the latest value wins
let liveBusy = false, livePending = false;
function live(ms) { if (!gpuOn) return setTimeout(refresh, ms); livePending = true; if (!liveBusy) liveRun(); }
async function liveRun() { liveBusy = true; while (livePending) { livePending = false; await new Promise(r => requestAnimationFrame(r)); await refresh(); } liveBusy = false; }
let refreshN = 0;
async function fullImg(p, ca, say) {                     // the full-size image of the photo on screen, into Lfull; null when another came up meanwhile
  if (Lfull) return Lfull; const slot = 'full|' + idOf(p) + '|' + ca, here = () => photos[cur] === p && Lkey === p && Lca === ca; let e = had(slot, slot);
  if (!e?.ready) { await say('Full resolution…'); if (!here()) return null; e = had(slot, slot); }
  if (!e) { const d = dec; e = {job: P.full(d, ca)}; keep(slot, slot, e, d.W * d.H * 16); const mine = e; e.job.then(() => { mine.ready = true; }, () => unkeep(slot, mine)); }
  const f = await e.job; return here() ? Lfull = f : null;
}
async function refresh() {
  if (cur < 0) return; const p = photos[cur], my = ++refreshN;
  let from = 0; const fresh = Lkey !== p, step = async (f, t) => { from = f; load(f, t); await tick(); };
  const ca = wantCA(p);
  try {
    if (Lkey !== p || Lca !== ca) {
      const o = open(p, ca); if (!o.ready) { if (fresh) $('#view').classList.add('stale'); await step(0.3, 'Decoding…'); }
      const r = await o.job; if (photos[cur] !== p || wantCA(p) !== ca) return;
      if (Lkey !== p || Lca !== ca) { dec = r.dec; L = r.L; Lfull = null; Lkey = p; Lca = ca; }
    }
    if (wantFull() && !Lfull && !await fullImg(p, ca, t => step(0.7, t))) return;
  } catch (e) { loadEnd(); $('#view').classList.remove('stale'); $('#prev').style.display = 'none'; log(`${p.name}: ${e.message}`, 'bad'); return; }
  const full = wantFull(), Lb = full ? Lfull : L;
  const n = K.neutral(C, wbOf(p)), pr = proj(), ev = $('#auto').checked ? null : (+$('#ev').value);
  const warp = $('#distort').checked && p.meta.focal, pf = $('#pf').checked, [al, ac] = dnAmt(), amt = Math.max(al, ac), bl = decOn() ? 0 : blAmt(), own = Array.isArray(wbOf(p)) ? 'own' : n.join();
  const fxSlot = ['fx', idOf(p), pr, own, full, Lca, amt > 0, pf, bl > 0, !!warp].join('|'), pfKey = [n.join(), al, ac].join('|'), fxKey = pfKey + '|' + bl, pfSlot = 'p' + fxSlot;
  const Lr = ednL(p, n, pr, Lb, full); let cam = had(fxSlot, fxKey) || null, done = !!cam;
  if (!done && amt > 0) { try { cam = await previewDN(p, n, pr, Lr, full, al, ac); } catch (e) { log('Denoise: ' + e.message, 'bad'); } if (refreshN !== my || photos[cur] !== p) return; }
  if (!done && (pf || warp || bl)) {
    const dnOk = !!cam || !amt; if (!cam) cam = camOf(Lr, pr, n).cam;
    {
      const was = pf && bl && dnOk ? had(pfSlot, pfKey) : null; if (was) cam = was.slice();      // only the Blotches slider moved
      else if (pf) {
        const say = async f => { load(from + (1 - from) * f, 'Removing purple fringing…'); await tick(); return refreshN === my && photos[cur] === p; };
        if (!await say(0)) return;                      // a newer refresh has taken over
        await P.defringe(cam, Lr.w, Lr.h, !full, f => { if (refreshN === my) load(from + (1 - from) * f, 'Removing purple fringing…'); }); if (refreshN !== my || photos[cur] !== p) return;
        if (bl && dnOk) keep(pfSlot, pfKey, cam.slice(), cam.byteLength);
      }
      if (bl) { await reduce(cam, Lr.w, Lr.h, !full, n, C.projections[pr], bl, isoOf(p), P.blur); if (refreshN !== my || photos[cur] !== p) return; }
      if (warp) K.lensWarpRGB(cam, Lr.w, Lr.h, p.meta.focal, C);
      if (dnOk) keep(fxSlot, fxKey, cam, cam.byteLength);
    }
  }
  const aev = $('#autoev').checked, prof = {look: $('#look').value, ev: ($('#auto').checked || aev ? 0 : +$('#ev').value), auto: aev};   // as Camera Raw opens the DNG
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
  const pe = $('#auto').checked ? 0 : aev ? Math.round(e2 * 10) / 10 : +$('#ev').value; $('#ev').value = pe;
  if (document.activeElement !== $('#evout')) $('#evout').value = pe.toFixed(1);
  stats(p, n, pr); namePreview(); loadEnd(); CMP.update(true); $('#view').classList.remove('stale'); setTimeout(ahead, 60);
}
// GPU preview (WebGL2) when the browser has it; ?cpu in the address forces the processor path
const gpuOn = !/[?&]cpu\b/.test(location.search) && G.init($('#prev'));
// ---------- neural denoise ----------
function camOf(L, pr, n) {      // white-balanced 3ch image + its ForwardMatrix
  const P = C.projections[pr], out = K.project3(C, L, pr), a = K.asShot(P, n), {FM} = K.sceneFM(C, P, n);
  for (let i = 0; i < out.length; i++) out[i] /= a[i % 3]; return {cam: out, M: FM, a};
}
let ednCache = {key: null, L: null};
function ednL(p, n, pr, Lb, full) {   // preview image with the emerald direction smoothed (edn- projections only)
  if (!pr.startsWith('edn-')) return Lb;
  const key = [p.name, cur, pr, n.join(), full].join('|');
  if (ednCache.key !== key) ednCache = {key, L: K.emeraldDN(C, Lb, pr, n, !full)};
  return ednCache.L;
}
async function previewDN(p, n, pr, Lr, full, l, c4) { const [a, b] = await dnPair(p, n, pr, Lr, full); return blend(a, b, l, c4); }
async function dnPair(p, n, pr, Lr, full) {              // the picture and its fully denoised version
  const key = n.join(), slot = ['dn', idOf(p), pr, Array.isArray(wbOf(p)) ? 'own' : key, full, Lca].join('|');
  let c = had(slot, key);
  if (!c) {                      // one run per image: refreshes during a run wait for it instead of starting another
    const {cam, M} = camOf(Lr, pr, n);
    load(0.05, 'Loading the denoiser…');
    const job = DN.denoise(cam, Lr.w, Lr.h, M, 1, (k, m) => { if (photos[cur] === p) load(k / m, `Denoising ${k} of ${m}…`); });
    c = keep(slot, key, {cam, job}, 2 * cam.byteLength); const mine = c;
    job.then(() => { $('#dnnote').title = `Runs on the ${DN.backendName() === 'webgpu' ? 'graphics card' : 'processor (slow)'}`; }, () => unkeep(slot, mine));
  }
  return [c.cam, await c.job];
}
$('#dn').addEventListener('change', () => { namePreview(); refresh(); });
let upKind = '4ch';                                      // which upscaler: '4ch' = the F828's own decoder, 'std' = LiteRAWFormer
const isoOf = p => +p.meta.iso || 64, decOn = () => $('#up').checked && upKind === '4ch', amt = id => +$('#' + id).value / 100;
// Luma and chroma amounts, of the denoise at 8 MP and of the 4-channel upscale. Double-click: back to data-d.
const AMTS = ['dnl', 'dnc', 'dnb', 'upl', 'upc', 'upb'], blAmt = () => decOn() ? amt('upb') : $('#dn').checked ? amt('dnb') : 0, dnAmt = () => decOn() ? [amt('upl'), amt('upc')] : $('#dn').checked ? [amt('dnl'), amt('dnc')] : [0, 0], dnOn = () => !decOn() && Math.max(...dnAmt()) > 0;
const nr = () => { const [l, c] = dnAmt().map(v => Math.round(100 * v)), b = Math.round(100 * blAmt()); return 'nr' + (l === c ? l : l + 'c' + c) + (b ? 'b' + b : ''); };
function upState() {                                    // the decoder denoises by itself
  const on = decOn(); $('.uprow').classList.toggle('std', upKind !== '4ch');
  for (const x of ['#dn', '#dnl', '#dnlout', '#dnc', '#dncout', '#dnb', '#dnbout']) $(x).disabled = on; $('#dnnote').textContent = on ? 'Set in Upscale 2×' : '';
  $('#upnote').textContent = $('#up').checked && !navigator.gpu ? 'Slow in this browser' : '';
}
seg('#upseg', v => { upKind = v; upState(); refresh(); namePreview(); });
$('#up').addEventListener('change', () => { upState(); refresh(); namePreview(); saveNote(); });
let dnT, grT; const redo = () => { clearTimeout(grT); grT = setTimeout(CMP.update, 120); };
function slReset(id) { const e = $('#' + id); e.value = e.dataset.d; e.dispatchEvent(new Event('input')); }
for (const id of AMTS) { const e = $('#' + id), o = $(`#${id}out`);
  e.addEventListener('input', () => { o.value = e.value; namePreview(); if (id[0] === 'u') redo(); else if ($('#dn').checked) { clearTimeout(dnT); dnT = setTimeout(refresh, 150); } });
  o.addEventListener('change', () => { e.value = Math.min(100, Math.max(0, +o.value || 0)); e.dispatchEvent(new Event('input')); }); e.addEventListener('dblclick', () => slReset(id)); }

// what Before / after shows on its right side: the photo as the settings would save it
const cmpWhat = () => { const dn = !decOn() && (dnOn() || blAmt() > 0), up = decOn() ? '4ch' : $('#up').checked ? 'std' : ''; return {up, l: dnAmt()[0], c: dnAmt()[1], b: blAmt(), label: up === '4ch' ? '<b>2×</b> 32 MP, 4-channel' : up ? '<b>2×</b> 32 MP, Standard' + (dn ? ', denoised' : '') : '<b>1×</b> 8 MP, ' + (dn ? 'denoised' : 'no denoise or upscale')}; };
// the tag on the normal preview, which is always the 8 MP picture
function scaleTag() { $('#xtag').innerHTML = cur < 0 ? '' : '<b>1×</b> 8 MP' + ($('#up').checked ? ' <span class="x2">· saves 2×</span>' : ''); }
// ---- Before / after, 100 to 800 %: the plain 8 MP picture enlarged | the photo with the chosen denoise and upscale (100 % = one 2x pixel per screen pixel). Only the part on screen is made.
// Port of compare() in gui/server.py: cx, cy = the centre, 0..1 of the photo as shown; cw, ch = size in 2x pixels.
async function compare(p, {cx, cy, cw, ch, warped, up, l, c, b}, still, say) {
  const ca = wantCA(p), n = K.neutral(C, wbOf(p)), pj = C.projections.adobe, rot = p.rot, f = p.meta.focal, d = dec, Lf = await fullImg(p, ca, async t => { say(0.3, t); await tick(); }); if (!Lf || !still()) return null;
  const W = Lf.w & ~1, H = Lf.h & ~1, a = K.asShot(pj, n), wb = pj.P.map(q => q.reduce((s, v, k) => s + v * n[k] / pj.n_ref[k], 0)), top = Math.max(...wb), A = pj.P.map((q, i) => q.map((v, k) => v / pj.n_ref[k] / a[i]));
  let [x, y] = rot === 90 ? [cy, 1 - cx] : rot === 180 ? [1 - cx, 1 - cy] : rot === 270 ? [1 - cy, cx] : [cx, cy];      // back to the sensor's frame
  if (warped && f) { const k = K.lensOf(C, f).k, X = (x - .5) * W, Y = (y - .5) * H, r2 = (X * X + Y * Y) / ((W / 2) ** 2 + (H / 2) ** 2), m = k[0] + r2 * (k[1] + r2 * (k[2] + r2 * k[3])); x = .5 + X * m / W; y = .5 + Y * m / H; }
  if (rot % 180) [cw, ch] = [ch, cw]; const size = (v, s) => Math.min(s, Math.max(320, Math.min(1400, Math.floor((v + 3) / 4) * 2))), rw = size(cw, W), rh = size(ch, H), org = (v, s, r) => Math.floor(Math.min(s - r, Math.max(0, Math.round(v * s - r / 2))) / 2) * 2, x0 = org(x, W, rw), y0 = org(y, H, rh);
  const M = D4.MARGIN(b), a0 = Math.max(0, y0 - M), b0 = Math.min(H, y0 + rh + M), c0 = Math.max(0, x0 - M), d0 = Math.min(W, x0 + rw + M), w = d0 - c0, h = b0 - a0, now = new Float32Array(w * h * 3);
  for (let i = 0, o = 0; i < h; i++) for (let j = 0, s = ((a0 + i) * Lf.w + c0) * 4; j < w; j++, s += 4) for (let k = 0; k < 3; k++) now[o++] = A[k][0] * Lf.img[s] + A[k][1] * Lf.img[s + 1] + A[k][2] * Lf.img[s + 2] + A[k][3] * Lf.img[s + 3];
  const dec4 = up === '4ch', nd = !dec4 && Math.max(l, c) > 0, whole = (q, k) => { for (let i = 0, o = 0; i < h; i++) for (let j = 0, s = ((a0 + i) * Lf.w + c0) * 3; j < 3 * w; j++) k[o++] = q[s++]; return k; };
  let after = null; if (dec4) { say(0.6, 'Upscaling…'); after = await D4.decode(d, now.map(v => v / top), {x0: c0, y0: a0, w, h}, n, pj, {luma: l, chroma: c, blotch: b, iso: isoOf(p), blur: P.blur}); if (!still()) return null; for (let i = 0; i < after.length; i++) after[i] *= top; }
  let fr = null; if ($('#pf').checked) {
    const slot = 'cmp|' + idOf(p) + '|' + ca, key = n.join(); let q = had(slot, key);
    if (!q) { q = camOf(Lf, 'adobe', n).cam; await P.defringe(q, Lf.w, Lf.h, false, v => { if (still()) say(0.6 + 0.35 * v, 'Removing purple fringing…'); }); keep(slot, key, q, q.byteLength); if (!still()) return null; }
    fr = dec4 ? new Float32Array(now.length) : null; if (!fr) whole(q, now); else for (let i = 0, o = 0; i < h; i++) for (let j = 0, s = ((a0 + i) * Lf.w + c0) * 3; j < 3 * w; j++, s++, o++) { fr[o] = q[s] - now[o]; now[o] = q[s]; } }
  if (!dec4) {                                           // in the order of saving: denoise, purple fringing, blotches, upscale
    after = now; if (nd) {
      const [u0, u1] = await dnPair(p, n, 'adobe', Lf, true); if (!still()) return null;      // then only this part, with the 80 pixels around it that the fringing step looks at
      const m = $('#pf').checked ? 80 : 0, ya = Math.max(0, a0 - m), yb = Math.min(Lf.h, b0 + m), xa = Math.max(0, c0 - m), xb = Math.min(Lf.w, d0 + m), pw = xb - xa, cut = q => { const o = new Float32Array(pw * (yb - ya) * 3); for (let i = ya; i < yb; i++) o.set(q.subarray((i * Lf.w + xa) * 3, (i * Lf.w + xb) * 3), (i - ya) * pw * 3); return o; };
      const q = blend(cut(u0), cut(u1), l, c); if (m) { await P.defringe(q, pw, yb - ya, false, v => { if (still()) say(0.6 + 0.3 * v, 'Removing purple fringing…'); }); if (!still()) return null; }
      after = new Float32Array(now.length); for (let i = 0; i < h; i++) after.set(q.subarray(((i + a0 - ya) * pw + c0 - xa) * 3, ((i + a0 - ya) * pw + d0 - xa) * 3), i * w * 3); }
    if (b > 0) { if (after === now) after = now.slice(); await reduce(after, w, h, false, n, pj, b, isoOf(p), P.blur); if (!still()) return null; }
    if (up) { const x = after.slice(); for (let i = 0; i < x.length; i++) x[i] *= a[i % 3];
      const u = await DN.upscale(x, w, h, false, pj.peak, (k, m) => { if (!still()) throw new Error('newer settings'); say(0.2 + 0.8 * k / m, `Upscaling ${k} of ${m}…`); }); if (!still()) return null;
      after = new Float32Array(u.length); for (let i = 0; i < u.length; i++) after[i] = u[i] / 65535 * pj.peak / a[i % 3]; }
  }
  const same = after === now, A2 = !dec4 && !up && !same ? D4.doubler(after, w, h, 3) : null, r3 = new Float32Array(6 * w);
  const tw = 2 * rw, th = 2 * rh, buf = new Float32Array(2 * tw * th * 3), turn = rot % 180, ow = turn ? th : tw, oh = turn ? tw : th, B2 = D4.doubler(now, w, h, 3), F2 = fr && D4.doubler(fr, w, h), r1 = new Float32Array(6 * w), r2 = new Float32Array(6 * w);
  for (let i = 0; i < th; i++) { const Y = 2 * (y0 - a0) + i; B2(Y, r1); if (F2) F2(Y, r2); if (A2) A2(Y, r3);
    for (let j = 0; j < tw; j++) { const X = 2 * (x0 - c0) + j, s = (Y * 2 * w + X) * 3, [u, v] = rot === 90 ? [th - 1 - i, j] : rot === 180 ? [tw - 1 - j, th - 1 - i] : rot === 270 ? [i, tw - 1 - j] : [j, i], o = (v * ow + u) * 3, o2 = o + tw * th * 3;
      for (let k = 0; k < 3; k++) { buf[o + k] = r1[3 * X + k]; buf[o2 + k] = same ? r1[3 * X + k] : A2 ? r3[3 * X + k] : F2 ? Math.max(0, after[s + k] + r2[3 * X + k]) : after[s + k]; } } }
  x = (x0 + rw / 2) / W; y = (y0 + rh / 2) / H; [x, y] = rot === 90 ? [1 - y, x] : rot === 180 ? [1 - x, 1 - y] : rot === 270 ? [y, 1 - x] : [x, y];
  return {cam: buf, n, w: ow, h: oh, x, y, W: 2 * (turn ? H : W), H: 2 * (turn ? W : H)};
}
let pairGL, pairCv = null;
async function pairInit() { if (pairCv) return; pairCv = document.createElement('canvas'); pairGL = gpuOn ? await import('./gpu.js?v=68&pair') : null; if (pairGL && !pairGL.init(pairCv)) pairGL = null; }      // its own graphics context
function pair(d) {                                       // before over after, in one picture so both get the same highlights
  const Lp = {w: d.w, h: 2 * d.h}, prof = {look: $('#look').value, ev: +$('#ev').value, auto: false};
  if (pairGL) pairGL.render(pairCv, C, Lp, 'adobe', d.n, 0, d.cam, prof); else { const r = K.render(C, Lp, 'adobe', d.n, null, 0, d.cam, prof); pairCv.width = Lp.w; pairCv.height = Lp.h; pairCv.getContext('2d').putImageData(r.image, 0, 0); }
  return pairCv;
}
// c = the centre of the view, z = zoom; D = the part loaded, with its own centre, so moving inside it needs nothing new.
const CMP = (() => {
  const box = $('#cmp'), [ca, cb] = box.querySelectorAll('canvas'); let on = false, at = .5, c = null, z = 1, D = null, id = 0, grab = null;
  const lim = (v, half) => half >= .5 ? .5 : Math.min(1 - half, Math.max(half, v)), clamp = v => Math.min(1, Math.max(0, v));
  const span = () => { const r = box.getBoundingClientRect(), d = devicePixelRatio; return [r, r.width * d / z / D.W, r.height * d / z / D.H]; };      // the view as a share of the photo
  function place() {
    const r = box.getBoundingClientRect(), d = devicePixelRatio, k = z / d; box.style.setProperty('--at', at * r.width + 'px');
    $('#zpct').textContent = Math.round(100 * z) + ' %'; document.querySelectorAll('#zoomctl button').forEach(b => b.classList.toggle('on', +b.dataset.z === z)); if (!D) return;
    const [, w, h] = span(); if (!c.warped) c = {...c, x: lim(c.x, w / 2), y: lim(c.y, h / 2)};
    const x = r.width / 2 + ((D.x - c.x) * D.W - D.w / 2) * k, y = r.height / 2 + ((D.y - c.y) * D.H - D.h / 2) * k;
    for (const q of [ca, cb]) { q.style.transform = `translate(${x}px,${y}px) scale(${k})`; q.style.imageRendering = z >= 3 ? 'pixelated' : ''; } cb.style.clipPath = `inset(0 0 0 ${Math.max(0, (at * r.width - x) / k)}px)`;
  }
  function draw() { if (!D) return; const s = pair(D);
    [ca, cb].forEach((k, i) => { k.width = D.w; k.height = D.h; k.getContext('2d').drawImage(s, 0, i * D.h, D.w, D.h, 0, 0, D.w, D.h); }); place(); }
  const covers = () => { const [, w, h] = span(), ok = (v, half, m, size, full) => { const a = m - size / full / 2, b = m + size / full / 2, e = 3 / full; return v - half >= Math.min(a, b) - e && v + half <= b + e || size >= full - 2; }; return ok(c.x, w / 2, D.x, D.w, D.W) && ok(c.y, h / 2, D.y, D.h, D.H); };
  async function update(wait) {                              // new data when the view leaves the part loaded or a setting changed, else only redrawn (exposure, profile)
    if (!on || cur < 0) return; const p = photos[cur], r = box.getBoundingClientRect(), d = devicePixelRatio, more = z > 1 ? 1.3 : 1, W = cmpWhat();
    const base = [idOf(p), K.neutral(C, wbOf(p)).join(), p.rot, $('#ca').checked, $('#pf').checked, W.up, W.l, W.c, W.b].join('|');
    place(); if (D && D.base === base && covers()) { id++; loadEnd(); return draw(); } if (wait === true && D) return redo();
    const me = ++id, still = () => me === id && on && photos[cur] === p; load(0.2, 'Before / after…');
    try {
      await pairInit(); const q = await compare(p, {cx: c.x, cy: c.y, cw: Math.round(r.width * d / z * more), ch: Math.round(r.height * d / z * more), warped: c.warped, up: W.up, l: W.l, c: W.c, b: W.b}, still, (f, t) => { if (still()) load(f, t); });
      if (!q || !still()) return; D = {...q, base}; { const t = box.querySelector('.lb.b'); t.innerHTML = W.label; t.classList.toggle('x2', !!W.up); } if (c.warped) c = {x: D.x, y: D.y, warped: false}; draw(); if (!covers()) redo();
    } catch (e) { if (me === id) { log('Before / after: ' + e.message, 'bad'); if (!D) close(); } } finally { if (me === id) loadEnd(); }
  }
  function zoom(v, px, py) {                             // the point under the pointer (or the middle) stays where it is
    if (!on || !D) return; const r = box.getBoundingClientRect(), d = devicePixelRatio, X = px === undefined ? 0 : (px - r.left - r.width / 2) * d, Y = px === undefined ? 0 : (py - r.top - r.height / 2) * d;
    v = Math.min(8, Math.max(1, v)); c = {...c, x: c.x + X * (1 / z - 1 / v) / D.W, y: c.y + Y * (1 / z - 1 / v) / D.H}; z = v; place(); redo();
  }
  function open() {
    if (cur < 0 || !L || Lkey !== photos[cur] || view !== 'photo') return; const v = $('#view').getBoundingClientRect(), R = $('#prev').getBoundingClientRect();
    c = {x: Z.fit ? .5 : clamp((v.left + v.width / 2 - R.left) / R.width), y: Z.fit ? .5 : clamp((v.top + v.height / 2 - R.top) / R.height), warped: $('#distort').checked}; z = Z.fit ? 1 : Math.min(8, Math.max(1, Z.r));
    setPicking(false); on = true; D = null; at = .5; for (const q of [ca, cb]) q.width = q.height = 0; box.classList.add('on'); $('#cmpbtn').classList.add('prim'); update();
  }
  function close() { if (!on) return; on = false; id++; D = null; box.classList.remove('on'); $('#cmpbtn').classList.remove('prim'); loadEnd(); applyZ(); }
  const move = (dx, dy) => { if (!D || c.warped) return; const d = devicePixelRatio; c = {...c, x: c.x - dx * d / z / D.W, y: c.y - dy * d / z / D.H}; place(); };
  box.addEventListener('pointerdown', e => { if (e.button) return; e.preventDefault(); box.setPointerCapture(e.pointerId); const bar = e.target.classList.contains('bar'); grab = {bar, x: e.clientX, y: e.clientY}; box.classList.toggle('drag', !bar); });
  box.addEventListener('pointermove', e => { if (!grab) return; if (grab.bar) { const r = box.getBoundingClientRect(); at = clamp((e.clientX - r.left) / r.width); place(); } else { move(e.clientX - grab.x, e.clientY - grab.y); grab.x = e.clientX; grab.y = e.clientY; } });
  const drop = () => { if (!grab) return; const bar = grab.bar; grab = null; box.classList.remove('drag'); if (!bar) update(); };
  box.addEventListener('pointerup', drop); box.addEventListener('pointercancel', drop);
  box.addEventListener('wheel', e => { e.preventDefault(); e.stopPropagation(); if (e.ctrlKey) zoom(z * Math.exp(-e.deltaY * .01), e.clientX, e.clientY); else { move(-e.deltaX, -e.deltaY); redo(); } }, {passive: false});
  new ResizeObserver(() => { if (on) { place(); redo(); } }).observe(box);
  $('#cmpbtn').addEventListener('click', () => on ? close() : open());
  return {open, close, update, zoom, get on() { return on; }, get z() { return z; }};
})();

function stats(p, n, pr) {
  const P = C.projections[pr], {T} = K.sceneFM(C, P, n), chips = (a, d) => '<span class="chips">' + a.map((v, i) => `<span style="color:var(--c${'RGBE'[i]})">${(+v).toFixed(d)}</span>`).join('') + '</span>';
  syncTT(p, n);
  $('#stats').innerHTML = `<div>White balance</div><div>${esc(Array.isArray(wbOf(p)) ? 'custom' : wbOf(p))} ≈ ${T} K <span class="dim">(camera: ${esc(p.meta.wb || 'auto')})</span></div>
    <div>Neutral</div><div>${chips(n, 3)}</div><div>Black level</div><div>${chips(dec.black, 0)}</div>
    <div>Lens</div><div>${p.meta.focal} mm</div><div>DNG camera</div><div class="mono">${esc('Sony ' + P.model)}</div>`;
}
function histogram(im) {
  const c = $('#histo'), dpr = devicePixelRatio || 1, W = c.clientWidth, H = c.clientHeight, d = im.data, N = 128, hs = [new Float32Array(N), new Float32Array(N), new Float32Array(N)];
  let lo = 0, hi = 0, n = 0;
  for (let k = 0; k < d.length; k += 16) { n++; for (let ch = 0; ch < 3; ch++) hs[ch][d[k + ch] >> 1]++; if (d[k] < 2 && d[k + 1] < 2 && d[k + 2] < 2) lo++; if (d[k] > 253 || d[k + 1] > 253 || d[k + 2] > 253) hi++; }
  const mx = Math.max(...hs.flatMap(a => [...a].slice(2, N - 2))) || 1;
  c.width = W * dpr; c.height = H * dpr; const g = c.getContext('2d'); g.scale(dpr, dpr); g.clearRect(0, 0, W, H);
  g.globalCompositeOperation = 'lighter';
  ['rgb(118,34,34)', 'rgb(32,104,34)', 'rgb(34,46,122)'].forEach((col, ch) => { g.fillStyle = col; g.beginPath(); g.moveTo(0, H);
    for (let b = 0; b < N; b++) g.lineTo(b / (N - 1) * W, H - Math.min(1, Math.sqrt(hs[ch][b] / mx)) * (H - 4)); g.lineTo(W, H); g.fill(); });
  g.globalCompositeOperation = 'source-over';
  $('#hl').textContent = `${(100 * lo / n).toFixed(1)}%`; $('#hr').textContent = `${(100 * hi / n).toFixed(1)}%`;
}
// info overlay, like Lightroom's loupe info: I or the Info button cycles off / basic / full
function showInfo() {
  const el = $('#info'), p = photos[cur], ib = $('#infobtn');
  if (ib) { ib.style.color = infoMode ? 'var(--hi)' : ''; }
  if (!p || !infoMode || view !== 'photo') { el.style.display = 'none'; return; }
  const m = p.meta, exp = [m.shutter && m.shutter + ' s', m.f && 'ƒ/' + m.f, m.iso && 'ISO ' + m.iso,
    m.focal && m.focal + ' mm' + (m.focal35 ? ` (${m.focal35} mm eq.)` : ''), m.ec && m.ec !== '0' ? m.ec + ' EV' : ''].filter(Boolean).join('   ');
  el.innerHTML = infoMode === 1
    ? `<div class="t">${esc(p.name)}</div><div class="s">${esc(m.date)}</div><div class="s">${esc(exp)}</div>`
    : `<div class="t">${esc(p.name)}</div><div class="s">${esc(m.make)} ${esc(m.model)} · ${esc(m.size)} · ${(p.file.size / 1e6).toFixed(1)} MB</div><div class="s">${esc(exp)}</div>
       <div class="s">${esc([m.program, m.metering, 'WB ' + (m.wb || 'auto'), m.flash].filter(Boolean).join(' · '))}</div><div class="s">${esc(m.date)}</div>`;
  el.style.display = 'flex';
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
function wantFull() { return !Z.fit && Z.r > 0.55 && !CMP.on; }      // Before / after has its own pixels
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
  if (CMP.on) { if (+z >= 1) return CMP.zoom(+z); CMP.close(); }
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
window.addEventListener('resize', () => { if (!CMP.on) applyZ(); });
// white-balance picker: an explicit tool (button / W); clicks on the photo pick only while it is on
let picking = false;
function setPicking(on) { picking = !!on && cur >= 0; $('#pickbtn').classList.toggle('on', picking); $('#view').classList.toggle('picking', picking); }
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
function rotate(d) { if (cur < 0) return; const p = photos[cur]; p.rot = (p.rot + d + 360) % 360; CMP.close(); renderStrip(); zoom(true); refresh(); }
$('#rotl').addEventListener('click', () => rotate(-90)); $('#rotr').addEventListener('click', () => rotate(90));

// ---------- controls ----------
function seg(id, cb) { $(id).addEventListener($(id).tagName === 'SELECT' ? 'change' : 'click', e => { const b = $(id).tagName === 'SELECT' ? {dataset: {v: $(id).value}} : e.target.closest('button'); if (!b) return; setSeg(id, b.dataset.v); cb(b.dataset.v); }); }
function setSeg(id, v) { if ($(id).tagName === 'SELECT') { $(id).value = v; return; } $(id).querySelectorAll('button').forEach(x => x.classList.toggle('on', x.dataset.v === v)); }
seg('#wbseg', v => { if (v === 'pick' && !(photos[cur] && photos[cur].pick)) { setSeg('#wbseg', wbMode); setPicking(true); return; } setPicking(false); wbMode = v; $('#mark').style.display = 'none'; refresh(); });
seg('#modeseg', v => { mode = v; saveNote(); comboNote(); namePreview(); });
seg('#viewseg', v => setView(v));
function setView(v) { view = v; document.body.classList.toggle('page', v !== 'photo'); if (v === 'photo') requestAnimationFrame(applyZ); setSeg('#viewseg', v); $('#help').style.display = v === 'help' ? 'block' : 'none'; $('#tech').style.display = v === 'tech' ? 'block' : 'none'; if (v === 'tech') drawTech(); $('#view').style.visibility = v === 'photo' ? 'visible' : 'hidden'; showInfo(); }
$('#auto').addEventListener('change', () => { if ($('#auto').checked) $('#autoev').checked = false; refresh(); });
$('#autoev').addEventListener('change', () => { if ($('#autoev').checked) $('#auto').checked = false; refresh(); });
let evT; $('#ev').addEventListener('input', () => { $('#auto').checked = false; $('#autoev').checked = false; clearTimeout(evT); evT = live(120); });
$('#ev').addEventListener('dblclick', () => $('#evreset').click());
['#half', '#distort', '#ca', '#pf'].forEach(s => $(s).addEventListener('input', () => { comboNote(); namePreview(); }));
$('#pf').addEventListener('change', () => live(0));
$('#distort').addEventListener('change', () => live(0));
$('#ca').addEventListener('change', () => live(0));
function comboNote() {  }
function opts(p) {
  const wb = wbOf(p);
  const lk = $('#look').value, lkName = lk === '' ? 'calibrated' : lk === 'lin' ? 'calibrated-linear' : C.looks[+lk].label.toLowerCase().replace(/ /g, '-');
  return {mode, proj: proj(), wb, half: $('#half').checked, distortion: $('#distort').checked, ca: $('#ca').checked,
    defringe: $('#pf').checked, upscale: $('#up').checked, upscaler: decOn() ? D4.NAME : '', denoise: dnAmt()[0], chroma: dnAmt()[1], blotch: blAmt(), date: p.meta.dateExif || '', rotate: p.rot, name: p.name, look: lk,
    tokens: [mode, Array.isArray(wb) ? (p.tt ? p.tt.T + 'K' + (p.tt.tint ? (p.tt.tint > 0 ? '+' : '') + p.tt.tint : '') : 'grey') : wb, lkName,
      $('#distort').checked ? 'distort' : '', $('#ca').checked ? 'ca' : '', $('#pf').checked ? 'defringe' : '',
      dnOn() || (!decOn() && blAmt()) ? nr() : '', decOn() ? 'x2-4ch-' + nr() : $('#up').checked ? 'x2' : ''].filter(Boolean)};
}
const fileName = (p, o = opts(p)) => p.name.replace(/\.srf$/i, '') + '_' + o.tokens.join('_') + '.dng';
function namePreview() { scaleTag(); $('#sel').title = cur >= 0 ? fileName(photos[cur]) : ''; }
document.addEventListener('keydown', e => {
  if (['INPUT', 'SELECT'].includes(e.target.tagName) && e.target.type !== 'checkbox' && e.target.type !== 'range') return;
  if (e.key === 'ArrowRight' || e.key === 'ArrowDown') { e.preventDefault(); show(Math.min(photos.length - 1, cur + 1)); }
  if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') { e.preventDefault(); show(Math.max(0, cur - 1)); }
  if (e.key === ' ' && cur >= 0 && !e.target.closest?.('button, summary, a')) { e.preventDefault(); photos[cur].sel = !photos[cur].sel; renderStrip(); }
  if ((e.metaKey || e.ctrlKey) && e.shiftKey && (e.key === 'c' || e.key === 'C')) { e.preventDefault(); wbCopy(); return; }
  if ((e.metaKey || e.ctrlKey) && e.shiftKey && (e.key === 'v' || e.key === 'V')) { e.preventDefault(); wbPaste(); return; }
  if (e.key === 'w' || e.key === 'W') setPicking(!picking);
  if (e.key === 'Escape' && picking) setPicking(false);
  if (view === 'photo' && (e.key === 'b' || e.key === 'B') && !e.metaKey && !e.ctrlKey) { e.preventDefault(); CMP.on ? CMP.close() : CMP.open(); }
  if (e.key === 'Escape' && CMP.on) CMP.close();
  if (CMP.on && ['+', '=', '-', 'z', 'Z'].includes(e.key)) { e.preventDefault(); CMP.zoom(e.key === '-' ? CMP.z / 1.5 : /z/i.test(e.key) ? (CMP.z > 1 ? 1 : 2) : CMP.z * 1.5); return; }
  if (e.key === 'z' || e.key === 'Z') { if (Z.fit) zoomTo(1); else zoom(true); }
  if (e.key === '+' || e.key === '=') zoomTo(step(1)); if (e.key === '-' || e.key === '_') zoomTo(step(-1));
  if (e.key === 'i' || e.key === 'I') { infoMode = (infoMode + 1) % 3; localStorage.setItem('f828info', infoMode); showInfo(); }
  if (e.key === '[') rotate(-90); if (e.key === ']') rotate(90);
});

// ---------- convert + save ----------
function setDest(v) {
  dest = v; setSeg('#destseg', v); $('#destseg').hidden = $('#subrow').hidden = v === 'download'; const b = $('#destdir'); b.hidden = v !== 'folder';      // a page cannot make folders in Downloads
  if (destDir) { b.lastChild.textContent = destDir.name; b.title = destDir.name + '\nClick to choose another. Browsers only tell a page the folder\'s name'; } saveNote();
}
const plainName = s => s.replace(/[/\\:*?"<>|\x00-\x1f]/g, '').trim().replace(/^\.+|\.+$/g, '').trim().slice(0, 60) || 'DNG';
const subName = () => $('#sub').checked ? plainName($('#subname').value) : '';
{ const s = localStorage.getItem('f828sub'); if (s) { const [on, nm] = JSON.parse(s); $('#sub').checked = on; $('#subname').value = nm; } }
['#sub', '#subname'].forEach(s => $(s).addEventListener('change', async () => { $('#subname').value = plainName($('#subname').value); localStorage.setItem('f828sub', JSON.stringify([$('#sub').checked, $('#subname').value])); saveNote(); await markDone(); renderStrip(); }));
$('#subname').addEventListener('keydown', e => { if (e.key === 'Enter') e.target.blur(); });
if (!PICK) setDest('download');
$('#destseg').addEventListener('click', e => { const b = e.target.closest('button'); if (!b) return; if (b.dataset.v === 'folder' && (dest === 'folder' || !destDir)) chooseDest(); else setDest(b.dataset.v); });      // a click on the active one asks again
$('#destdir').addEventListener('click', () => chooseDest());
async function chooseDest() {      // -> true when one was chosen
  try { destDir = await window.showDirectoryPicker({mode: 'readwrite', id: 'f828-dngs'}); } catch (e) { if (e.name !== 'AbortError') log('Could not open the folder: ' + e.message, 'bad'); return false; }
  setDest('folder'); await markDone(); renderStrip(); return true;
}
const got = new Set();             // downloads of this session: name + white balance + rotation (a page cannot look into Downloads)
// Never an existing file: made with the same settings -> null (skip), else the first free name with a number
async function freeName(dir, name, n, rot, date, upscaler) {
  for (let i = 1; ; i++) {
    const nm = i > 1 ? name.replace(/\.dng$/, `-${i}.dng`) : name; let h;
    try { h = await dir.getFileHandle(nm); } catch (e) { if (e.name === 'NotFoundError') return nm; throw e; }
    if (K.sameSettings(await (await h.getFile()).slice(0, 4 << 20).arrayBuffer(), n, rot, date, upscaler)) return null;
  }
}
async function convertOne(p, o, disk, root, say) {     // o: the options when Save was pressed; disk: into the folder root, else a download; say(fraction, what) -> 'ok' | 'exists'
  const n0 = K.neutral(C, o.wb); let name = fileName(p, o); const id = [name, n0.join(), o.rotate, p.file.lastModified].join('|');
  if (disk && !root) throw new Error('choose a folder first');
  let to = root; if (disk && subName()) to = await root.getDirectoryHandle(subName()).catch(e => { if (e.name === 'NotFoundError') return null; throw e; });      // made when there is something to save
  if (disk) { const nm = !to ? name : await freeName(to, name, n0, o.rotate, o.date, o.upscaler); if (!nm) { p.done = true; log(`${p.name}: already saved with these settings`); return 'exists'; } name = nm; }
  else if (got.has(id)) { log(`${p.name}: already downloaded with these settings, skipped`); return 'exists'; }
  say(0.05, 'reading the raw'); await tick();
  const d = p === Lkey ? dec : Object.assign(decode(await p.file.arrayBuffer()), {focal: p.meta.focal});
  const n = n0, pj = C.projections[o.proj], four = !!o.upscaler, neural = !four && Math.max(o.denoise, o.chroma) > 0, t = performance.now(); say(0.3, neural ? 'preparing the denoise' : 'converting'); await tick();
  const whole = async () => o.half ? K.load4(d, true, o.ca ? C : null) : p === Lkey && Lfull && Lca === !!(o.ca && d.focal) ? Lfull : await P.full(d, o.ca);
  if (neural) {
    o.L = K.emeraldDN(C, await whole(), o.proj, n, o.half);
    const {cam, M, a} = camOf(o.L, o.proj, n);
    const dd = blend(cam, await DN.denoise(cam, o.L.w, o.L.h, M, 1, (k, m) => say(0.3 + (o.upscale ? 0.1 : 0.5) * k / m, `denoising ${k} of ${m}`)), o.denoise, o.chroma);
    for (let i = 0; i < dd.length; i++) dd[i] *= a[i % 3]; o.out3 = dd; await tick();
  }
  const at = neural ? 0.8 : 0.35; let r;
  if (o.upscale || o.blotch > 0) {      // the DNG's 3 channels as a whole: fringing, then blotches (the 4-channel decoder has its own)
    const S = K.setup(C, o), a = S.asn, Lw = o.L || await whole(), h = four ? Lw.h & ~1 : Lw.h, w = four ? Lw.w & ~1 : Lw.w; let x = o.out3 || K.project3(C, Lw, o.proj); o.L = null;
    if (w < Lw.w) { const y = new Float32Array(w * h * 3); for (let i = 0; i < h; i++) y.set(x.subarray(i * Lw.w * 3, (i * Lw.w + w) * 3), i * w * 3); x = y; }      // the decoder works on whole 2x2 cells
    let fr = four && o.defringe ? new Float32Array(x) : null;
    for (let i = 0; i < x.length; i++) x[i] /= a[i % 3];
    if (o.defringe) await P.defringe(x, w, h, o.half, f => say(0.35 + 0.1 * f, 'removing purple fringing'));
    if (o.blotch > 0 && !four) { say(0.45, 'cleaning colour blotches'); await reduce(x, w, h, o.half, n, pj, o.blotch, isoOf(p), P.blur); }
    for (let i = 0; i < x.length; i++) x[i] *= a[i % 3]; o.out3 = x; o.clean = true;
    if (o.upscale) {
      o.out3 = null; const W = 2 * w, H = 2 * h, st = Math.max(1, Math.floor(W / 256)), tl = []; let neg = 0, u;      // tl: the small preview inside the DNG
      for (let y = 0; y < H; y += st) for (let i = 0; i < W; i += st) for (let k = 0; k < 3; k++) tl.push(Math.max(0, x[((y >> 1) * w + (i >> 1)) * 3 + k] / a[k]));
      for (let i = 0; i < x.length; i += 3) if (x[i] < 0 || x[i + 1] < 0 || x[i + 2] < 0) neg += 4;
      if (four) {                                        // from the raw itself; what the fringing step changed is carried over
        const wb = pj.P.map(q => q.reduce((s, v, k) => s + v * n[k] / pj.n_ref[k], 0)); if (fr) for (let i = 0; i < x.length; i++) { const was = fr[i]; fr[i] = x[i] - was; x[i] = was; } for (let i = 0; i < x.length; i++) x[i] /= wb[i % 3];
        const bayer = o.mode === 'bayer', v = await D4.decode(d, x, {w, h}, n, pj, {luma: o.denoise, chroma: o.chroma, blotch: o.blotch, iso: isoOf(p), bayer, blur: P.blur, progress: (k, m) => say(0.45 + 0.45 * k / m, `upscaling ${k} of ${m}`)});
        u = new Uint16Array(v.length); const more = fr && D4.doubler(fr, w, h), row = new Float32Array(3 * W);
        for (let y = 0, i = 0; y < H; y++) { if (more) more(y, row); for (let X = 0; X < W; X++) for (let c = bayer ? (y & 1) === (X & 1) ? 1 : y & 1 ? 2 : 0 : 0, e = bayer ? c + 1 : 3; c < e; c++, i++) u[i] = Math.round(Math.min(1, Math.max(0, (v[i] * wb[c] + row[3 * X + c]) / pj.peak)) * 65535); }
      } else u = await DN.upscale(x, w, h, o.mode === 'bayer', pj.peak, (k, m) => say(0.45 + 0.5 * k / m, `upscaling ${k} of ${m}`));
      r = K.finish(C, d, o, S, {q: u, tl: Float32Array.from(tl), neg, w: W, h: H});
    }
  }
  if (!r) r = await P.convert(d, o, f => say(at + (0.85 - at) * f, 'removing purple fringing'));
  say(o.upscale ? 0.96 : 0.85, 'writing the file'); await tick();
  if (disk) { if (!to) to = await root.getDirectoryHandle(subName(), {create: true}); const fh = await to.getFileHandle(name, {create: true}); try { const w = await fh.createWritable(); await w.write(r.blob); await w.close(); } catch (e) { await to.removeEntry(name).catch(() => {}); throw e; } }
  else { const a = document.createElement('a'); a.href = URL.createObjectURL(r.blob); a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 60000); got.add(id); }
  p.done = true; log(`Saved ${name} (${((performance.now() - t) / 1000).toFixed(1)} s)`, 'ok'); return 'ok';
}
$('#sel').addEventListener('click', async () => {
  if (converting) return; if (dest === 'beside' && photos.some(p => p.sel && !p.dir) && !await chooseDest()) return;      // raws opened with Files: no folder known
  const disk = dest !== 'download', rootOf = dest === 'folder' ? (d => () => d)(destDir) : p => p.dir, jobs = photos.filter(p => p.sel).map(p => [p, opts(p)]), N = jobs.length, errs = []; if (!N || converting) return;
  converting = true; stopSaving = false; renderStrip(); let ok = 0, old = 0, k = 0;
  try {
    if (disk) for (const d of new Set(jobs.map(([p]) => rootOf(p)).filter(Boolean)))
      if (await d.requestPermission({mode: 'readwrite'}) !== 'granted') { errs.push(`${d.name}: the browser was not allowed to save there`); log(errs[0], 'bad'); return; }
    for (const [p, o] of jobs) {
      if (stopSaving) break; k++; const say = (f, what) => cardSaving(k, N, p.name, f, what); say(0, 'starting');
      try { await convertOne(p, o, disk, rootOf(p), say) === 'ok' ? ok++ : old++; } catch (e) { errs.push(`${p.name}: ${e.message}`); log(`${p.name}: not saved, ${e.message}`, 'bad'); }
      renderStrip();
    }
  } finally {
    converting = false; renderStrip(); const dirs = [...new Set(jobs.map(([p]) => rootOf(p) && rootOf(p).name + (subName() ? ' / ' + subName() : '')).filter(Boolean))];
    cardDone({ok, old, errs, left: errs.length && !k ? 0 : N - ok - old - errs.length, where: disk ? dirs.length > 1 ? dirs.length + ' folders' : dirs[0] : 'Downloads folder', verb: disk ? 'saved' : 'sent to Downloads'});
  }
});
function log(s, cls) { if (!converting) toast(s, cls); const ph = $('#log .dim'); if (ph) ph.remove(); const d = document.createElement('div'); if (cls) d.className = cls; d.textContent = s; $('#log').prepend(d); }


// ---------- Tech view (ported from gui/index.html; data: tech.json from scripts/export_web.py) ----------
let tech = null;
async function drawTech() { if (!tech) { tech = await (await fetch('tech.json?v=68')).json(); F828Pages.tech($('#tech'), tech); } else $('#tech').redraw?.(); }
window.addEventListener('resize', () => view === 'tech' && drawTech());

// ---------- start ----------
(async () => {
  C = await (await fetch('calib.json?v=68')).json(); P.init(C);
  (C.looks || []).forEach((l, i) => $('#look').add(new Option(l.label, i)));
  $('#look').add(new Option('Adobe Standard: load yours…', 'load'));
  { const i = (C.looks || []).findIndex(l => /^Real/.test(l.label)); if (i >= 0) $('#look').value = String(i); }   // default look: Real SOOC
  const saveDCP = o => {                                 // a profile (an option of the menu) as a .dcp file
    const v = o.value, nm = o.textContent, sel = v === '' || v === 'lin' ? v : +v;
    if (C.looks[sel]?.user) { log(`${nm} is not ours to share. Pick another profile`, 'bad'); return; }
    const a = document.createElement('a'), name = `Sony DSC-F828 3ch - ${nm}.dcp`; a.href = URL.createObjectURL(K.makeDCP(C, sel)); a.download = name; a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 60000); log(`Downloaded ${name}`, 'ok'); };
  $('#dcpdl').addEventListener('click', () => saveDCP($('#look').selectedOptions[0]));
  F828Pages.help($('#help'), {web: true, dcp: nm => saveDCP([...$('#look').options].find(o => o.textContent === nm))});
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

// reset buttons: preview exposure, denoise
const fire = (s, t) => $(s).dispatchEvent(new Event(t));
$('#evreset').addEventListener('click', () => { $('#ev').value = 0; $('#auto').checked = false; $('#autoev').checked = true; fire('#autoev', 'change'); });   // back to the default: Auto
$('#dnreset').addEventListener('click', () => { AMTS.forEach(slReset); $('#dn').checked = false; fire('#dn', 'change'); });

// ---------- Temp / Tint (Lightroom-style), typed values, double-click resets, copy / paste white balance ----------
const M0 = 500, M1 = 1e6 / 12000;                                  // the Temp slider is even in mired, like Lightroom's feel
const tempToS = T => Math.round((M0 - 1e6 / T) / (M0 - M1) * 1000), sToTemp = s => Math.round(1e6 / (M0 - s / 1000 * (M0 - M1)) / 10) * 10;
let ttKey = '';
function syncTT(p, n) {                                            // sliders follow the white balance in use
  const t = (wbMode === 'pick' && p.tt) || (() => { const k = n.join(); if (k !== ttKey) { ttKey = k; syncTT.v = K.ttOf(C, n); } return syncTT.v; })();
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
document.querySelectorAll('.num').forEach(el => el.addEventListener('keydown', e => { if (e.key === 'Enter') { el.blur(); } }));
// double-click a slider's name to reset it (Lightroom)
document.querySelectorAll('.slider > span').forEach(sp => sp.addEventListener('dblclick', () => {
  const id = sp.parentElement.querySelector('input[type=range]').id;
  if (id === 'ev') $('#evreset').click(); else if (AMTS.includes(id)) slReset(id); else wbReset();
}));
['#temp', '#tint'].forEach(s => $(s).addEventListener('dblclick', wbReset));
