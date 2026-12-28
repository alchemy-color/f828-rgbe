"""2x upscaling of the 3-channel image before it is written to the DNG (after denoise and purple fringing).

Model: LiteRAWFormer (MIT, github.com/Luciennnnnnn/LiteRAWFormer), a raw super-resolution network trained on DSLR raws.
It takes 4 Bayer planes (R G G B) and gives them at 2x. It was trained on planes that were each shrunk on their own, so
their colours lie closer together than on a sensor; fed a Bayer picture it does worse than bicubic. We give it every
full-size plane of the demosaiced picture instead (G twice), which beats bicubic by 0.7-1 dB (docs/TECHNICAL.md).

The network shifts very dark colours a little (red up to 4 %), so the local mean of every tile is set back to the
input's: only detail is added, colour stays. web/denoise.js upscale() is the same; change both together.
"""
import os, sys, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import neural_dn, par

_R = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODEL = next((p for d in ('web', 'docs') if os.path.isfile(p := os.path.join(_R, d, 'models', 'upscale_x2.onnx'))), os.path.join(_R, 'web', 'models', 'upscale_x2.onnx'))
TILE, OVL, BLUR = 256, 16, 9
_sess = _cpu = None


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


def feather():
    w = np.ones(2 * TILE, np.float32); k = 2 * OVL; r = np.arange(1, k + 1, dtype=np.float32) / (k + 1)
    w[:k] = r; w[-k:] = r[::-1]; return w


def tile(t):
    """(3, TILE, TILE) -> (3, 2 TILE, 2 TILE), the local mean kept."""
    from scipy.ndimage import uniform_filter
    x = np.ascontiguousarray(t[[0, 1, 1, 2]][None], np.float32); y = session().run(None, {'x': x})[0][0]
    if not np.isfinite(y).all(): y = cpu().run(None, {'x': x})[0][0]
    y = np.stack([y[0], (y[1] + y[2]) / 2, y[3]])
    d = t - y.reshape(3, TILE, 2, TILE, 2).mean((2, 4))
    return y + uniform_filter(d, (0, BLUR, BLUR), mode='nearest').repeat(2, 1).repeat(2, 2)


def upscale(rgb, progress=None):
    """rgb (H,W,3), the DNG's stored 3 channels -> (2H,2W,3) float32."""
    H, W = rgb.shape[:2]; ph, pw = max(0, TILE - H - 2 * OVL), max(0, TILE - W - 2 * OVL)
    x = np.pad(rgb.astype(np.float32), ((OVL, OVL + ph), (OVL, OVL + pw), (0, 0)), mode='reflect').transpose(2, 0, 1)
    ys, xs, f = starts(x.shape[1]), starts(x.shape[2]), feather(); wy, wx = np.zeros(2 * x.shape[1], np.float32), np.zeros(2 * x.shape[2], np.float32)
    for y in ys: wy[2 * y:2 * (y + TILE)] += f
    for z in xs: wx[2 * z:2 * (z + TILE)] += f
    acc = np.zeros((2 * x.shape[1], 2 * x.shape[2], 3), np.float32); w2 = np.outer(f, f)[..., None]; k, n = 0, len(ys) * len(xs)
    session()
    for (y, z), t in par.ahead(lambda a: (a, tile(x[:, a[0]:a[0] + TILE, a[1]:a[1] + TILE]).transpose(1, 2, 0) * w2), [(y, z) for y in ys for z in xs]):
        acc[2 * y:2 * (y + TILE), 2 * z:2 * (z + TILE)] += t; k += 1
        if progress: progress(k, n)
    o = 2 * OVL; out = acc[o:o + 2 * H, o:o + 2 * W]; wy, wx = wy[o:o + 2 * H], wx[o:o + 2 * W]
    def div(a, b): out[a:b] /= (wy[a:b, None] * wx)[..., None]
    par.rows(div, 2 * H); return out
