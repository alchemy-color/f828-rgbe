"""Neural denoise for the 3-channel image, before it is written to the DNG.

Model: darktable's "rawdenoise-nind" (UtNet2 trained on RawNIND, B. Brummer / UCLouvain, GPL-3.0), linear variant:
lin Rec.2020 in and out, 512x512 tiles, arbitrary output gain ("match_gain"). Downloaded from
github.com/darktable-org/darktable-ai release-5.6.0 (rawdenoise-nind.dtmodel, sha256 d71b5f1e...), unpacked to
MODEL_DIR by scripts/get_model.py. Runs on onnxruntime: the graphics chip on a Mac (Core ML), else the CPU.

The converter hands over the white-balanced 3ch camera image and its ForwardMatrix M (camera -> XYZ D50); we go to
lin Rec.2020, denoise in overlapping tiles with feathered seams, match the gain per channel, go back to camera space
and blend with the original by `amount` (0..1), like Lightroom's Denoise amount.
"""
import importlib.util, os, sys, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config

MODEL_DIR = os.path.join(config.get('models_dir'), 'rawdenoise-nind')      # scripts/get_model.py puts it there
# the online app's copy is the same file, so it is used when get_model.py was not run
MODEL = next((p for p in [os.path.join(MODEL_DIR, 'model_linear.onnx')] + [os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), d, 'models',
              'model_linear.onnx') for d in ('web', 'docs')] if os.path.isfile(p)), os.path.join(MODEL_DIR, 'model_linear.onnx'))
LIB = os.path.join(config.get('models_dir'), 'pylib')    # onnxruntime may live here (pip install --target) instead of in the Python itself
if os.path.isdir(LIB) and LIB not in sys.path: sys.path.append(LIB)
TILE, OVL = 512, 48
# XYZ (D50) -> lin Rec.2020 (D65), Bradford adaptation
BRAD_D50_D65 = np.array([[0.9555766, -0.0230393, 0.0631636], [-0.0282895, 1.0099416, 0.0210077], [0.0122982, -0.0204830, 1.3299098]])
XYZ_2020 = np.array([[1.7166512, -0.3556708, -0.2533663], [-0.6666844, 1.6164812, 0.0157685], [0.0176399, -0.0427706, 0.9421031]])
_sess = _cpu = None


def missing():
    """What stops the denoise from running: '', 'model' or 'onnxruntime'."""
    if not os.path.isfile(MODEL): return 'model'
    return '' if importlib.util.find_spec('onnxruntime') else 'onnxruntime'


def available():
    return not missing()


def session():
    global _sess
    if _sess is None:
        import onnxruntime as ort
        o = ort.SessionOptions(); o.log_severity_level = 3
        # Macs: the graphics chip through Core ML, as an ML Program (its older NeuralNetwork format returns NaN with this model)
        if 'CoreMLExecutionProvider' in ort.get_available_providers() and os.environ.get('F828_DN') != 'cpu':
            try: _sess = ort.InferenceSession(MODEL, o, providers=[('CoreMLExecutionProvider', {'ModelFormat': 'MLProgram', 'MLComputeUnits': 'CPUAndGPU'}), 'CPUExecutionProvider'])
            except Exception: pass
        _sess = _sess or cpu()
    return _sess


def cpu():
    global _cpu
    if _cpu is None:
        import onnxruntime as ort
        o = ort.SessionOptions(); o.log_severity_level = 3; _cpu = ort.InferenceSession(MODEL, o, providers=['CPUExecutionProvider'])
    return _cpu


def _feather(n, ovl):
    w = np.ones(n, np.float32); r = np.linspace(0, 1, ovl + 2, dtype=np.float32)[1:-1]
    w[:ovl] = r; w[-ovl:] = r[::-1]; return w


def run(rgb, progress=None):
    """rgb (H,W,3) lin Rec.2020 -> denoised, same gain (per-channel mean matched)."""
    s = session(); name = s.get_inputs()[0].name
    H, W, _ = rgb.shape
    ph, pw = max(0, TILE - H), max(0, TILE - W)
    x = np.pad(rgb, ((0, ph), (0, pw), (0, 0)), mode='reflect') if ph or pw else rgb
    Hp, Wp = x.shape[:2]; step = TILE - 2 * OVL
    ys = list(range(0, max(1, Hp - TILE) + 1, step)); xs = list(range(0, max(1, Wp - TILE) + 1, step))
    if ys[-1] != Hp - TILE: ys.append(Hp - TILE)
    if xs[-1] != Wp - TILE: xs.append(Wp - TILE)
    acc = np.zeros_like(x, np.float32); wsum = np.zeros(x.shape[:2], np.float32)
    wt = np.outer(_feather(TILE, OVL), _feather(TILE, OVL))
    k, n = 0, len(ys) * len(xs)
    def tile(at):
        y, xx = at; t = np.ascontiguousarray(x[y:y + TILE, xx:xx + TILE].transpose(2, 0, 1)[None], np.float32)
        o = s.run(None, {name: t})[0][0].transpose(1, 2, 0)
        if not np.isfinite(o).all(): o = cpu().run(None, {name: t})[0][0].transpose(1, 2, 0)      # never a hole in the photo
        ti = t[0].transpose(1, 2, 0)                    # gain match per tile and channel (model gain is arbitrary)
        g = (ti.mean((0, 1)) + 1e-6) / (o.mean((0, 1)) + 1e-6); return y, xx, o * g * wt[..., None]
    import par
    for y, xx, o in par.ahead(tile, [(y, xx) for y in ys for xx in xs]):
        acc[y:y + TILE, xx:xx + TILE] += o; wsum[y:y + TILE, xx:xx + TILE] += wt; k += 1
        if progress: progress(k, n)
    return (acc / wsum[..., None])[:H, :W]


