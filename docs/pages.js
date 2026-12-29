// The Help and Tech pages, shared by the desktop app (gui/) and the online one (web/). A plain script: window.F828Pages
window.F828Pages = (() => {
const esc = s => String(s).replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c])), ic = n => `<svg class="i"><use href="#i-${n}"/></svg>`;
const REPO = 'https://github.com/alchemy-color/f828-rgbe', COL = {R: '#e0564a', G: '#5cc45c', B: '#4f86e8', E: '#2fc6b0'}, NAME = {R: 'Red', G: 'Green', B: 'Blue', E: 'Emerald'};

// ---------------------------------------------------------------- Help
const cells = (p, n, on = 'RGBE', abc = false) => `<span class="mosaic${abc ? ' abc' : ''}" style="--n:${n}">${Array.from({length: n * n}, (_, i) => { const y = Math.floor(i / n), x = i % n; const c = p[(y % 2) * 2 + x % 2]; return `<i style="background:${on.includes(c) ? COL[c] : 'rgba(255,255,255,.07)'}">${abc ? c : ''}</i>`; }).join('')}</span>`;
const planes = '<span class="planes"><i style="background:#e0564a"></i><i style="background:#5cc45c"></i><i style="background:#4f86e8"></i></span>';
const svg = (t, s) => `<svg viewBox="0 0 120 64" role="img" aria-label="${t}">${s}</svg>`;
const grid = f => { let d = ''; for (let k = 0; k <= 4; k++) { const line = (h, o) => { let s = ''; for (let i = 0; i <= 12; i++) { const a = i / 6 - 1, b = k / 2 - 1, m = 1 - f * (a * a + b * b); s += (i ? 'L' : 'M') + ((h ? a : b) * 24 * m + o).toFixed(1) + ' ' + ((h ? b : a) * 24 * m + 32).toFixed(1); } return s; }; d += line(1, 28 + 0) + line(0, 28 + 0); } return d; };
const arrow = '<path d="M56 32h8m-3-3 3 3-3 3" stroke="#77777e" fill="none" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>';
const FIX = {
  sh: svg('A soft edge before, a crisp one after', `<defs><linearGradient id="soft"><stop offset=".3" stop-color="#33454f"/><stop offset=".7" stop-color="#98989f"/></linearGradient></defs><rect x="4" y="8" width="48" height="48" rx="5" fill="url(#soft)"/>${arrow}<rect x="68" y="8" width="48" height="48" rx="5" fill="#33454f"/><path d="M92 8h19a5 5 0 0 1 5 5v38a5 5 0 0 1-5 5H92z" fill="#53dcc5"/>`),
  up: svg('A coarse edge before, a fine one after', `<rect x="4" y="8" width="48" height="48" rx="5" fill="#33454f"/>${Array.from({length: 6}, (_, i) => `<rect x="${4 + i * 8}" y="${48 - i * 8}" width="8" height="${8 + i * 8}" fill="#98989f"/>`).join('')}${arrow}<g transform="translate(64 0)"><rect x="4" y="8" width="48" height="48" rx="5" fill="#33454f"/>${Array.from({length: 24}, (_, i) => `<rect x="${4 + i * 2}" y="${54 - i * 2}" width="2" height="${2 + i * 2}" fill="#53dcc5"/>`).join('')}</g>`),
  ca: svg('Colour edges before and after', `<g style="mix-blend-mode:screen"><circle cx="26" cy="32" r="16" fill="#e0564a"/><circle cx="29" cy="32" r="16" fill="#5cc45c" style="mix-blend-mode:screen"/><circle cx="32" cy="32" r="16" fill="#4f86e8" style="mix-blend-mode:screen"/></g>${arrow}<circle cx="91" cy="32" r="16" fill="#e9e9ea"/>`),
  pf: svg('Purple halo before and after', `<rect x="4" y="8" width="48" height="48" rx="5" fill="#e9e9ea"/><path d="M15 56 30 8M36 56 30 30" stroke="#9a63ee" stroke-width="9" opacity=".65"/><path d="M15 56 30 8M36 56 30 30" stroke="#232326" stroke-width="4"/>${arrow}<rect x="68" y="8" width="48" height="48" rx="5" fill="#e9e9ea"/><path d="M79 56 94 8M100 56 94 30" stroke="#232326" stroke-width="4"/>`),
  dist: svg('Curved grid before, straight after', `<path d="${grid(.13)}" stroke="#98989f" fill="none" stroke-width="1.3"/>${arrow}<g transform="translate(64 0)"><path d="${grid(0)}" stroke="#53dcc5" fill="none" stroke-width="1.3"/></g>`),
  dn: svg('Noise before and after', `<rect x="4" y="8" width="48" height="48" rx="5" fill="#4b6f8f"/>${Array.from({length: 150}, (_, i) => `<rect x="${4 + Math.floor((Math.sin(i * 12.99) * 43758.5 % 1 + 1) % 1 * 24) * 2}" y="${8 + Math.floor((Math.sin(i * 78.23) * 23421.6 % 1 + 1) % 1 * 24) * 2}" width="2" height="2" fill="${['#e9e9ea', '#1b1b1d', '#e0564a', '#5cc45c'][i % 4]}" opacity=".45"/>`).join('')}${arrow}<rect x="68" y="8" width="48" height="48" rx="5" fill="#4b6f8f"/>`)};
