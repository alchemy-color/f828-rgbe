"""F828 RGBE: local web GUI to browse, preview, white-balance and convert Sony DSC-F828 .SRF raws to 3-channel DNG,
with a Tech view (estimated 4-channel sensitivities and how they become the DNG's 3 channels).
Run: python gui/server.py  ->  http://127.0.0.1:8795  (PORT env to change)"""
import io, json, os, re, sys, threading, time, glob, shutil, unicodedata
from collections import OrderedDict
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
import numpy as np, rawpy
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import f828_to_3ch as F
import lens as L
import par, wbcal

import config
sys.path.insert(0, HERE)
import system as Y
from system import HOME, ACR_PROFILES
CONF_PATH = os.environ.get('F828_GUI_CONF') or os.path.join(Y.SETTINGS, 'gui.json')   # this computer's settings
DEFAULT = {
    'folders': [Y.page(os.path.join(ROOT, os.path.expanduser(f))) for f in config.get('raw_folders')],
    'dest': 'beside',               # beside (next to each raw) | folder (destdir)
    'destdir': '',
    'sub': False, 'subname': 'DNG',  # save into a subfolder of that, with this name
}
DCPS = [(l, Y.page(p)) for l, p in config.looks()]   # (label, path): looks embedded in the DNG (Profile menu); 'Calibrated' = none
PROJ_LABELS = {'adobe': "Adobe matrix space (exact with Camera Raw + all profiles)",
               **{'rgb-' + k: f'R,G,B only, fitted for {v}' for k, v in F.OPT_LIGHTS.items()},
               **{k: f'Optimised for {v}' for k, v in F.OPT_LIGHTS.items()},
               **{'edn-' + k: f'Experimental: emerald denoise, {v}' for k, v in F.OPT_LIGHTS.items()}}


SHARED = {'/style.css': 'text/css; charset=utf-8', **{f'/{k}.js': 'text/javascript; charset=utf-8' for k in ('pages', 'convert', 'gpu', 'blotch')},
          **{f'/help/{k}.jpg': 'image/jpeg' for k in ('real', 'standard', 'calibrated', 'linear')}}


def calib():
    """The online app's calibration (calib.json) with this Mac's profiles as its looks, in DCPS order (None = file missing)."""
    import dcp_read
    d = json.load(open(next(p for p in (os.path.join(ROOT, w, 'calib.json') for w in ('web', 'docs')) if os.path.isfile(p))))
    d['looks'] = []
    for label, p in DCPS:
        if not os.path.isfile(p): d['looks'].append(None); continue
        t = dcp_read.read(p); f = lambda k: [float(v) for v in t[k]]; dims = lambda k: [int(v) for v in t[k]]
        lk = {'label': label, 'curve': f('ToneCurve') if 'ToneCurve' in t else None, 'ev_offset': float(t['BaselineExposureOffset'][0]) if 'BaselineExposureOffset' in t else 0}
        if 'HueSatMap1' in t: lk['hsm'] = {'dims': dims('HueSatMapDims'), 't1': f('HueSatMap1'), 't2': f('HueSatMap2' if 'HueSatMap2' in t else 'HueSatMap1')}
        if 'LookTable' in t: lk['lut'] = {'dims': dims('LookTableDims'), 't': f('LookTable'), 'enc': int(t['LookTableEncoding'][0]) if 'LookTableEncoding' in t else None}
        d['looks'].append(lk)
    return d


def tech_data():
    """Everything the Tech view draws (also exported to web/tech.json by scripts/export_web.py)."""
    d = {}
    for k, f in (('ssf', 'ssf_f828.json'), ('charts', 'chart_eval_light6474.json'), ('charts_d50', 'chart_eval.json'),
                 ('measured', 'ssf_f828_lelong2008.json')):
        p = os.path.join(ROOT, 'results', f)
        if os.path.isfile(p): d[k] = json.load(open(p))
    d['projections'] = {}
    for k in PROJ_LABELS:
        if k != 'adobe' and 'ssf' not in d: continue
        P, M, _ = F.projection(k); d['projections'][k] = {'P': P.round(4).tolist(), 'M': M.round(4).tolist(),
                                                         'noise_gain': round(float(np.linalg.norm(M @ P)), 3)}
    d['labels'] = PROJ_LABELS
    if 'ssf' in d:                               # the DNG's 3 channels as spectral curves, per projection
        import chart_eval as CE
        S4 = np.array(d['ssf']['S4']); wl = np.array(d['ssf']['wl'])
        lw, lp = CE.read_light(os.path.join(ROOT, 'samples', 'chart_shoot_daylight.csv'))
        light = np.interp(wl, lw, lp); S4n = S4 / (S4 @ light)[:, None]
        for k, v in d['projections'].items():
            S3 = np.array(v['P']) @ S4n; v['S3'] = (S3 / np.abs(S3).max()).round(4).tolist()
    cal = wbcal.calibration('adobe')                 # what each sensor colour adds to each DNG channel (as scripts/emerald_figs.py)
    if 'ssf' in d:
        A = np.asarray(cal['P'])[:, :, None] * (S4 / np.asarray(cal['n_ref'])[:, None])[None]
        sh = np.abs(A).sum(2) * np.sign(cal['P']); d['share'] = (sh / np.abs(sh).sum(1, keepdims=True)).round(3).tolist()
    d['lens'] = {str(f): {'k': L.warp_coeffs(f)[0].round(6).tolist(), 'rmax': 2051.7,
                          'ca': {c: L.ca_coef(f)['RGBE'.index(c)].round(7).tolist() for c in 'RBE'}} for f in (7.1, 10, 14, 28, 51)}
    return d