def keep_detail(x, d):
    """The model also smooths fine texture. What it removed is put back where it is clearly more than noise: where its
    local energy (with that of the denoised picture's own texture) stands above the noise at that brightness, measured in
    the photo's smoothest places. Smooth areas stay clean. x, d: lin Rec.2020 before and after. (web/denoise.js has the same)"""
    from scipy.ndimage import uniform_filter1d
    import par
    H, W = x.shape[:2]; lum = np.array([0.2627, 0.6780, 0.0593], np.float32)
    def box(v, n):
        t, o = np.empty((H, W), np.float32), np.empty((H, W), np.float32)
        par.rows(lambda a, b: uniform_filter1d(v[:, a:b], n, axis=0, mode='nearest', output=t[:, a:b]), W)
        par.rows(lambda a, b: uniform_filter1d(t[a:b], n, axis=1, mode='nearest', output=o[a:b]), H); return o
    x = x.astype(np.float32, copy=False); d = d.astype(np.float32, copy=False); r = x - d; rY, Y = r @ lum, d @ lum
    E, h = box(rY * rY, 5), Y - box(Y, 5); T = box(h * h, 5)      # energy removed, texture kept
    lo = max(float(np.percentile(Y[::7, ::7], 1)), 1e-4); level = lambda v: np.clip(2 * np.log2(np.maximum(v, lo) / lo), 0, 40)
    b, e, t = (v[::3, ::3].ravel() for v in (level(Y).astype(int), E, T)); at, noise = [], []      # per half stop
    for k in range(41):
        m = b == k
        if m.sum() > 300: at.append(k + 0.5); noise.append(np.median(e[m][t[m] <= np.percentile(t[m], 20)]))
    if not at: return d
    w = np.empty((H, W), np.float32)
    def go(i, j): q = np.clip(((E[i:j] + 0.5 * T[i:j]) / np.maximum(np.interp(level(Y[i:j]), at, noise), 1e-12) - 1.5) / 2.5, 0, 1); w[i:j] = q * q * (3 - 2 * q)
    par.rows(go, H); w = box(w, 3); out = np.empty_like(d)
    def put(i, j): out[i:j] = d[i:j] + w[i:j, :, None] * (0.25 * rY[i:j, :, None] + 0.75 * r[i:j])      # colour noise a little less
    par.rows(put, H); return out


LUM = np.array([0.25, 0.65, 0.1], np.float32)        # brightness of the white-balanced 3 channels; gui/index.html and scripts/decoder.py use the same


def blend(a, b, luma, chroma):
    """a -> b: the change in brightness (the same on all three channels) by luma, the rest by chroma."""
    import par
    out = np.empty(a.shape, np.result_type(a, b))
    def go(i, j): d = b[i:j] - a[i:j]; out[i:j] = a[i:j] + chroma * d + (luma - chroma) * (d @ LUM)[..., None]
    par.rows(go, len(a)); return out


def denoise(cam_wb, M, amount=1.0, progress=None, chroma=None):
    """cam_wb (H,W,3): white-balanced 3ch camera values (white = 1,1,1), M: camera -> XYZ D50.
    Returns denoised cam_wb, blended with the input by amount; chroma: its own amount for the colour noise (None = amount)."""
    if chroma is None: chroma = amount
    if amount <= 0 and chroma <= 0: return cam_wb
    A = XYZ_2020 @ BRAD_D50_D65 @ M
    rgb = np.einsum('ij,hwj->hwi', A.astype(np.float32), cam_wb.astype(np.float32))
    scale = max(np.percentile(rgb[..., 1], 99.5), 1e-3)  # bring the bright end near 1, like a normalised raw
    d = keep_detail(rgb / scale, run(rgb / scale, progress)) * scale
    out = np.einsum('ij,hwj->hwi', np.linalg.inv(A).astype(np.float32), d)
    if chroma != amount: return blend(cam_wb, out, amount, chroma)
    return out if amount >= 1 else cam_wb + amount * (out - cam_wb)