const PROF = [['Real SOOC', 'real', "The camera's own JPEG, Real mode"], ['Standard SOOC', 'standard', "The camera's own JPEG, Standard mode"], ['Calibrated', 'calibrated', 'Measured colour, normal contrast'], ['Calibrated linear', 'linear', 'Measured colour, flat, for grading']];

function help(el, {web, base = '', dcp}) {
  const keys = [['← →', 'Browse'], ['Space', 'Select'], ['Shift-click', 'Select a range'], ['Z', 'Fit or 100 %'], ['+ −', 'Zoom'], ['W', 'Pick white balance'], ['[ ]', 'Rotate'], ['B', 'Before / after'], ['I', 'Photo info'], ['Double-click', 'Reset a slider']];
  el.innerHTML = `
  <section class="hero"><h1>Four colours in, three out</h1>
    <p>The F828's sensor sees red, green, blue and <b class="em">emerald</b>. Most apps only understand three.</p>
    <div class="flow"><div>${cells('ERBG', 4, 'RGBE', true)}<b>.SRF raw</b><span>4 colours: R G B E</span></div>${ic('go')}<div>${planes}<b>Mixed and calibrated</b><span>for this camera</span></div>${ic('go')}<div>${cells('GRBG', 3, 'RGB', true)}<b>.DNG</b><span>3 colours: standard RGB Bayer</span></div></div></section>

  <div class="steps">
    <div>${ic('folder')}<b>1. Open</b><p>${web ? 'Drop raws or folders on the page at any time, or open a folder.' : 'Drop raws or folders on the window, or add a folder with +.'}</p></div>
    <div>${ic('sliders')}<b>2. Adjust</b><p>White balance, profile and lens fixes go into the DNG.</p></div>
    <div>${ic('dl')}<b>3. Save</b><p>Select photos and save. Raws are never changed.</p></div></div>

  <h2>Profiles</h2>
  <p>The look your photo opens with in Camera Raw and Lightroom. The one you choose is built into the DNG.</p>
  <div class="profs">${PROF.map(([n, f, t]) => `<figure><img src="${base}help/${f}.jpg" alt="${n} example" loading="lazy"><figcaption><b>${n}</b><span>${t}</span><button class="btn" data-dcp="${n}" title="Download ${n} as a .dcp file">${ic('dl')}DCP</button></figcaption></figure>`).join('')}</div>

  <div class="callout">${ic('dl')}<div><h3>Download them as DCP files</h3>
    <p>With the files installed, you can switch between all four in Camera Raw or Lightroom after converting. Use the buttons above, or the one next to <b>Profile</b>.</p>
    <ol><li>Download the profiles${web ? '' : ', or choose <b>⋯ › Install in Camera Raw</b> and skip to step 3'}.</li>
    <li>Put them in Camera Raw's profile folder:<code>Mac&ensp;~/Library/Application Support/Adobe/CameraRaw/CameraProfiles</code><code>Windows&ensp;%APPDATA%\\Adobe\\CameraRaw\\CameraProfiles</code></li>
    <li>Restart Lightroom or Photoshop.</li></ol>
    <p class="dim">They work on DNGs made here, not on the original SRF files.</p></div></div>

  <h2>Fixes</h2>
  <div class="tiles">
    <div>${FIX.ca}<b>Chromatic aberration</b><p>Lines the colours up again. Works in every app.</p></div>
    <div>${FIX.pf}<b>Purple fringing</b><p>Removes violet halos next to bright areas. Works in every app.</p></div>
    <div>${FIX.dist}<b>Distortion</b><p>Straightens lines. Camera Raw and Lightroom apply it.</p></div>
    <div>${FIX.dn}<b>Denoise</b><p><b>Luma</b> for grain, <b>Chroma</b> for colour noise, <b>Blotches</b> for large colour patches. Leave it off to use Lightroom's own. Each size has its own settings. See it in <b>Before / after</b>.</p></div>
    <div>${FIX.up}<b>Size 2×</b><p>32 MP instead of 8, by a network made for the F828 that denoises too. The preview is 1×: see 2× in <b>Before / after</b>.</p></div>
    <div>${FIX.sh}<b>Sharpen</b><p>Crisper edges and texture. 1× is made at 2× and shrunk, for finer detail. See it in <b>Before / after</b>. From 50 up, Camera Raw adds almost none of its own.</p></div></div>

  <h2>Black and white</h2>
  <p><b>B&amp;W</b> at the top of the panel saves a true black and white DNG: one 16-bit channel, no colour. <b>Lens filter</b> takes the place of white balance: like glass in front of the lens, red darkens blue skies, green brightens leaves, and greys stay as they are. It starts with no denoise, so the grain stays.</p>

  <h2>Bayer or Linear</h2>
  <div class="tiles two"><div class="side">${cells('GRBG', 4)}<div><b>Bayer</b><p>Opens nearly everywhere, Resolve included. About 16 MB.</p></div></div>
    <div class="side">${planes}<div><b>Linear</b><p>Already demosaiced, for Camera Raw and Lightroom. About 49 MB.</p></div></div></div>
  <div class="card tight"><table class="t left"><tr><th>App</th><th>Save as</th><th>Profile look</th><th>Distortion fix</th></tr>
    <tr><td>Camera Raw, Lightroom</td><td>Bayer or Linear</td><td class="yes">${ic('check')}Yes</td><td class="yes">${ic('check')}Yes</td></tr>
    <tr><td>DaVinci Resolve</td><td>Bayer</td><td>Colour only, no look</td><td>Not tested</td></tr>
    <tr><td>darktable</td><td>Bayer</td><td>Colour only, no look</td><td>Not tested</td></tr></table></div>
  <p class="dim">In Resolve, set white balance to <b>As Shot</b>.</p>

  <h2>File names</h2>
  <div class="fname">${[['DSC01867', 'photo'], ['bayer', 'output'], ['daylight', 'white balance'], ['real-sooc', 'profile'], ['distort_ca', 'lens fixes'], ['.dng', '&nbsp;']].map(([a, b]) => `<span><b>${a}</b><i>${b}</i></span>`).join('')}</div>
  <p>Existing files are never overwritten. Saving again with the same settings is skipped; a different version gets a new name.</p>
${web ? `
  <h2>Online</h2>
  <div class="tiles two"><div><b>Private</b><p>Photos are converted on your computer and never uploaded. The sample photo comes from GitHub, and denoise and upscale load their library from jsDelivr.</p></div>
    <div><b>Saving to a folder</b><p><b>Next to raw</b> needs raws opened with <b>Folder</b>; <b>Folder…</b> lets you choose any. Both need Chrome or Edge; other browsers download the DNGs. Chrome refuses Downloads itself, your home folder and iCloud Drive; a subfolder of Downloads works. <b>Subfolder</b>, under Output, keeps the DNGs in a folder of their own.</p></div>
    <div><b>Adobe Standard</b><p>Adobe's profile can't be included. Choose <b>Adobe Standard: load yours</b> and pick <b>Sony DSC-F828 Adobe Standard.dcp</b> from Camera Raw's own profiles.</p></div>
    <div><b>Desktop app</b><p>There is also a version for Mac, Windows and Linux. <a href="${REPO}#quick-start" target="_blank" rel="noopener">How to set it up</a></p></div></div>` : ''}
  <h2>Keys</h2>
  <div class="keys">${keys.map(([k, t]) => `<div><span>${k.split(' ').map(x => `<kbd>${x}</kbd>`).join(' ')}</span>${t}</div>`).join('')}</div>`;
  el.querySelectorAll('[data-dcp]').forEach(b => b.addEventListener('click', () => dcp(b.dataset.dcp)));
}