def wb_img(img, n, proj):
    """White-balanced 4ch, with the emerald direction smoothed for the edn projections (half-size data: radius / 2)."""
    w = img / n
    if (proj or '').startswith('edn-'):
        import emerald_dn as E
        w = E.denoise(w, n, E.fm_full(proj[4:]), E.RADIUS / 2)
    return w


def conf():
    try: c = {**DEFAULT, **json.load(open(CONF_PATH))}
    except Exception: c = dict(DEFAULT)
    if c['dest'] == 'download': c.update(dest='folder', destdir=os.path.join(HOME, 'Downloads'))   # a choice of older versions
    return {k: c[k] for k in DEFAULT}


def save_conf(c):
    os.makedirs(os.path.dirname(CONF_PATH), exist_ok=True); json.dump(c, open(CONF_PATH, 'w'), indent=1)


def find_raw(it):
    """Where a raw dropped on the page is (a browser gives only name, size and date): in the list, else by Spotlight. None = not found, '' = in several places.
    With `inside` (/Folder/sub/name.SRF) the answer is that dropped folder."""
    name, tail = os.path.basename(str(it.get('name', ''))), unicodedata.normalize('NFC', str(it.get('inside') or ''))
    if not re.fullmatch(r'[^"\\*?/]+\.srf', name, re.I): return None
    def ok(p):
        try: st = os.stat(p)
        except OSError: return False
        return st.st_size == it.get('size') and abs(st.st_mtime - float(it.get('mtime') or 0)) < 2 and '/.Trash' not in p and unicodedata.normalize('NFC', Y.page(p)).endswith(tail)
    hits = [Y.page(p) for f in conf()['folders'] for p in glob.glob(os.path.join(glob.escape(f), '**', glob.escape(name)), recursive=True) if ok(p)][:1]
    if not hits:
        hits = [p for p in Y.find(name) if ok(p)]
    if not hits: return None
    if len({os.path.realpath(p) for p in hits}) > 1: return ''
    return '/'.join(hits[0].split('/')[:2 - len(tail.split('/'))]) if tail else hits[0]


def allowed(path):
    real = lambda x: os.path.normcase(os.path.realpath(x)); p = real(path)
    return p.lower().endswith('.srf') and os.path.isfile(p) and any(p.startswith(os.path.join(real(f), '')) for f in conf()['folders'])


_cache, _lock = OrderedDict(), threading.Lock()
def half(path, ca=None, full=False):
    """4ch image, cached: half size (no demosaic) or full; ca = focal length for the lateral CA correction, as in the DNG."""
    key = (path, ca, full)
    with _lock:
        if key in _cache: _cache.move_to_end(key); return _cache[key]
    img, clip = F.load4(path, not full, ca, mosaic(path) if full and _raw.get('path') == path else None)
    with _lock:
        if full:                                        # 130 MB each: keep one
            for k in [k for k in _cache if k[2]]: del _cache[k]
        _cache[key] = (img, clip)
        while len(_cache) > 5: _cache.popitem(last=False)
    return img, clip


_raw = {}
def mosaic(path):                                # the sensor's own samples, for the 4-channel decoder: the last photo's
    r = dict(_raw)
    if r.get('path') != path: r = {'path': path, 'raw': F.mosaic(path)}; _raw.update(r)
    return r['raw']


_focal = {}
def focal_of(path):
    if path not in _focal:
        try: _focal[path] = L.focal(path)[0]
        except Exception: _focal[path] = None
    return _focal[path]


_steps, STEPS_MAX = OrderedDict(), 600e6     # finished denoise and fringing pictures, so a change in a later step does not redo them
def kept(key, make):
    with _lock:
        if key in _steps: _steps.move_to_end(key); return _steps[key]
    a = make()                                   # read only from here on
    with _lock:
        _steps[key] = a; _steps.move_to_end(key)
        while len(_steps) > 1 and sum(x.nbytes for x in _steps.values()) > STEPS_MAX: _steps.popitem(last=False)
    return a


_newest = {}                                 # the latest Before / after request
PROG = {}                                    # job id -> [fraction, what is being done], read by the page's progress bars
def prog(job, f, what):
    if job: PROG[job] = [round(f, 3), what]


