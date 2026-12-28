"""4-channel 2x decoder: the raw mosaic (R G B E as the sensor recorded them) -> the DNG's 3 channels at 2x.

One small network does demosaic, denoise and 2x together. It was trained on simulated F828 raws (lens and anti-alias blur
and noise matched to real SRFs, ISO 64 to 800; docs/TECHNICAL.md), is told how noisy the photo is, and adds detail to a bicubic 2x of our own
demosaic, so colour stays. It only knows the 'adobe' projection. The model comes with the online app
(web/models/, docs/models/ in the repo); a copy in models_dir/decoder goes first, for trying a new one.

luma, chroma (0..1, as the app's sliders): how much of the brightness and the colour noise the network took out of smooth areas
stays out. What is put back below 1 leaves edges alone."""
import os, sys, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config, neural_dn, par

MODEL = os.path.join(config.get('models_dir'), 'decoder', 'decoder_x2.onnx')
MODEL = next((p for p in [MODEL] + [os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), d, 'models', 'decoder_x2.onnx') for d in ('web', 'docs')] if os.path.isfile(p)), MODEL)
NAME = '4-channel decoder 3'                           # written in the DNG; change it when decoder_x2.onnx is replaced (2: tex30, 2026-12-27; 3: ISO 64-800, 2026-12-28)
TILE, OVL, LUM = 576, 32, neural_dn.LUM                # tile and overlap in sensor pixels, even
ISOS, FULL, READ = (64, 100, 200, 400, 800), (7625, 5284, 2856, 1554, 898), (.0008, .00117, .0022, .0042, .0080)      # measured: electrons at clip; read noise, share of clip
_sess = _cpu = None


def noise(iso, slow=False):
    """-> electrons at clip, read noise (share of clip). slow: 1/25 s and longer, where the camera takes a dark frame off."""
    at = lambda v: float(2 ** np.interp(np.log2(iso), np.log2(ISOS), np.log2(v))); return at(FULL), at(READ) * (2 ** .5 if slow else 1)


def level(iso, slow=False):
    """What the network is told: 0, 0 at ISO 64."""
    f, r = noise(iso, slow); return np.array([[np.log2(FULL[0] / f), np.log2(r / READ[0])]], np.float32) / 3


def luma_at(iso):
    """Where Luma starts, 0..1: at most 80, where the simulated and real photos match best; high ISO keeps some of its grain (as lumaAt in web/convert.js)."""
    return min(.8, 5 * np.floor(np.interp(np.log2(iso / 64), [0, .644, 1.644, 2.644, 3.644], [1, .92, .82, .72, .65]) * 20 + .5) / 100)


def missing():
    """What stops it from running: '', 'model' or 'onnxruntime'."""
    if not os.path.isfile(MODEL): return 'model'
    return 'onnxruntime' if neural_dn.missing() == 'onnxruntime' else ''


def _open(gpu):
    import onnxruntime as ort
    o = ort.SessionOptions(); o.log_severity_level = 3
    p = [('CoreMLExecutionProvider', {'ModelFormat': 'MLProgram', 'MLComputeUnits': 'CPUAndGPU'})] if gpu else []
    return ort.InferenceSession(MODEL, o, providers=p + ['CPUExecutionProvider'])


def cpu():
    global _cpu
    if _cpu is None: _cpu = _open(False)
    return _cpu


def session():
    global _sess
    if _sess is None:
        import onnxruntime as ort
        if 'CoreMLExecutionProvider' in ort.get_available_providers() and os.environ.get('F828_DN') != 'cpu':
            try: _sess = _open(True)
            except Exception: pass
        _sess = _sess or cpu()
    return _sess


def starts(n):
    s = list(range(0, n - TILE + 1, TILE - 2 * OVL))
    return s if s[-1] == n - TILE else s + [n - TILE]


def double(a, order=1):
    """(h, w, c) -> (2h, 2w, c), pixel centres kept."""
    from scipy.ndimage import map_coordinates
    h, w, k = a.shape; out = np.empty((2 * h, 2 * w, k), np.float32); X = (np.arange(2 * w) - .5) / 2
    src = [a[..., c].astype(np.float32) for c in range(k)]
    if order > 1:
        from scipy.ndimage import spline_filter
        src = par.each(lambda c: spline_filter(src[c], order, output=np.float32, mode='nearest'), range(k))
    def go(i, j):
        at = np.meshgrid((np.arange(i, j) - .5) / 2, X, indexing='ij')
        for c in range(k): out[i:j, :, c] = map_coordinates(src[c], at, order=order, mode='nearest', prefilter=False)
    par.rows(go, 2 * h); return out