// ---------------------------------------------------------------- Tech
const legend = items => '<div class="legend">' + items.map(([c, t, dash]) => `<span><i style="background:${dash ? `repeating-linear-gradient(90deg,${c} 0 4px,transparent 4px 7px)` : c}"></i>${t}</span>`).join('') + '</div>';
const more = (t, s = 'More') => `<details class="more"><summary>${s}</summary><p class="note">${t}</p></details>`;
// line chart with a crosshair readout. series: {x, y, c, n: name in the readout (none = not listed), dash, w}
function plot(canvas, series, o = {}) {
  const dpr = devicePixelRatio || 1, W = canvas.clientWidth, H = o.h || 230; if (!W) return;
  canvas.width = W * dpr; canvas.height = H * dpr; canvas.style.height = H + 'px';
  const g = canvas.getContext('2d'); g.scale(dpr, dpr); const p = {l: 38, r: 10, t: 8, b: 24}, all = series.flatMap(s => s.y);
  const x0 = o.x0 ?? 380, x1 = o.x1 ?? 730, y0 = o.y0 ?? Math.min(0, ...all), y1 = o.y1 ?? Math.max(...all) * 1.05, xs = o.xstep || 50, ys = o.ystep || .2, dec = o.dec ?? 1;
  const X = x => p.l + (x - x0) / (x1 - x0) * (W - p.l - p.r), Y = y => H - p.b - (y - y0) / (y1 - y0) * (H - p.t - p.b);
  g.font = '10.5px -apple-system, "Segoe UI", sans-serif'; g.lineWidth = 1; g.fillStyle = '#98989f'; g.strokeStyle = '#2a2a2d';
  for (let x = Math.ceil(x0 / xs) * xs; x <= x1 + 1e-9; x += xs) { g.textAlign = o.xf && x > x1 - 1e-9 ? 'right' : 'center'; g.fillText(o.xf ? o.xf(x) : x, X(x), H - 7); }
  g.textAlign = 'right'; for (let y = Math.ceil(y0 / ys - 1e-9) * ys; y <= y1 + 1e-9; y += ys) { g.strokeStyle = Math.abs(y) < 1e-9 ? '#55555c' : '#2a2a2d'; g.beginPath(); g.moveTo(p.l, Y(y)); g.lineTo(W - p.r, Y(y)); g.stroke(); g.fillText((Math.abs(y) < 1e-9 ? 0 : y).toFixed(dec), p.l - 7, Y(y) + 3.5); }
  if (o.band) { g.fillStyle = 'rgba(47,198,176,.09)'; g.fillRect(X(o.band[0]), p.t, X(o.band[1]) - X(o.band[0]), H - p.t - p.b); }
  g.lineJoin = 'round'; for (const s of series) { g.strokeStyle = s.c; g.lineWidth = s.w || 2; g.setLineDash(s.dash || []); g.beginPath(); s.y.forEach((v, i) => i ? g.lineTo(X(s.x[i]), Y(v)) : g.moveTo(X(s.x[i]), Y(v))); g.stroke(); } g.setLineDash([]);
  const box = canvas.parentElement; let tip = box.querySelector('.tip'), cross = box.querySelector('.cross'); if (!tip) { box.insertAdjacentHTML('beforeend', '<div class="cross"></div><div class="tip"></div>'); tip = box.querySelector('.tip'); cross = box.querySelector('.cross'); }
  canvas.onmousemove = e => { const m = e.offsetX, ref = series.find(s => s.n).x; let i = 0; ref.forEach((v, k) => { if (Math.abs(X(v) - m) < Math.abs(X(ref[i]) - m)) i = k; });
    tip.innerHTML = `<b>${o.head ? o.head(ref[i]) : ref[i] + ' nm'}</b>` + series.filter(s => s.n).map(s => `<div><i style="background:${s.c}"></i>${s.n}<span>${s.y[i].toFixed(o.tdec ?? 2)}</span></div>`).join('');
    const x = canvas.offsetLeft + X(ref[i]); cross.style.cssText = `display:block;left:${x}px;top:${canvas.offsetTop + p.t}px;height:${H - p.t - p.b}px`; tip.style.display = 'block'; tip.style.left = (X(ref[i]) > W / 2 ? x - tip.offsetWidth - 12 : x + 12) + 'px'; tip.style.top = canvas.offsetTop + 14 + 'px'; };
  canvas.onmouseleave = () => { tip.style.display = cross.style.display = 'none'; };
}
// a table whose cells are also bars. rows: [label, [values]]; low: the lowest of a row is the best; fmt(v, row, col)
function bars(cols, rows, {low = true, max, fmt = v => v.toFixed(2), first = '', best = true, card = true} = {}) {
  const mx = max || Math.max(...rows.flatMap(r => r[1]));
  return `<div class="${card ? 'card tight' : ''}"><table class="t bars"><tr><th>${first}</th>${cols.map(c => `<th>${c}</th>`).join('')}</tr>${rows.map(([n, v]) => { const b = low ? Math.min(...v) : Math.max(...v);
    return `<tr><td>${n}</td>${v.map((x, i) => `<td${best && x === b ? ' class="top"' : ''}><div><i style="width:${(100 * x / mx).toFixed(1)}%"></i></div><span>${fmt(x, n, i)}</span></td>`).join('')}</tr>`; }).join('')}</table></div>`;
}
function matrix(m, rows, cols, tint) {
  const mx = Math.max(...m.flat().map(Math.abs));
  return `<table class="t"><tr><th></th>${cols.map(c => `<th>${c}</th>`).join('')}</tr>${m.map((r, i) => `<tr><td>${rows[i]}</td>${r.map(v => `<td${tint ? ` style="background:rgba(${v >= 0 ? '63,181,138' : '217,83,79'},${(Math.min(1, Math.abs(v) / mx) * .5).toFixed(2)})"` : ''}>${v < 0 ? '−' : ''}${Math.abs(v).toFixed(3)}</td>`).join('')}</tr>`).join('')}</table>`;
}
// what each sensor colour adds to (right) or takes from (left) a DNG channel
function mix(share) {
  const ch = 'RGBE', neg = Math.max(...share.map(r => r.reduce((a, v) => a - Math.min(0, v), 0))), pos = Math.max(...share.map(r => r.reduce((a, v) => a + Math.max(0, v), 0))), W = neg + pos, z = 100 * neg / W;
  const seg = (v, c, side) => { const q = Math.round(100 * Math.abs(v)), w = 100 * Math.abs(v) / side; return `<i style="width:${w.toFixed(2)}%;background:${COL[c]}" title="${NAME[c]} ${v < 0 ? '−' : '+'}${q} %">${q > 6 ? `<span>${v < 0 ? '−' : ''}${q}</span>` : ''}</i>`; };
  return `<div class="mix">${share.map((r, k) => `<b>DNG ${['red', 'green', 'blue'][k]}</b><div><div class="n" style="width:${z}%">${[...ch].map((c, j) => r[j] < 0 ? seg(r[j], c, neg) : '').join('')}</div><div class="p" style="width:${100 - z}%">${[...ch].map((c, j) => r[j] > 0 ? seg(r[j], c, pos) : '').join('')}</div><u style="left:${z}%"></u></div>`).join('')}</div>`;
}