def _fit(a, width, rot):
    """Float image resized to `width` (Lanczos, per channel) and rotated, as the preview JPEG is."""
    h, w = a.shape[:2]
    if w > width:
        H = round(h * width / w)
        a = np.stack(par.each(lambda c: np.asarray(Image.fromarray(np.ascontiguousarray(a[..., c]), 'F').resize((width, H), Image.LANCZOS)), range(3)), -1)
    return np.rot90(a, -(rot % 360) // 90) if rot % 360 else a


def linear(img, n, proj='adobe', width=1400, want_dn=False, key=None, rot=0, defringe=False, focal=None,
           full=False, step=lambda f, what: None, start=0.5, blotch=0.0, iso=64, slow=False):
    """The preview's data: the DNG's white-balanced 3 channels, plus the fully denoised version when asked for. The page
    draws them through the chosen profile (convert.js / gpu.js, shared with the online app)."""
    n = np.asarray(n, float); cal = wbcal.calibration(proj); Mr, _ = wbcal.render_matrix(cal, n); M, _ = wbcal.scene_fm(cal, n)
    wbi = wb_img(img, n, proj) if (proj or '').startswith('edn-') else None
    def mul(A, x, dtype=np.float32):                       # matrix on every pixel; x None = the white-balanced raw
        out = np.empty(img.shape[:2] + (3,), dtype)
        def go(i, j): out[i:j] = np.einsum('ij,hwj->hwi', A, x[i:j] if x is not None else wbi[i:j] if wbi is not None else img[i:j] / n)
        par.rows(go, len(img)); return out
    toc = np.linalg.inv(M)                                 # XYZ -> the DNG's white-balanced 3 channels
    k0 = (key, n.tobytes(), proj, img.shape)
    def finish(what, make, a=start, b=0.9):                         # a..b: its part of the progress bar; defringe as in the DNG's pixels, then its distortion opcode
        if defringe:
            tell = lambda f: step(a + (b - a) * f, 'Removing purple fringing'); tell(0)
            c = kept(('fringe', what) + k0, lambda: F.defringe3(make(), half=not full, step=tell))
        else: c = make()
        if blotch > 0: import blotch as B; c = B.reduce(c.astype(np.float32), n, cal, blotch, iso, step=1 if full else .5, white=float((np.asarray(cal['P']) @ (n / cal['n_ref'])).max()), slow=slow)
        return _fit(L.warp_preview(c, focal) if focal else c, width, rot)
    den = None; mid = start
    if want_dn:
        import neural_dn
        k = ('dn', key, tuple(np.round(n, 5)), proj, img.shape); had = k in _steps
        dn = kept(k, lambda: neural_dn.denoise(mul(Mr, None), np.eye(3), 1.0, lambda i, m: step(start + (0.7 - start if defringe else 0.9 - start) * i / m, f'Denoising {i} of {m}')))
        if not had: mid = 0.7
        den = finish('dn', lambda: mul(toc, dn), mid, (mid + 0.9) / 2); mid = (mid + 0.9) / 2
    return finish('base', lambda: mul(toc @ Mr, None), mid), den


def compare(path, n, cx, cy, w, h, luma=1.0, chroma=1.0, blotch=0.0, rot=0, ca=True, defringe=False, warped=False, step=lambda f, what: None, up='4ch', sharpen=0.0, bw=False):
    """Before / after at 100 % for one part of the photo: the plain 8 MP picture enlarged, and the photo with
    the chosen settings (up: 4ch = the 4-channel decoder, std = Standard, no = 8 MP enlarged), both white-balanced.
    cx, cy: the centre, 0..1 of the photo as shown (rotated; warped = with the distortion corrected); w, h: size in 2x pixels."""
    import decoder as D
    n = np.asarray(n, float); cal = wbcal.calibration('adobe'); focal = focal_of(path); via = up == 'no' and (sharpen > 0 or bw) and not D.missing(); dec = up == '4ch' or via; img, _ = half(path, focal if ca else None, True)
    H, W = (s // 2 * 2 for s in img.shape[:2]); wh = np.asarray(cal['P']) @ (n / cal['n_ref']); A = (np.asarray(cal['P']) / cal['n_ref'] / wh[:, None]).astype(np.float32); top = float(wh.max())
    x, y = {90: (cy, 1 - cx), 180: (1 - cx, 1 - cy), 270: (1 - cy, cx)}.get(rot % 360, (cx, cy))          # back to the sensor's frame
    if warped and focal:
        k = L.warp_coeffs(focal)[0]; X, Y = (x - .5) * W, (y - .5) * H; r2 = (X * X + Y * Y) / ((W / 2) ** 2 + (H / 2) ** 2); m = k[0] + r2 * (k[1] + r2 * (k[2] + r2 * k[3])); x, y = .5 + X * m / W, .5 + Y * m / H
    if rot % 180: w, h = h, w
    rw, rh = (min(s, max(320, min(1400, (v + 3) // 4 * 2))) for v, s in ((w, W), (h, H)))
    x0, y0 = (int(np.clip(round(v * s - r / 2), 0, s - r)) // 2 * 2 for v, s, r in ((x, W, rw), (y, H, rh)))
    import sharpen as SH
    s = SH.REACH // 2 + 1 if dec and sharpen > 0 else 0; E = max(0, y0 - s), min(H, y0 + rh + s), max(0, x0 - s), min(W, x0 + rw + s)      # sharpening looks a little further
    crisp = lambda q, size: SH.sharpen(q, sharpen / 2 if via else sharpen, F.iso_of(path), F.slow_of(path), luma, size) if sharpen > 0 else q
    if dec: step(0.6, 'Decoding'); raw = mosaic(path); after = D.decode(raw[0], img, raw[2], n, cal, luma, chroma, E, blotch=blotch, iso=F.iso_of(path), slow=F.slow_of(path)) / wh.astype(np.float32)
    m = 8 + s if dec else (128 if blotch > 0 else 32) + (40 if sharpen > 0 else 0); a, b, c, d = max(0, y0 - m), min(H, y0 + rh + m), max(0, x0 - m), min(W, x0 + rw + m); now = img[a:b, c:d] @ A.T; at = np.s_[2 * (y0 - a):2 * (y0 - a + rh), 2 * (x0 - c):2 * (x0 - c + rw)]
    def flat():                                            # the whole photo on the DNG's scale
        q = np.empty(img.shape[:2] + (3,), np.float32)
        def go(i, j): q[i:j] = img[i:j] @ A.T * top
        par.rows(go, len(img)); return q
    clean = lambda q: F.defringe3(q, half=False, step=lambda f: step(0.6 + 0.35 * f, 'Removing purple fringing')) / top
    if defringe:
        f = kept(('fringe', 'compare', path, ca, n.tobytes()), lambda: clean(flat()))[a:b, c:d]
        if dec: after += D.double((f - now).astype(np.float32))[2 * (E[0] - a):2 * (E[1] - a), 2 * (E[2] - c):2 * (E[3] - c)]
        now = f
    if dec:
        after = crisp(after, 2)
        if defringe: after = np.maximum(after, 0)
        if via: after = D.double(SH.shrink(after), 3)        # 1x: shrunk, and enlarged again only to be shown
        after = after[2 * (y0 - E[0]):2 * (y0 - E[0] + rh), 2 * (x0 - E[2]):2 * (x0 - E[2] + rw)]
    else:                                                  # in the order of saving: denoise, purple fringing, blotches, upscale, sharpen
        part = now.astype(np.float32)
        if max(luma, chroma) > 0:
            import neural_dn
            M, _ = wbcal.scene_fm(cal, n); Mr, _ = wbcal.render_matrix(cal, n); toc = np.linalg.inv(M).astype(np.float32)
            def mul(m3, x):
                o = np.empty(x.shape[:2] + (3,), np.float32)
                def go(i, j): o[i:j] = x[i:j] @ m3.T
                par.rows(go, len(x)); return o
            def denoised():
                d = kept(('dn', (path, ca), tuple(np.round(n, 5)), 'adobe', img.shape),      # shared with the zoomed preview
                         lambda: neural_dn.denoise(mul((Mr / n).astype(np.float32), img), np.eye(3), 1.0, lambda i, k: step(0.1 + 0.5 * i / k, f'Denoising {i} of {k}')))
                q = neural_dn.blend(flat(), mul(toc, d), luma, chroma); return clean(q) if defringe else q / top
            part = kept(('dn', 'compare', path, ca, n.tobytes(), luma, chroma, defringe), denoised)[a:b, c:d].astype(np.float32)
        if blotch > 0:
            import blotch as B
            part = B.reduce(part * top, n, cal, blotch, F.iso_of(path), step=1, white=top, slow=F.slow_of(path)) / top
        if up == 'std':
            import upscale as U
            asn = np.asarray(wbcal.as_shot(cal, n), np.float32); after = crisp(U.upscale(part * top * asn, lambda k, m: step(0.2 + 0.75 * k / m, f'Upscaling {k} of {m}')) / asn / top, 2)[at]
        else: after = D.double(crisp(part.astype(np.float32), 1), 3)[at]
    before = D.double(now.astype(np.float32), 3)[at]; x, y = (x0 + rw / 2) / W, (y0 + rh / 2) / H
    x, y = {90: (1 - y, x), 180: (1 - x, 1 - y), 270: (y, 1 - x)}.get(rot % 360, (x, y))
    t = lambda v: np.ascontiguousarray(np.rot90(v, -(rot % 360) // 90)); return t(before * top), t(after * top), x, y, 2 * (H if rot % 180 else W), 2 * (W if rot % 180 else H)


_exif = {}
_info = {}


def resolve_wb(path, wb):
    """'asshot' -> the camera's WB setting from EXIF (Auto or unknown -> camera Daylight)."""
    if isinstance(wb, str) and wb == 'asshot':
        if path not in _exif: _exif[path] = wbcal.exif_wb(path)
        return _exif[path] or 'daylight'
    return wb


def wb_of(q):
    if q.get('n'): v = np.array([float(x) for x in str(q['n']).split(',')]); return v / v.max()
    return resolve_wb(q.get('path'), q.get('wb', 'asshot'))


_tt = {}


def neutral_for(img, wb): return wb if isinstance(wb, np.ndarray) else wbcal.neutral(img, wb)


def photo_stats(path, wb, proj):
    img, clip = half(path); n = neutral_for(img, wb); cal = wbcal.calibration(proj); P, suf = cal['P'], cal['suffix']
    Mr, T = wbcal.render_matrix(cal, n); M = Mr @ np.linalg.pinv(P)
    wbi = wb_img(img, n, proj) if (proj or '').startswith('edn-') else None; at = lambda a, b: img[a:b] / n if wbi is None else wbi[a:b]
    neg = sum(par.rows(lambda a, b: np.count_nonzero((np.einsum('ij,hwj->hwi', P, at(a, b)) < 0).any(-1)), len(img))) / img[..., 0].size
    raw = img.reshape(-1, 4); p99 = par.each(lambda c: float(np.percentile(raw[:, c], 99)), range(4))
    return {
        'neutral': n.round(4).tolist(), 'wb_gains': (1 / n).round(3).tolist(), 'wb_K': T,
        'wb_setting': wb if isinstance(wb, str) else 'grey picked', 'camera_wb': wbcal.exif_wb(path) or 'auto / unknown',
        'clip_%': [round(100 * float((raw[:, c] >= 0.97).mean()), 3) for c in range(4)],
        'mean_level_%': [round(100 * float(raw[:, c].mean()), 2) for c in range(4)],
        'p99_level_%': [round(100 * v, 1) for v in p99],
        'negative_%': round(100 * neg, 2),
        'dropped_variance_%': round(100 * F.dropped_variance(img[::4, ::4] / n if wbi is None else wbi[::4, ::4], P, 1), 1),
        'null_vector': np.linalg.svd(P)[2][-1].round(3).tolist(),
        'P': P.round(4).tolist(), 'M': M.round(4).tolist(), 'model': 'Sony DSC-F828 3ch' + suf,
        'noise_gain': round(float(np.linalg.norm(Mr)), 3), 'size_half': list(img.shape[:2]),
    }


def dcp_slug(path):
    if not path: return 'calibrated'
    if path == 'linear': return 'calibrated-linear'
    lab = next((l for l, p in DCPS if p == path), os.path.basename(path))
    return lab.split(' (')[0].lower().replace(' ', '-')


def lens_flags(obj):
    """Distortion and CA are separate; a legacy `lens: false` means both off."""
    if obj.get('lens') is False: return False, False
    return (obj.get('distortion', obj.get('lens', True)) is not False,
            obj.get('ca', obj.get('lens', True)) is not False)


def dn_of(body):
    """Denoise amounts (luma, chroma), 0..1; without a chroma one both are the same."""
    f = lambda v: min(1.0, max(0.0, float(v or 0))); l = f(body.get('denoise')); c = body.get('chroma'); return l, l if c is None else f(c)


def blotch_of(body): return min(1.0, max(0.0, float(body.get('blotch') or 0)))


def sharpen_of(body): return min(1.0, max(0.0, float(body.get('sharpen') or 0)))


def filter_name(f):
    r, g = (round(100 * v) for v in f); return 'filter-' + (f"{'r' if r > 0 else 'b'}{abs(r)}" if r else '') + (f"{'g' if g > 0 else 'm'}{abs(g)}" if g else '') if r or g else ''


def filter_of(body):
    """The B&W lens filter: (red, green), -1..1 each."""
    return tuple(min(1.0, max(-1.0, float(v))) for v in body.get('filter') or (0, 0)) if body.get('mode') == 'bw' else (0, 0)


def nr(body):
    (l, c), b = (round(100 * v) for v in dn_of(body)), round(100 * blotch_of(body)); return f'nr{l}' + ('' if l == c else f'c{c}') + (f'b{b}' if b else '')


def options_of(body):
    """The conversion options as short tokens, in a fixed order (file names + the DNG's ImageDescription)."""
    distortion, ca = lens_flags(body)
    proj = body.get('proj', 'adobe') or 'adobe'
    o = {'mode': body.get('mode', 'bayer'), 'proj': proj,
         'wb': (body.get('wbname') or 'grey') if body.get('n') is not None else (body.get('wb') or 'daylight'),
         'profile': dcp_slug(body.get('dcp')), 'size': 'half' if body.get('half') else 'full',
         'distort': 'distort' if distortion else '', 'ca': 'ca' if ca else '', 'pf': 'defringe' if body.get('defringe') else '',
         'dn': nr(body) if max(*dn_of(body), blotch_of(body)) > 0 and body.get('upscale') != '4ch' else '',
         'up': 'x2-4ch-' + nr(body) if body.get('upscale') == '4ch' else 'x2' if body.get('upscale') else '',
         'fl': filter_name(filter_of(body)),
         'sh': f'sharp{round(100 * sharpen_of(body))}' if sharpen_of(body) > 0 else ''}
    if o['mode'] == 'bw': l = round(100 * dn_of(body)[0]); o.update(profile='', dn=f'nr{l}' if l else '', up='x2' if body.get('upscale') else '')
    o['opts'] = '_'.join(v for v in (o['mode'], '' if proj == 'adobe' else proj, o['wb'], o['fl'], o['profile'], 'half' if body.get('half') else '',
                                     o['distort'], o['ca'], o['pf'], o['dn'], o['up'], o['sh']) if v)      # the same names as the online app
    return o


def folder_name(s):
    """One plain folder name: no path separators, not hidden."""
    return ''.join(ch for ch in str(s) if ch not in '/\\:*?"<>|' and ch >= ' ').strip().strip('.').strip()[:60] or 'DNG'


def dest_dir(src, c, sub=None):
    d = os.path.dirname(src) if c['dest'] == 'beside' else c['destdir']
    return os.path.join(d, folder_name(c['subname'])) if (c['sub'] if sub is None else sub) else d


def out_path(src, c, body):
    """Where the DNG goes. Never an existing file: one made with the same settings -> (it, 'exists'); else the name gets a number."""
    stem = os.path.splitext(os.path.basename(src))[0]; folder = dest_dir(src, c)
    name = ''.join(ch for ch in f"{stem}_{options_of(body)['opts']}" if ch not in '/:\0'); i = 1
    n = np.asarray(body['n'], float) if body.get('n') is not None else neutral_for(None, body.get('wb')); n = n / n.max()
    while os.path.exists(p := os.path.join(folder, name + (f'-{i}' if i > 1 else '') + '.dng')):
        if F.same_settings(F.dng_info(p), n, int(body.get('rot') or 0), F.exif_date(src)): return p, 'exists'
        i += 1
    return p, None


_alive, _busy, _lock = None, 0, threading.Lock()      # pages open (None: not counted), saves running; packaging/launch.py


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def send(self, body, ctype='application/json', code=200, extra=None):
        if not isinstance(body, (bytes, bytearray)): body = json.dumps(body).encode()
        self.send_response(code); self.send_header('Content-Type', ctype); self.send_header('Content-Length', len(body))
        self.send_header('Cache-Control', 'no-store')
        for k, v in (extra or {}).items(): self.send_header(k, v)
        self.end_headers(); self.wfile.write(body)

    def ours(self):
        """Only the app's own page may ask: not another website open in the same browser."""
        me = {f'{h}:{self.server.server_port}' for h in ('127.0.0.1', 'localhost')}; o = self.headers.get('Origin')
        return self.headers.get('Host') in me and (not o or o.split('://')[-1] in me)

    def alive(self):
        """Open as long as the page is: how the packaged app (packaging/launch.py) knows that its window was closed."""
        global _alive
        self.send_response(200); self.send_header('Content-Type', 'text/event-stream'); self.send_header('Cache-Control', 'no-store'); self.end_headers()
        if _alive is None: return
        with _lock: _alive += 1
        try:
            while True: self.wfile.write(b':\n\n'); self.wfile.flush(); time.sleep(2)
        except OSError: pass
        finally:
            with _lock: _alive -= 1

    def err(self, msg, code=400): self.send({'error': msg}, code=code)

    def do_GET(self):
        u = urlparse(self.path); q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if not self.ours(): return self.err('not allowed', 403)
        try:
            if u.path in ('/', '/index.html'):
                return self.send(open(os.path.join(HERE, 'index.html'), 'rb').read(), 'text/html; charset=utf-8')
            if u.path in SHARED:                             # shared with the online app (web/ here, docs/ in the public repo)
                p = next(p for p in (os.path.join(ROOT, d, u.path[1:]) for d in ('web', 'docs')) if os.path.isfile(p))
                return self.send(open(p, 'rb').read(), SHARED[u.path])
            if u.path in ('/icon.svg', '/favicon.ico'):
                return self.send(open(os.path.join(HERE, 'icon.svg'), 'rb').read(), 'image/svg+xml', extra={'Cache-Control': 'max-age=3600'})
            if u.path == '/api/config':
                c = conf(); has_ssf = os.path.isfile(F.SSF_JSON)
                return self.send({**c, 'show': Y.SHOW, 'window': _alive is not None, 'dcps': [{'label': l, 'path': p, 'ok': os.path.isfile(p)} for l, p in DCPS],
                                  'folders_ok': [os.path.isdir(f) for f in c['folders']],
                                  'projections': [{'key': k, 'label': v} for k, v in PROJ_LABELS.items() if k == 'adobe' or has_ssf],
                                  'acr_profiles': Y.page(ACR_PROFILES), 'acr_installed': bool(ACR_PROFILES) and os.path.isdir(ACR_PROFILES),
                                  'denoise_missing': __import__('neural_dn').missing(), 'upscale_missing': __import__('upscale').missing(), 'decoder_missing': __import__('decoder').missing(),
                                  'n_profiles': len(glob.glob(os.path.join(ROOT, 'profiles', '*.dcp')))})
            if u.path == '/api/dcp':                         # one profile for the converted DNGs, as a .dcp download
                import make_profiles
                name = q.get('name', '')
                if name not in make_profiles.DOWNLOADS: return self.err('unknown profile', 404)
                return self.send(make_profiles.download(name), 'application/octet-stream',
                                 extra={'Content-Disposition': f'attachment; filename="{make_profiles.UCM} - {name}.dcp"'})
            if u.path == '/api/list':
                c = conf(); out = []; seen = set()
                for f in sorted(c['folders'], key=len, reverse=True):
                    for p in glob.glob(os.path.join(glob.escape(f), '**', '*.[sS][rR][fF]'), recursive=True):
                        st = os.stat(p); stem = os.path.splitext(os.path.basename(p))[0]
                        if p in seen: continue                       # a folder and its parent are both listed
                        seen.add(p)
                        done = any(glob.glob(os.path.join(glob.escape(dest_dir(p, c, sub)), glob.escape(stem) + '_*.dng')) for sub in (False, True))
                        out.append({'path': Y.page(p), 'name': os.path.basename(p), 'folder': Y.page(os.path.relpath(os.path.dirname(p), f)),
                                    'root': f, 'mtime': st.st_mtime, 'size': st.st_size, 'done': done})
                out.sort(key=lambda d: (d['root'], d['folder'], d['name']))
                return self.send(out)
            if u.path == '/api/thumb':
                if not allowed(q.get('path', '')): return self.err('not allowed', 403)
                with F.open_raw(q['path']) as r:
                    t = r.extract_thumb()
                if t.format == rawpy.ThumbFormat.JPEG:
                    return self.send(t.data, 'image/jpeg', extra={'Cache-Control': 'max-age=3600'})
                b = io.BytesIO(); Image.fromarray(t.data).save(b, 'JPEG'); return self.send(b.getvalue(), 'image/jpeg')
            if u.path == '/api/calib':                   # for the shared renderer (convert.js, gpu.js): calibration + this Mac's profiles
                return self.send(calib())
            if u.path == '/api/linear':                  # GPU preview: float16 RGB (base, then denoised), drawn by the app
                if not allowed(q.get('path', '')): return self.err('not allowed', 403)
                job = q.get('job'); prog(job, 0.03, 'Reading the raw'); t0 = time.time()
                w = int(q.get('w') or 1400); full = w > 1400; focal = focal_of(q['path']); ca = q.get('ca') == '1'
                img, _ = half(q['path'], focal if ca else None, full); n = neutral_for(img, wb_of(q)); rot = int(q.get('rot') or 0)
                at = 0.5 if time.time() - t0 > 0.25 else 0.05   # the raw was in memory: the bar belongs to what follows
                prog(job, at, 'Full resolution' if full else 'Rendering')
                base, den = linear(img, n, q.get('proj', 'adobe'), w, q.get('dn') == '1', (q['path'], ca), rot,
                                              q.get('pf') == '1', focal if q.get('distort') == '1' else None, full, lambda f, what: prog(job, f, what), at, blotch_of(q), F.iso_of(q['path']), F.slow_of(q['path']))
                prog(job, 0.92, 'Drawing')
                f2 = lambda x: b''.join(par.rows(lambda a, b: x[a:b].astype('<f2').tobytes(), len(x)))
                body = f2(base) + (f2(den) if den is not None else b'')
                return self.send(body, 'application/octet-stream', extra={'X-W': str(base.shape[1]), 'X-H': str(base.shape[0]), 'X-DN': '1' if den is not None else '0',
                                 'X-Full-W': str((img.shape[0] if rot % 180 else img.shape[1]) * (1 if full else 2)),
                                 'X-WB': wb if isinstance(wb := wb_of(q), str) else 'grey picked',
                                 'X-Neutral': ','.join(f'{v:.6f}' for v in n)})
            if u.path == '/api/compare':                 # before, then after: float16 RGB of one part at 2x, drawn by the app
                if not allowed(q.get('path', '')): return self.err('not allowed', 403)
                job = q.get('job'); prog(job, 0.05, 'Reading the raw'); mosaic(q['path']); n = neutral_for(None, wb_of(q)); mine = _newest['compare'] = object()
                def tell(f, what):
                    if _newest['compare'] is not mine: raise RuntimeError('newer settings')      # the page has asked for something else: stop here
                    prog(job, f, what)
                a, b, x, y, fw, fh = compare(q['path'], n, float(q['cx']), float(q['cy']), int(q['cw']), int(q['ch']), *dn_of(q), blotch_of(q), int(q.get('rot') or 0),
                                     q.get('ca') == '1', q.get('pf') == '1', q.get('warped') == '1', tell, q.get('up', '4ch'), sharpen_of(q), q.get('bw') == '1')
                return self.send(a.astype('<f2').tobytes() + b.astype('<f2').tobytes(), 'application/octet-stream',
                                 extra={'X-W': str(a.shape[1]), 'X-H': str(a.shape[0]), 'X-CX': f'{x:.6f}', 'X-CY': f'{y:.6f}', 'X-Full-W': str(fw), 'X-Full-H': str(fh)})
            if u.path == '/api/alive': return self.alive()
            if u.path == '/api/info':                    # EXIF for the loupe overlay
                p = q.get('path', '')
                if not allowed(p): return self.err('not allowed', 403)
                if p not in _info:
                    j = F.exif(p)
                    t = j.get('ExposureTime'); sh = (f'1/{round(1 / t)}' if t and t < 0.5 else f'{t:g}') if t else ''
                    fl = j.get('Flash'); dt = str(j.get('DateTimeOriginal', ''))
                    _info[p] = {'name': os.path.basename(p), 'camera': ' '.join(str(j.get(k, '')) for k in ('Make', 'Model')).strip(),
                                'shutter': sh, 'f': f"{j['FNumber']:g}" if j.get('FNumber') else '', 'iso': j.get('ISO', ''),
                                'focal': f"{j['FocalLength']:g}" if j.get('FocalLength') else '', 'focal35': j.get('FocalLengthIn35mmFormat', ''),
                                'ec': f"{j['ExposureCompensation']:+g}" if j.get('ExposureCompensation') else '',
                                'date': (dt[:10].replace(':', '-') + dt[10:16]) if dt else '',
                                'program': {1: 'Manual', 2: 'Program', 3: 'Aperture priority', 4: 'Shutter priority'}.get(j.get('ExposureProgram'), ''),
                                'metering': {1: 'Average', 2: 'Centre-weighted', 3: 'Spot', 5: 'Multi-segment'}.get(j.get('MeteringMode'), ''),
                                'wb': {0: 'Auto', 1: 'Manual'}.get(j.get('WhiteBalance'), ''),
                                'flash': ('Flash fired' if isinstance(fl, int) and fl & 1 else 'No flash') if fl is not None else '',
                                'size': f"{j['ImageWidth']}×{j['ImageHeight']}" if j.get('ImageWidth') else '',
                                'mb': f'{os.path.getsize(p) / 1e6:.1f}'}
                return self.send(_info[p])
            if u.path == '/api/photostats':
                if not allowed(q.get('path', '')): return self.err('not allowed', 403)
                return self.send(photo_stats(q['path'], wb_of(q), q.get('proj', 'adobe')))
            if u.path == '/api/tt':                         # Temp / Tint <-> camera neutral (wbcal.neutral_tt / tt_of)
                if 'n' in q:
                    k = q['n']
                    if k not in _tt: _tt[k] = wbcal.tt_of([float(v) for v in k.split(',')])
                    return self.send({'T': _tt[k][0], 'tint': _tt[k][1]})
                return self.send({'n': [round(float(v), 6) for v in wbcal.neutral_tt(float(q['T']), float(q['tint']))]})
            if u.path == '/api/progress': return self.send(PROG.get(q.get('job')) or [0, ''])
            if u.path == '/api/tech':
                return self.send(tech_data())
            return self.err('not found', 404)
        except Exception as e:
            return self.err(f'{type(e).__name__}: {e}', 500)
        finally:
            if u.path in ('/api/linear', '/api/compare'): PROG.pop(q.get('job'), None)

    def do_POST(self):
        global _busy
        if not self.ours(): return self.err('not allowed', 403)
        with _lock: _busy += 1
        try: self.post()
        finally:
            with _lock: _busy -= 1

    def post(self):
        u = urlparse(self.path)
        try:
            body = json.loads(self.rfile.read(int(self.headers.get('Content-Length', 0))) or b'{}')
            if u.path == '/api/pick':                       # grey pick: x,y in 0..1 of the preview, r = radius in half-res px
                if not allowed(body.get('path', '')): return self.err('not allowed', 403)
                img, clip = half(body['path']); h, w = img.shape[:2]
                x, y, r = int(body['x'] * w), int(body['y'] * h), int(body.get('r', 6))
                a = img[max(0, y - r):y + r + 1, max(0, x - r):x + r + 1].reshape(-1, 4)
                n = np.median(a, 0)
                if (n <= 0.002).any(): return self.err('too dark to pick')
                if clip[max(0, y - r):y + r + 1, max(0, x - r):x + r + 1].any(): return self.err('clipped area')
                return self.send({'n': list(map(float, n / n.max())), 'level': float(n.max())})
            if u.path == '/api/config':
                c = conf()
                if body.get('dest') == 'beside': c['dest'] = 'beside'
                if body.get('dest') == 'folder' and c['destdir']: c['dest'] = 'folder'
                if 'sub' in body: c['sub'] = bool(body['sub'])
                if 'subname' in body: c['subname'] = folder_name(body['subname'])
                if 'folders' in body: c['folders'] = [Y.folder(f) for f in body['folders'] if f.strip()]
                save_conf(c); return self.send({'ok': True, 'subname': c['subname']})
            if u.path == '/api/find': return self.send({'paths': [find_raw(x) for x in body.get('items', [])[:200]]})      # raws and folders dropped on the page
            if u.path == '/api/choose_folder':               # native folder dialog
                p, e = Y.choose(body.get('prompt', 'Choose a folder'))
                return self.send({'path': p} if p else {'error': e} if e else {'cancelled': True})
            if u.path == '/api/choose_dest':                 # the folder DNGs are saved to
                typed = Y.folder(str(body.get('path') or '')); p, e = Y.choose('Save the DNGs in') if not typed else (typed, None) if os.path.isdir(typed) else (None, 'There is no such folder')
                if p: c = conf(); c.update(dest='folder', destdir=p); save_conf(c)
                return self.send({'path': p} if p else {'error': e} if e else {'cancelled': True})
            if u.path == '/api/reveal':
                p = os.path.realpath(body.get('path', ''))
                if not (os.path.exists(p) and (p.lower().endswith('.dng') or os.path.isdir(p) or allowed(p))):
                    return self.err('not allowed', 403)
                Y.show(p); return self.send({'ok': True})
            if u.path == '/api/install_profiles':            # copy our DCPs into Camera Raw's user profile folder (own subfolder)
                if not ACR_PROFILES: return self.err('There is no Camera Raw on this system')
                os.makedirs(ACR_PROFILES, exist_ok=True); done = []
                for p in sorted(glob.glob(os.path.join(ROOT, 'profiles', '*.dcp'))):
                    shutil.copy2(p, ACR_PROFILES); done.append(os.path.basename(p))
                return self.send({'installed': done, 'folder': Y.page(ACR_PROFILES)})
            if u.path == '/api/convert':
                c = conf(); res = []
                dcp = body.get('dcp') or None
                if dcp and dcp != 'linear' and dcp not in [p for _, p in DCPS]: return self.err('unknown dcp', 403)
                proj = body.get('proj', 'adobe')
                if proj not in PROJ_LABELS: return self.err('unknown projection', 400)
                for it in body['items']:
                    p = it['path']
                    if not allowed(p): res.append({'path': p, 'error': 'not allowed'}); continue
                    body_i = {**body, 'n': it.get('n'), 'wbname': it.get('wbname'), 'rot': it.get('rot'), 'wb': resolve_wb(p, body.get('wb', 'asshot'))}
                    if c['dest'] == 'folder' and not os.path.isdir(c['destdir']): res.append({'path': p, 'error': f"The folder {os.path.basename(c['destdir'])} is not there. Choose another"}); continue
                    dst, why = out_path(p, c, body_i)
                    if why == 'exists': res.append({'path': p, 'dst': Y.page(dst), 'skipped': 'exists'}); continue
                    wb = it.get('n') or body_i['wb']; t = time.time()
                    try:
                        meta = {k: v for k, v in options_of(body_i).items() if k not in ('opts', 'distort', 'ca', 'lens', 'pf', 'dn', 'up', 'fl', 'sh')}
                        meta.update(source=os.path.basename(p), neutral=None if it.get('n') is None else [round(x, 5) for x in it['n']])
                        dist, ca = lens_flags(body)
                        os.makedirs(os.path.dirname(dst), exist_ok=True)
                        part = dst + '.part'             # a DNG only gets its name once it is complete
                        r = F.convert(p, part, body.get('mode', 'bayer'), wb, dcp, bool(body.get('half')), proj=proj,
                                      meta=meta, distortion=dist, ca=ca,
                                      denoise=dn_of(body)[0], chroma=dn_of(body)[1], blotch=blotch_of(body), bwfilter=filter_of(body), sharpen=sharpen_of(body),
                                      rotate=int(it.get('rot') or 0) % 360, defringe=bool(body.get('defringe')), upscale='4ch' if body.get('upscale') == '4ch' else bool(body.get('upscale')),
                                      stage=lambda f, what: prog(body.get('job'), f, what))
                        os.rename(part, dst)
                        res.append({'path': p, 'dst': Y.page(dst), 'sec': round(time.time() - t, 1), 'neg': round(100 * r['neg_frac'], 2),
                                    'clip': round(100 * r['clip_frac'], 3), 'shape': list(r['shape'][:2]),
                                    'dropped': round(100 * r['lost_frac'], 1), 'model': r['model'], 'wb_K': r['wb_K']})
                    except Exception as e:
                        if os.path.exists(dst + '.part'): os.remove(dst + '.part')
                        res.append({'path': p, 'error': f'{type(e).__name__}: {e}'})
                PROG.pop(body.get('job'), None)
                return self.send({'results': res})
            return self.err('not found', 404)
        except Exception as e:
            return self.err(f'{type(e).__name__}: {e}', 500)


def make(port):
    """The server, ready to run."""
    threading.Thread(target=lambda: wbcal.calibration('adobe'), daemon=True).start()      # ready before the first photo (0.5 s)
    ThreadingHTTPServer.request_queue_size = 256      # hundreds of thumbnails are asked for at once; with the usual 5 some were dropped
    ThreadingHTTPServer.allow_reuse_address = not Y.WIN      # on Windows it would let two servers share a port
    return ThreadingHTTPServer(('127.0.0.1', port), H)


if __name__ == '__main__':
    port = int(os.environ.get('PORT', 8795)); server = make(port)
    print(f'F828 RGBE GUI on http://127.0.0.1:{port}', flush=True); server.serve_forever()
