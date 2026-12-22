"""Neural denoise for the 3-channel image, before it is written to the DNG.

Model: darktable's "rawdenoise-nind" (UtNet2 trained on RawNIND, B. Brummer / UCLouvain, GPL-3.0), linear variant:
lin Rec.2020 in and out, 512x512 tiles, arbitrary output gain ("match_gain"). Downloaded from
github.com/darktable-org/darktable-ai release-5.6.0 (rawdenoise-nind.dtmodel, sha256 d71b5f1e...), unpacked to
MODEL_DIR by scripts/get_model.py. Runs on onnxruntime, CPU (Core ML gives NaN).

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
_sess = None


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
        # CPU only: Core ML (FP16 on GPU / ANE) returns NaN with this model, as darktable notes for its Bayer variant
        _sess = ort.InferenceSession(MODEL, o, providers=['CPUExecutionProvider'])
    return _sess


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
    for y in ys:
        for xx in xs:
            t = np.ascontiguousarray(x[y:y + TILE, xx:xx + TILE].transpose(2, 0, 1)[None], np.float32)
            o = s.run(None, {name: t})[0][0].transpose(1, 2, 0)
            ti = t[0].transpose(1, 2, 0)                # gain match per tile and channel (model gain is arbitrary)
            g = (ti.mean((0, 1)) + 1e-6) / (o.mean((0, 1)) + 1e-6)
            acc[y:y + TILE, xx:xx + TILE] += o * g * wt[..., None]; wsum[y:y + TILE, xx:xx + TILE] += wt
            k += 1
            if progress: progress(k, n)
    return (acc / wsum[..., None])[:H, :W]


def denoise(cam_wb, M, amount=1.0, progress=None):
    """cam_wb (H,W,3): white-balanced 3ch camera values (white = 1,1,1), M: camera -> XYZ D50.
    Returns denoised cam_wb, blended with the input by amount."""
    if amount <= 0: return cam_wb
    A = XYZ_2020 @ BRAD_D50_D65 @ M
    rgb = np.einsum('ij,hwj->hwi', A.astype(np.float32), cam_wb.astype(np.float32))
    scale = max(np.percentile(rgb[..., 1], 99.5), 1e-3)  # bring the bright end near 1, like a normalised raw
    d = run(rgb / scale, progress) * scale
    out = np.einsum('ij,hwj->hwi', np.linalg.inv(A).astype(np.float32), d)
    return out if amount >= 1 else cam_wb + amount * (out - cam_wb)