function tech(el, d) {
  const s = d.ssf; if (!s) { el.innerHTML = '<p class="note">No sensitivity data yet: run scripts/ssf_estimate.py.</p>'; return; }
  const ch = ['R', 'G', 'B', 'E'], pj = d.projections.adobe, lr = s['luther_residual_%'], sim = s.simulation, V = ['4 channels (R,G,B,E)', 'R,G,B only (E dropped)', 'DNG 3ch, optimised projection', 'DNG 3ch, Adobe projection'];
  const cn = Object.keys(d.charts?.[0] || {}), pick = r => [cn.find(k => /RGBE/.test(k) && /Fitted/.test(k)), cn.find(k => /R,G,B only/.test(k)), cn.find(k => /^Adobe/.test(k))].map(k => r[k].mean);
  const step = (i, a, b) => `<div>${ic(i)}<b>${a}</b><span>${b}</span></div>`;
  el.innerHTML = `
  <h1>Under the hood</h1>
  <div class="pipe">${step('grid', 'Read', '4 colour planes, true black')}${step('target', 'Align', 'CA fixed per colour')}${step('mix', 'Mix', '4 colours to 3')}${step('spark', 'Clean', 'denoise, fringing, 2× (optional)')}${step('dl', 'Write', 'DNG with white balance, matrices and profile as tags')}</div>
  <div class="stats"><div><b>8 MP</b><span>Sony ICX456, 2/3″, 14-bit</span></div><div><b>10.2 EV</b><span>raw dynamic range, ISO 64</span></div><div><b>+0.95 EV</b><span>more highlights than the SRF in Camera Raw, daylight</span></div><div><b>1.5–2.7</b><span>ΔE00 on the charts, Calibrated profile</span></div><div><b>0.12 px</b><span>most CA left after correction</span></div></div>

  <h2>The sensor</h2>
  <div class="cards">
    <div class="card"><h3>What each colour sees</h3><div class="plot"><canvas id="c1"></canvas></div>
      ${legend([...ch.map(c => [COL[c], NAME[c]]), ...(d.measured ? [['#98989f', 'measured, Lelong 2008', 1]] : [])])}
      ${more(`Solid: estimated from ${s.n_patches} chart patches under one measured daylight, not a monochromator measurement. Peaks: ${ch.map(c => `${NAME[c].toLowerCase()} ${s.peaks_nm[c]} nm`).join(', ')}. UV cut about ${s.envelope_nm.uv_cut} nm, IR cut about ${s.envelope_nm.ir_cut} nm. Fit error ${Math.min(...ch.map(c => s.fit[c]['fit_rel_rms_%']))}–${Math.max(...ch.map(c => s.fit[c]['fit_rel_rms_%']))} %. Dashed: Lelong et al. 2008 (Sensors 8:3557), traced and scaled to the estimate. Shaded: the emerald peak range in Sony's patents.`)}</div>
    <div class="card"><h3>What the DNG's channels see</h3><div class="plot"><canvas id="c2"></canvas></div>
      ${legend([[COL.R, 'DNG red'], [COL.G, 'DNG green'], [COL.B, 'DNG blue'], ['#55555c', 'the sensor']])}</div>
    ${d.share ? `<div class="card"><h3>Where each DNG channel comes from</h3>${mix(d.share)}${legend(ch.map(c => [COL[c], NAME[c]]))}
      ${more('Percent of each channel\'s response. Left of the line is subtracted: emerald cancels red\'s small blue-green response, and adds to green and blue. It is the same mix Camera Raw uses for the SRF.')}</div>` : ''}
    <div class="card"><h3>The mix as numbers</h3>${matrix(pj.P, ['DNG red', 'DNG green', 'DNG blue'], ['R', 'G', 'B', 'E'], true)}
      <details class="more"><summary>DNG colour matrix</summary>${matrix(pj.M, ['X', 'Y', 'Z'], ['red', 'green', 'blue'])}<p class="note">DNG channels to XYZ (D50). Together with the mix it equals Adobe's own 4-colour matrix. Noise gain ${pj.noise_gain}.</p></details></div>
  </div>

  <h2>Four colours to three, and the detail</h2>
  <p class="lead">Emerald sits where other cameras have their second green. Read as one, the two carry the fine detail.</p>
  <div class="tiles three"><div class="side">${cells('ERBG', 4)}<div><b>Alone</b><p>Each colour has a quarter of the pixels. Filled in one by one, 56–59 % of the finest detail is left.</p></div></div>
    <div class="side">${cells('ERBG', 4, 'GE')}<div><b>Together</b><p>Emerald, minus its slow colour offset, fills in for green: half of the pixels, 99–102 %.</p></div></div>
    <div class="side">${cells('GRBG', 4)}<div><b>In the DNG</b><p>Green lands on those same pixels, where your raw app looks for detail.</p></div></div></div>
  ${more('Red and blue take their fine detail from that green; only their difference to it is interpolated, so fine colour detail stays coarser, as in any Bayer camera. The 4 to 3 mix works on one pixel at a time: it costs some noise, not sharpness. Weak spot: hard edges between saturated colours, where the offset between emerald and green jumps. Percentages: photos reduced 3×, mosaicked again with noise.')}
  <h3 class="sub">Finest detail kept at 32 MP</h3>
  ${bars([''], [['4-channel upscale', [44]], ['Standard upscale', [26]]], {low: false, max: 100, fmt: v => v + ' %'})}
  ${more('The 4-channel network reads the raw mosaic, all four colours before any mixing, so it does not inherit the demosaic\'s guesses. Simulated F828 raws of 6 photos it never saw; on real raws there is no known answer to score against.')}

  <h2>Is emerald worth it?</h2>
  <p class="lead">On paper, yes. On real charts, red, green and blue alone are just as accurate.</p>
  <div class="cards">
    <div class="card"><h3>How closely it can match human vision</h3><div class="plot"><canvas id="c4"></canvas></div>
      ${legend([['#e4e4e6', 'the eye (CIE 1931)'], [COL.E, 'four colours', 1], ['#d9a441', 'the DNG', 1]])}</div>
    <div class="card"><h3>Mismatch with human vision</h3>${bars([''], [['Four colours', [lr['4 channels']]], ['Red, green, blue', [lr['R,G,B only']]], ['The DNG', [lr['DNG 3ch, Adobe projection']]]], {fmt: v => v.toFixed(0) + ' %', best: false, card: false})}
      ${more('0 % would be a perfect colour meter (the Luther condition). Only a noisy matrix can use all of the emerald advantage.')}</div>
  </div>
  <h3 class="sub">Simulated colour error, ΔE00</h3>
  ${bars(['Four colours', 'R, G, B', 'Best 3-channel mix', 'The DNG'], sim.map(r => [esc(r.light.replace(/^CIE /, '')), V.map(k => r[k].mean)]))}
  ${more(`Mean of ${s.n_reflectances} measured colours, noise-free, each with its own best matrix for that light.`)}
  ${d.charts?.length ? `<h3 class="sub">Measured on real charts, ΔE00</h3>${bars(['Four colours', 'R, G, B', "Camera Raw's matrix"], d.charts.map(r => [`${r.chart === 'sg' ? 'ColorChecker SG' : 'Passport'} <span class="dim">${esc(r.shot)}</span>`, pick(r)]))}
  ${more('Mean error against i1Pro 3 readings of the charts, in daylight. Each patch is scored by a matrix fitted without it.')}` : ''}

  <h2>Profiles</h2>
  <h3 class="sub">Calibrated against the charts, ΔE00</h3>
  ${bars(["Adobe's matrix", 'Calibrated'], [['Daylight', [2.55, 1.95]], ['D50 LED, Passport', [3.2, 2.5]], ['D50 LED, SG', [2.4, 1.5]], ['Tungsten, Passport', [4.9, 2.7]], ['Tungsten, SG', [4.1, 2.4]]], {fmt: (v, n, i) => n === 'Daylight' ? ['2.5–2.6', '1.7–2.2'][i] : v.toFixed(1)})}
  ${more('Each chart was left out of the fit that scores it. Every profile holds a tungsten and a daylight calibration; raw apps blend them by colour temperature.')}
  <h3 class="sub">SOOC profiles against the camera's JPEG, ΔE00</h3>
  ${bars(['D50 LED', 'Tungsten'], [['Real SOOC', [1.67, 1.69]], ['Standard SOOC', [1.49, 1.78]]], {best: false, max: 4.9})}

  <h2>Dynamic range</h2>
  <p class="lead">The DNG keeps highlights that Camera Raw clips in the SRF. Shadows are the same.</p>
  ${bars(['SRF', 'DNG, daylight', 'DNG, tungsten'], [['Down to the noise floor', [9.1, 10.0, 9.5]], ['Usable shadows', [6.9, 7.9, 7.3]], ['Clean shadows', [5.3, 6.3, 5.8]]], {low: false, fmt: v => v.toFixed(1) + ' EV'})}
  ${more('Luminance at a signal-to-noise ratio of 1, 4 and 10, from two chart brackets at ISO 64. Full well 7,200 e⁻, read noise 6.3 e⁻. The brightest recovered neutrals can lean magenta.')}

  ${d.lens ? `<h2>The lens</h2>
  <div class="seg focal" id="focal">${Object.keys(d.lens).sort((a, b) => a - b).map((f, i) => `<button data-v="${f}"${i ? '' : ' class="on"'}>${f} mm</button>`).join('')}</div>
  <div class="cards">
    <div class="card"><h3>Chromatic aberration, pixels from green</h3><div class="plot"><canvas id="c5"></canvas></div>${legend([[COL.R, 'Red'], [COL.B, 'Blue'], [COL.E, 'Emerald']])}
      ${more('Centre to corner; above zero = shifted outwards. Measured on 177 photos and corrected in the pixels before the colours are mixed.')}</div>
    <div class="card"><h3>Distortion, %</h3><div class="plot"><canvas id="c6"></canvas></div>
      ${more('Centre to corner; below zero = barrel, above = pincushion. From lensfun, smoothed over the zoom range, written as a DNG instruction. Vignetting is not corrected.')}</div></div>` : ''}

  <p class="lead" style="margin-top:28px">Methods, limits and sources: <a href="${REPO}/blob/main/docs/TECHNICAL.md" target="_blank" rel="noopener">technical notes on GitHub</a></p>`;

  const $ = i => el.querySelector('#' + i), wl = s.wl, S4 = s.S4, top = Math.max(...S4.flat()), mxc = Math.max(...s.cmf.flat()), n = a => a.map(r => r.map(v => v / mxc));
  const draw = () => {
    const ms = d.measured ? d.measured.S4.map((y, i) => { const k = Math.max(...S4[i]) / Math.max(...y); return {x: wl, y: y.map(v => v * k), c: COL[ch[i]], dash: [4, 3], w: 1.3}; }) : [];
    plot($('c1'), [...ms, ...S4.map((y, i) => ({x: wl, y, c: COL[ch[i]], n: NAME[ch[i]]}))], {y0: 0, band: [480, 570]});
    plot($('c2'), [...S4.map(y => ({x: wl, y: y.map(v => v / top), c: '#444449', w: 1})), ...pj.S3.map((y, i) => ({x: wl, y, c: COL[ch[i]], n: 'DNG ' + NAME[ch[i]].toLowerCase()}))]);
    plot($('c4'), [...n(s.cmf).map((y, i) => ({x: wl, y, c: '#e4e4e6', n: 'Eye ' + 'xyz'[i]})), ...n(s.luther_fit['4 channels']).map(y => ({x: wl, y, c: COL.E, dash: [5, 3], w: 1.6})), ...n(s.luther_fit['DNG 3ch, Adobe projection']).map(y => ({x: wl, y, c: '#d9a441', dash: [5, 3], w: 1.6}))]);
    if (d.lens) { const L = d.lens[el.querySelector('#focal .on').dataset.v], r = Array.from({length: 41}, (_, i) => i / 40), o = {x0: 0, x1: 1, xstep: .25, xf: v => v === 0 ? 'centre' : v === 1 ? 'corner' : v * 100 + ' %', head: v => Math.round(v * 100) + ' % to the corner'};
      plot($('c5'), ['R', 'B', 'E'].map(c => ({x: r, y: r.map(q => q * (L.ca[c][0] + q * q * (L.ca[c][1] + q * q * L.ca[c][2])) * L.rmax), c: COL[c], n: NAME[c]})), {...o, y0: d.lensRange.ca[0], y1: d.lensRange.ca[1], ystep: 1, dec: 0});
      plot($('c6'), [{x: r, y: r.map(q => 100 * ((L.k[0] + q * q * (L.k[1] + q * q * (L.k[2] + q * q * L.k[3]))) / L.k[0] - 1)), c: '#e4e4e6', n: 'Distortion %'}], {...o, y0: -5, y1: 2, ystep: 1, dec: 0}); }
  };
  if (d.lens) { const v = Object.values(d.lens).flatMap(L => ['R', 'B', 'E'].flatMap(c => Array.from({length: 21}, (_, i) => { const q = i / 20; return q * (L.ca[c][0] + q * q * (L.ca[c][1] + q * q * L.ca[c][2])) * L.rmax; }))); d.lensRange = {ca: [Math.floor(Math.min(0, ...v)), Math.ceil(Math.max(...v))]};
    $('focal').onclick = e => { const b = e.target.closest('button'); if (!b) return; $('focal').querySelectorAll('button').forEach(x => x.classList.toggle('on', x === b)); draw(); }; }
  draw(); el.redraw = draw;
}
// Every section of the settings panel folds at its name, in both apps; which ones are shut is remembered
function folds() {
  const KEY = 'f828shut', shut = new Set(JSON.parse(localStorage.getItem(KEY) || '[]'));
  for (const g of document.querySelectorAll('aside .grp')) { const h = g.querySelector('h3'); if (!h) continue;
    const b = document.createElement('button'), nm = h.firstChild.textContent.trim(); b.className = 'sect'; b.textContent = nm; h.replaceChild(b, h.firstChild);
    const set = on => { g.classList.toggle('shut', on); b.setAttribute('aria-expanded', !on); }; set(shut.has(nm));
    b.addEventListener('click', () => { const on = !g.classList.contains('shut'); set(on); shut[on ? 'add' : 'delete'](nm); localStorage.setItem(KEY, JSON.stringify([...shut])); }); }
}
folds();
return {help, tech};
})();