def put_back(o, a, luma, chroma, iso=64, slow=False):
    """o: decoded (2h, 2w, 3), a: plain demosaic (h, w, 3), both white-balanced."""
    from scipy.ndimage import uniform_filter1d
    f, d = noise(iso, slow); h, w = a.shape[:2]; r, Y, y, m = np.empty((h, w, 3), np.float32), *(np.empty((h, w), t) for t in (np.float32, np.float32, np.float64))
    def box(v):                                            # scipy's uniform_filter(5), shared among the cores
        s, q = np.empty((h, w)), np.empty((h, w))
        par.rows(lambda i, j: uniform_filter1d(v[:, i:j].astype(np.float64), 5, axis=0, mode='nearest', output=s[:, i:j]), w)
        par.rows(lambda i, j: uniform_filter1d(s[i:j], 5, axis=1, mode='nearest', output=q[i:j]), h); return q
    def gone(i, j): low = o[2 * i:2 * j].reshape(j - i, 2, w, 2, 3).mean((1, 3)); r[i:j] = a[i:j] - low; Y[i:j] = low @ LUM; y[i:j] = r[i:j] @ LUM
    par.rows(gone, h); q = box(Y)
    def sq(i, j): m[i:j] = (Y[i:j] - q[i:j]) ** 2
    par.rows(sq, h); c2 = box(m)                           # near edges the difference is blur, not grain
    def part(i, j): g = 1 / (1 + np.maximum(c2[i:j], 0) / (6.25 * (np.maximum(Y[i:j], 1e-4) / f + d * d))); v = y[i:j, :, None]; r[i:j] = ((1 - luma) * v + (1 - chroma) * (r[i:j] - v)) * g[..., None]
    par.rows(part, h); r = double(r, 3); out = np.empty_like(o)
    def add(i, j): out[i:j] = o[i:j] + r[i:j]
    par.rows(add, 2 * h); return out


def decode(norm, img, col, n, cal, luma=1.0, chroma=1.0, box=None, progress=None, blotch=0.0, iso=64, slow=False):
    """norm: (H, W) mosaic, black 0, clip 1; img: its demosaic (H, W, 4); col: colours of the first 2x2 cell; n: scene neutral;
    cal: wbcal.calibration('adobe'); box: (y0, y1, x0, x1), even sensor pixels, to decode only that part.
    -> (2H, 2W, 3) float32 in the DNG's stored channels, P (raw / n_ref)."""
    P, n = np.asarray(cal['P'], np.float32), np.asarray(n, np.float32); g = n / np.asarray(cal['n_ref'], np.float32); w = P @ g
    H, W = (s // 2 * 2 for s in norm.shape); y0, y1, x0, x1 = box or (0, H, 0, W); M = (128 if blotch > 0 else 2 * OVL) if box else 0
    a, b, c, d = max(0, y0 - M), min(H, y1 + M), max(0, x0 - M), min(W, x1 + M); h, k = b - a, d - c
    e = np.empty((h, k, 3), np.float32); A = (P / np.asarray(cal['n_ref'], np.float32) / w[:, None]).astype(np.float32)
    def mix(i, j): e[i:j] = img[a + i:a + j, c:d] @ A.T
    par.rows(mix, h)
    pad = lambda s: (OVL, OVL + max(0, TILE - s - 2 * OVL)); ph, pw = pad(h), pad(k)
    if ph[1] >= h or pw[1] >= k: raise ValueError('part too small')           # reflection keeps the 2x2 pattern in step
    m = np.pad(norm[a:b, c:d], (ph, pw), mode='reflect'); E = np.pad(e, (ph, pw, (0, 0)), mode='reflect').transpose(2, 0, 1)
    at = {int(col[y, x]): (y, x) for y in (0, 1) for x in (0, 1)}; cell = np.stack([m[at[q][0]::2, at[q][1]::2] / n[q] for q in range(4)]).astype(np.float32)
    f = np.ones(2 * TILE, np.float32); q = 2 * OVL; f[:q] = np.arange(1, q + 1, dtype=np.float32) / (q + 1); f[-q:] = f[:q][::-1]
    ys, xs = starts(m.shape[0]), starts(m.shape[1]); wy, wx = np.zeros(2 * m.shape[0], np.float32), np.zeros(2 * m.shape[1], np.float32)
    for y in ys: wy[2 * y:2 * (y + TILE)] += f
    for x in xs: wx[2 * x:2 * (x + TILE)] += f
    acc = np.zeros((2 * m.shape[0], 2 * m.shape[1], 3), np.float32); w2 = np.outer(f, f)[..., None]; i = 0; lv = level(iso, slow)
    session()
    def tile(at):
        y, x = at; t = {'l': lv, 'm': np.ascontiguousarray(cell[None, :, y // 2:(y + TILE) // 2, x // 2:(x + TILE) // 2]), 'd': np.ascontiguousarray(E[None, :, y:y + TILE, x:x + TILE])}
        r = session().run(None, t)[0][0]
        if not np.isfinite(r).all(): r = cpu().run(None, t)[0][0]
        return y, x, r.transpose(1, 2, 0) * w2
    for y, x, r in par.ahead(tile, [(y, x) for y in ys for x in xs]):
        acc[2 * y:2 * (y + TILE), 2 * x:2 * (x + TILE)] += r; i += 1
        if progress: progress(i, len(ys) * len(xs))
    out = acc[q:q + 2 * h, q:q + 2 * k]; wy, wx = wy[q:q + 2 * h], wx[q:q + 2 * k]
    def div(i, j): out[i:j] /= (wy[i:j, None] * wx)[..., None]
    par.rows(div, 2 * h)
    if luma < 1 or chroma < 1: out = put_back(out, e, luma, chroma, iso, slow)
    if blotch > 0:                                         # on what the network left, plus what was just put back
        import blotch as B
        out = B.reduce(out, n, cal, blotch, iso, [d + (1 - chroma) * (r - d) for r, d in zip(B.RAW, B.DECODED)], 2, slow=slow)
    return (out[2 * (y0 - a):2 * (y1 - a), 2 * (x0 - c):2 * (x1 - c)] * w).astype(np.float32)
