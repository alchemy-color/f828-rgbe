"""F828 RGBE: local web GUI to browse, preview, white-balance and convert Sony DSC-F828 .SRF raws to 3-channel DNG,
with a Tech view (estimated 4-channel sensitivities and how they become the DNG's 3 channels).
Run: python gui/server.py  ->  http://127.0.0.1:8795  (PORT env to change)"""
import io, json, os, sys, threading, time, glob, shutil, subprocess
from collections import OrderedDict
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
import numpy as np, rawpy
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import f828_to_3ch as F
import wbcal

import config
HOME = os.path.expanduser('~')
CONF_PATH = os.environ.get('F828_GUI_CONF') or os.path.join(HOME, 'Library/Application Support/F828 RGBE/gui.json')   # per-Mac settings
ACR_PROFILES = os.path.join(HOME, 'Library/Application Support/Adobe/CameraRaw/CameraProfiles/F828 RGBE 3ch')
DEFAULT = {
    'folders': [os.path.join(ROOT, f) if not os.path.isabs(os.path.expanduser(f)) else os.path.expanduser(f) for f in config.get('raw_folders')],
    'out': config.get('out_dir'),
    'beside_raw': False,            # write each DNG next to its raw instead of the output folder
    'naming': '{stem}_{opts}',      # {stem} {opts} {mode} {proj} {wb} {profile} {size} {ev} {date}
    'exists': 'number',             # number | overwrite | skip
}
DCPS = config.looks()   # (label, path): looks embedded in the DNG (Profile menu); 'Calibrated' = none
PROJ_LABELS = {'adobe': "Adobe matrix space (exact with Camera Raw + all profiles)",
               **{'rgb-' + k: f'R,G,B only, fitted for {v}' for k, v in F.OPT_LIGHTS.items()},
               **{k: f'Optimised for {v}' for k, v in F.OPT_LIGHTS.items()},
               **{'edn-' + k: f'Experimental: emerald denoise, {v}' for k, v in F.OPT_LIGHTS.items()}}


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
        L = np.interp(wl, lw, lp); S4n = S4 / (S4 @ L)[:, None]
        for k, v in d['projections'].items():
            S3 = np.array(v['P']) @ S4n; v['S3'] = (S3 / np.abs(S3).max()).round(4).tolist()
    return d


def wb_img(img, n, proj):
    """White-balanced 4ch, with the emerald direction smoothed for the edn projections (half-size data: radius / 2)."""
    w = img / n
    if (proj or '').startswith('edn-'):
        import emerald_dn as E
        w = E.denoise(w, n, E.fm_full(proj[4:]), E.RADIUS / 2)
    return w
XYZ_D50_TO_SRGB = np.array([[3.1339, -1.6169, -0.4906], [-0.9788, 1.9161, 0.0335], [0.0719, -0.2290, 1.4052]])  # Bradford-adapted


def conf():
    try: c = {**DEFAULT, **json.load(open(CONF_PATH))}
    except Exception: c = dict(DEFAULT)
    if not os.path.isabs(os.path.expanduser(c.get('out') or '')): c['out'] = DEFAULT['out']   # never a relative output path
    return c


def save_conf(c):
    os.makedirs(os.path.dirname(CONF_PATH), exist_ok=True); json.dump(c, open(CONF_PATH, 'w'), indent=1)


def allowed(path):
    p = os.path.realpath(path)
    return p.lower().endswith('.srf') and os.path.isfile(p) and any(p.startswith(os.path.realpath(f) + os.sep) for f in conf()['folders'])


_cache, _lock = OrderedDict(), threading.Lock()
def half(path):
    """Half-size exact 4ch image (no demosaic), cached."""
    with _lock:
        if path in _cache: _cache.move_to_end(path); return _cache[path]
    img, clip = F.load4(path, half=True)
    with _lock:
        _cache[path] = (img, clip)
        while len(_cache) > 4: _cache.popitem(last=False)
    return img, clip


_dncache = {}


def _fit(a, width, rot):
    """Float image resized to `width` (Lanczos, per channel) and rotated, as the preview JPEG is."""
    h, w = a.shape[:2]
    if w > width:
        H = round(h * width / w)
        a = np.stack([np.asarray(Image.fromarray(np.ascontiguousarray(a[..., c]), 'F').resize((width, H), Image.LANCZOS)) for c in range(3)], -1)
    return np.rot90(a, -(rot % 360) // 90) if rot % 360 else a


def linear(img, n, proj='adobe', width=1400, want_dn=False, key=None, rot=0):
    """The preview before exposure, for the GPU view: linear sRGB, plus the fully denoised version when asked for
    (the app blends them by the Amount), and the luminance median / 99.5th percentile that Auto exposure uses."""
    Mr, _ = wbcal.render_matrix(wbcal.calibration(proj), n)
    xyz = np.einsum('ij,hwj->hwi', Mr, wb_img(img, n, proj)); y = xyz[..., 1]
    stats = (float(np.percentile(y, 50)), float(np.percentile(y, 99.5)))
    to = lambda x: _fit(np.einsum('ij,hwj->hwi', XYZ_D50_TO_SRGB, x).astype(np.float32), width, rot)
    den = None
    if want_dn:
        import neural_dn
        k = (key, tuple(np.round(n, 5)), proj)
        if k not in _dncache:
            _dncache.clear(); _dncache[k] = neural_dn.denoise(xyz, np.eye(3), 1.0)
        den = to(_dncache[k])
    return to(xyz), den, stats


def render(img, n, proj='adobe', ev=None, width=1400, dn=0.0, key=None, rot=0):
    Mr, _ = wbcal.render_matrix(wbcal.calibration(proj), n)          # as Camera Raw renders the DNG at As Shot
    xyz = np.einsum('ij,hwj->hwi', Mr, wb_img(img, n, proj))
    if dn > 0:                                         # neural denoise preview (XYZ in, so M = I); full result cached
        import neural_dn
        k = (key, tuple(np.round(n, 5)), proj)
        if k not in _dncache:
            _dncache.clear(); _dncache[k] = neural_dn.denoise(xyz, np.eye(3), 1.0)
        xyz = xyz + dn * (_dncache[k] - xyz)
    rgb = np.einsum('ij,hwj->hwi', XYZ_D50_TO_SRGB, xyz)
    if ev is None:                                     # auto: median luminance -> 0.18, capped so highlights don't blow
        y = xyz[..., 1]; g = 0.18 / max(np.percentile(y, 50), 1e-4); g = min(g, 0.98 / max(np.percentile(y, 99.5), 1e-4))
        ev = float(np.log2(g))
    rgb = np.clip(rgb * 2 ** ev, 0, 1)
    rgb = np.where(rgb <= 0.0031308, 12.92 * rgb, 1.055 * rgb ** (1 / 2.4) - 0.055)
    im = Image.fromarray((rgb * 255 + .5).astype(np.uint8))
    if im.width > width: im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
    if rot % 360: im = im.transpose({90: Image.ROTATE_270, 180: Image.ROTATE_180, 270: Image.ROTATE_90}[rot % 360])
    b = io.BytesIO(); im.save(b, 'JPEG', quality=88); return b.getvalue(), ev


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
    wbi = wb_img(img, n, proj); v3 = np.einsum('ij,hwj->hwi', P, wbi)
    raw = img.reshape(-1, 4)
    return {
        'neutral': n.round(4).tolist(), 'wb_gains': (1 / n).round(3).tolist(), 'wb_K': T,
        'wb_setting': wb if isinstance(wb, str) else 'grey picked', 'camera_wb': wbcal.exif_wb(path) or 'auto / unknown',
        'clip_%': [round(100 * float((raw[:, c] >= 0.97).mean()), 3) for c in range(4)],
        'mean_level_%': [round(100 * float(raw[:, c].mean()), 2) for c in range(4)],
        'p99_level_%': [round(100 * float(np.percentile(raw[:, c], 99)), 1) for c in range(4)],
        'negative_%': round(100 * float((v3 < 0).any(-1).mean()), 2),
        'dropped_variance_%': round(100 * F.dropped_variance(wbi, P), 1),
        'null_vector': np.linalg.svd(P)[2][-1].round(3).tolist(),
        'P': P.round(4).tolist(), 'M': M.round(4).tolist(), 'model': 'Sony DSC-F828 3ch' + suf,
        'noise_gain': round(float(np.linalg.norm(Mr)), 3), 'size_half': list(img.shape[:2]),
    }


def dcp_slug(path):
    if not path: return 'calibrated'
    if path == 'linear': return 'calibrated-linear'
    lab = next((l for l, p in DCPS if p == path), os.path.basename(path))
    return lab.split(' (')[0].lower().replace(' ', '-')


def options_of(body):
    """The conversion options as short tokens, in a fixed order (file names + the DNG's ImageDescription)."""
    ev = float(body.get('ev') or 0)
    o = {'mode': body.get('mode', 'bayer'), 'proj': body.get('proj', 'adobe') or 'adobe',
         'wb': (body.get('wbname') or 'grey') if body.get('n') is not None else (body.get('wb') or 'daylight'),
         'profile': dcp_slug(body.get('dcp')), 'size': 'half' if body.get('half') else 'full',
         'ev': f'{ev:+.1f}EV' if ev else '', 'lens': 'lens' if body.get('lens', False) else '',
         'dn': f"nr{round(100 * float(body.get('denoise') or 0))}" if float(body.get('denoise') or 0) > 0 else ''}
    o['opts'] = '_'.join(v for v in (o['mode'], o['proj'], o['wb'], o['profile'], o['size'], o['lens'], o['dn'], o['ev']) if v)
    return o


def out_path(src, c, body):
    stem = os.path.splitext(os.path.basename(src))[0]
    folder = os.path.dirname(src) if c.get('beside_raw') else c['out']
    date = time.strftime('%Y%m%d', time.localtime(os.stat(src).st_mtime))
    try:
        name = (c.get('naming') or '{stem}_{opts}').format(stem=stem, date=date, **options_of(body))
    except (KeyError, IndexError, ValueError):
        name = stem
    name = ''.join(ch for ch in name if ch not in '/:\0').strip() or stem
    p = os.path.join(folder, name + '.dng')
    if os.path.exists(p):
        if c.get('exists') == 'skip': return p, 'skip'
        if c.get('exists') == 'number':
            i = 2
            while os.path.exists(os.path.join(folder, f'{name}-{i}.dng')): i += 1
            p = os.path.join(folder, f'{name}-{i}.dng')
    return p, None


def osa_choose(prompt):
    prompt = prompt.replace('"', "'")
    r = subprocess.run(['osascript', '-e', f'POSIX path of (choose folder with prompt "{prompt}")'], capture_output=True, text=True, timeout=600)
    return r.stdout.strip().rstrip('/') if r.returncode == 0 else None


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def send(self, body, ctype='application/json', code=200, extra=None):
        if not isinstance(body, (bytes, bytearray)): body = json.dumps(body).encode()
        self.send_response(code); self.send_header('Content-Type', ctype); self.send_header('Content-Length', len(body))
        self.send_header('Cache-Control', 'no-store')
        for k, v in (extra or {}).items(): self.send_header(k, v)
        self.end_headers(); self.wfile.write(body)

    def err(self, msg, code=400): self.send({'error': msg}, code=code)

    def do_GET(self):
        u = urlparse(self.path); q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if u.path in ('/', '/index.html'):
                return self.send(open(os.path.join(HERE, 'index.html'), 'rb').read(), 'text/html; charset=utf-8')
            if u.path in ('/icon.svg', '/favicon.ico'):
                return self.send(open(os.path.join(HERE, 'icon.svg'), 'rb').read(), 'image/svg+xml', extra={'Cache-Control': 'max-age=3600'})
            if u.path == '/api/config':
                c = conf(); has_ssf = os.path.isfile(F.SSF_JSON)
                return self.send({**c, 'dcps': [{'label': l, 'path': p, 'ok': os.path.isfile(p)} for l, p in DCPS],
                                  'folders_ok': [os.path.isdir(f) for f in c['folders']],
                                  'projections': [{'key': k, 'label': v} for k, v in PROJ_LABELS.items() if k == 'adobe' or has_ssf],
                                  'acr_profiles': ACR_PROFILES, 'acr_installed': os.path.isdir(ACR_PROFILES),
                                  'denoise_ok': __import__('neural_dn').available(),
                                  'n_profiles': len(glob.glob(os.path.join(ROOT, 'profiles', '*.dcp')))})
            if u.path == '/api/list':
                c = conf(); out = []
                for f in c['folders']:
                    for p in glob.glob(os.path.join(glob.escape(f), '**', '*.[sS][rR][fF]'), recursive=True):
                        st = os.stat(p); stem = os.path.splitext(os.path.basename(p))[0]
                        od = os.path.dirname(p) if c.get('beside_raw') else c['out']
                        done = bool(glob.glob(os.path.join(glob.escape(od), glob.escape(stem) + '*.dng')))
                        out.append({'path': p, 'name': os.path.basename(p), 'folder': os.path.relpath(os.path.dirname(p), f),
                                    'root': os.path.basename(f), 'mtime': st.st_mtime, 'size': st.st_size, 'done': done})
                out.sort(key=lambda d: (d['root'], d['folder'], d['name']))
                return self.send(out)
            if u.path == '/api/thumb':
                if not allowed(q.get('path', '')): return self.err('not allowed', 403)
                with rawpy.imread(q['path']) as r:
                    t = r.extract_thumb()
                if t.format == rawpy.ThumbFormat.JPEG:
                    return self.send(t.data, 'image/jpeg', extra={'Cache-Control': 'max-age=3600'})
                b = io.BytesIO(); Image.fromarray(t.data).save(b, 'JPEG'); return self.send(b.getvalue(), 'image/jpeg')
            if u.path == '/api/preview':
                if not allowed(q.get('path', '')): return self.err('not allowed', 403)
                img, _ = half(q['path']); n = neutral_for(img, wb_of(q))
                jpg, ev = render(img, n, q.get('proj', 'adobe'), float(q['ev']) if q.get('ev') not in (None, '', 'auto') else None,
                                 dn=min(1.0, max(0.0, float(q.get('dn') or 0))), key=q['path'], width=int(q.get('w') or 1400), rot=int(q.get('rot') or 0))
                return self.send(jpg, 'image/jpeg', extra={'X-EV': f'{ev:.2f}', 'X-Full-W': str((img.shape[0] if int(q.get('rot') or 0) % 180 else img.shape[1]) * 2), 'X-Neutral': ','.join(f'{v:.4f}' for v in n)})
            if u.path == '/api/linear':                  # GPU preview: float16 RGB (base, then denoised), drawn by the app
                if not allowed(q.get('path', '')): return self.err('not allowed', 403)
                img, _ = half(q['path']); n = neutral_for(img, wb_of(q)); rot = int(q.get('rot') or 0)
                base, den, (med, hi) = linear(img, n, q.get('proj', 'adobe'), int(q.get('w') or 1400), q.get('dn') == '1', q['path'], rot)
                body = base.astype('<f2').tobytes() + (den.astype('<f2').tobytes() if den is not None else b'')
                return self.send(body, 'application/octet-stream', extra={'X-W': str(base.shape[1]), 'X-H': str(base.shape[0]), 'X-DN': '1' if den is not None else '0',
                                 'X-Med': f'{med:.6g}', 'X-Hi': f'{hi:.6g}', 'X-Full-W': str((img.shape[0] if rot % 180 else img.shape[1]) * 2),
                                 'X-Neutral': ','.join(f'{v:.4f}' for v in n)})
            if u.path == '/api/info':                    # EXIF for the loupe overlay (exiftool, cached)
                p = q.get('path', '')
                if not allowed(p): return self.err('not allowed', 403)
                if p not in _info:
                    try:
                        j = json.loads(subprocess.run(['exiftool', '-j', '-n', '-Make', '-Model', '-ExposureTime', '-FNumber', '-ISO', '-FocalLength',
                                                       '-FocalLengthIn35mmFormat', '-ExposureCompensation', '-DateTimeOriginal', '-ExposureProgram#', '-ExposureProgram',
                                                       '-MeteringMode', '-WhiteBalance', '-Flash', '-ImageWidth', '-ImageHeight', p],
                                                      capture_output=True, text=True, timeout=20).stdout)[0]
                    except Exception:
                        j = {}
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
            if u.path == '/api/tech':
                return self.send(tech_data())
            return self.err('not found', 404)
        except Exception as e:
            return self.err(f'{type(e).__name__}: {e}', 500)

    def do_POST(self):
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
                for k in ('beside_raw', 'naming', 'exists'):
                    if k in body: c[k] = body[k]
                if 'out' in body:
                    o = os.path.expanduser(body['out'].strip())
                    if not os.path.isabs(o): return self.err('Output folder must be a full path (e.g. ~/Pictures/F828 DNG) or use Choose…')
                    c['out'] = o
                if 'folders' in body: c['folders'] = [os.path.expanduser(f.strip()) for f in body['folders'] if f.strip()]
                save_conf(c); return self.send({'ok': True})
            if u.path == '/api/choose_folder':               # native macOS folder dialog on this Mac
                p = osa_choose(body.get('prompt', 'Choose a folder'))
                return self.send({'path': p} if p else {'cancelled': True})
            if u.path == '/api/reveal':
                p = os.path.realpath(body.get('path', ''))
                if not (os.path.exists(p) and (p.lower().endswith('.dng') or os.path.isdir(p) or allowed(p))):
                    return self.err('not allowed', 403)
                subprocess.run(['open', '-R', p] if os.path.isfile(p) else ['open', p]); return self.send({'ok': True})
            if u.path == '/api/install_profiles':            # copy our DCPs into Camera Raw's user profile folder (own subfolder)
                os.makedirs(ACR_PROFILES, exist_ok=True); done = []
                for p in sorted(glob.glob(os.path.join(ROOT, 'profiles', '*.dcp'))):
                    shutil.copy2(p, ACR_PROFILES); done.append(os.path.basename(p))
                return self.send({'installed': done, 'folder': ACR_PROFILES})
            if u.path == '/api/convert':
                c = conf(); res = []
                dcp = body.get('dcp') or None
                if dcp and dcp != 'linear' and dcp not in [p for _, p in DCPS]: return self.err('unknown dcp', 403)
                proj = body.get('proj', 'adobe')
                if proj not in PROJ_LABELS: return self.err('unknown projection', 400)
                for it in body['items']:
                    p = it['path']
                    if not allowed(p): res.append({'path': p, 'error': 'not allowed'}); continue
                    body_i = {**body, 'n': it.get('n'), 'wbname': it.get('wbname'), 'wb': resolve_wb(p, body.get('wb', 'asshot'))}
                    dst, why = out_path(p, c, body_i)
                    if why == 'skip': res.append({'path': p, 'dst': dst, 'skipped': 'exists'}); continue
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    wb = it.get('n') or body_i['wb']; t = time.time()
                    try:
                        meta = {k: v for k, v in options_of(body_i).items() if k not in ('opts', 'ev')}
                        meta.update(source=os.path.basename(p), neutral=None if it.get('n') is None else [round(x, 5) for x in it['n']])
                        r = F.convert(p, dst, body.get('mode', 'bayer'), wb, dcp, bool(body.get('half')), proj=proj,
                                      ev=float(body.get('ev') or 0), meta=meta, lens=bool(body.get('lens', False)),
                                      denoise=min(1.0, max(0.0, float(body.get('denoise') or 0))),
                                      rotate=int(it.get('rot') or 0) % 360)
                        res.append({'path': p, 'dst': dst, 'sec': round(time.time() - t, 1), 'neg': round(100 * r['neg_frac'], 2),
                                    'clip': round(100 * r['clip_frac'], 3), 'shape': list(r['shape'][:2]),
                                    'dropped': round(100 * r['lost_frac'], 1), 'model': r['model'], 'wb_K': r['wb_K']})
                    except Exception as e:
                        res.append({'path': p, 'error': f'{type(e).__name__}: {e}'})
                return self.send({'results': res})
            return self.err('not found', 404)
        except Exception as e:
            return self.err(f'{type(e).__name__}: {e}', 500)


if __name__ == '__main__':
    port = int(os.environ.get('PORT', 8795))
    print(f'F828 RGBE GUI on http://127.0.0.1:{port}', flush=True)
    ThreadingHTTPServer(('127.0.0.1', port), H).serve_forever()
