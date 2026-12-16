"""Emerald denoising ("edn") projection.

The colour gain of the 4th (emerald) channel needs a high-gain matrix (large G-E difference), which amplifies noise.
Here the high-gain matrix FM_full (fitted on the estimated curves, no noise limit) is used for colour, but the one
chroma direction it amplifies most is taken from an edge-aware smoothed copy of the image:

  x      = raw 4ch (white balance not applied; sensor noise ~ equal per channel)
  u      = unit 4-vector, orthogonal to the neutral n (so greys have c = 0), with the largest gain of FM_full diag(1/n)
  c      = u . x          (a chroma signal: mostly G - E)
  x~     = x + u (smooth(c) - c)     smooth = guided filter, guide = luminance (keeps colour edges at luminance edges)
  output = FM_full diag(1/n) x~      stored in the DNG through Adobe's M, so the DNG is P_eff = inv(M_adobe) FM_full

Fine detail and luminance noise come from the other three directions; only that one chroma direction is low-passed.
"""
import json, os
import numpy as np
from scipy.ndimage import uniform_filter
import f828_to_3ch as F

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, 'results', 'emerald_dn.json')   # v2: lam = 0
RADIUS = 6            # guided-filter radius in full-size pixels (half size: 3)
EPS = 1e-3            # guided-filter edge threshold (guide = luminance scaled to its 99th percentile)


def fm_full(key='daylight'):
    """Unconstrained white-preserving 3x4 fit on the public reflectances under the light `key` (simulated dE ~0.3-0.6
    vs ~0.7-1.0 for R,G,B only; noise gain ~3.8 vs 2.4 for Adobe's: the reason for the smoothing)."""
    c = json.load(open(CACHE)) if os.path.isfile(CACHE) else {}
    if key in c.get('FM_full_by_light', {}): return np.array(c['FM_full_by_light'][key])
    import ssf_estimate as SE, chart_eval as CE, colour
    from colour.models import RGB_COLOURSPACE_sRGB  # noqa: F401  (colour import side effects)
    s = json.load(open(F.SSF_JSON)); S4 = np.array(s['S4'])
    path = dict((n, p) for n, p in SE.TEST_LIGHTS)[F.OPT_LIGHTS[key]]
    R = SE.public_R(); L = SE.light_on_grid(path); Xw = SE.CMF @ L; X = (R * L) @ SE.CMF.T / Xw[1]; Xw = Xw / Xw[1]
    Bm = colour.adaptation.matrix_chromatic_adaptation_VonKries(Xw, CE.D50, transform='Bradford')
    C = ((R * L) @ S4.T) / (S4 @ L); fm = CE.fit(C, X @ Bm.T, F.FM, lam=0, white=np.ones(4))
    c.setdefault('FM_full_by_light', {})[key] = fm.round(6).tolist()
    json.dump(c, open(CACHE, 'w'), indent=1)
    return fm


def fm_rgb(key='daylight'):
    """R,G,B-only 3x3 (E unused), white-preserving fit on the public reflectances under the light `key`, from the
    estimated curves. Beat Adobe's 4ch matrix on all 3 charts (incl. the independent DSC00294) at ~10% more noise."""
    c = json.load(open(CACHE)) if os.path.isfile(CACHE) else {}
    if key in c.get('FM_rgb_by_light', {}): return np.array(c['FM_rgb_by_light'][key])
    import ssf_estimate as SE, chart_eval as CE, colour
    s = json.load(open(F.SSF_JSON)); S4 = np.array(s['S4'])
    path = dict((n, p) for n, p in SE.TEST_LIGHTS)[F.OPT_LIGHTS[key]]
    R = SE.public_R(); L = SE.light_on_grid(path); Xw = SE.CMF @ L; X = (R * L) @ SE.CMF.T / Xw[1]; Xw = Xw / Xw[1]
    Bm = colour.adaptation.matrix_chromatic_adaptation_VonKries(Xw, CE.D50, transform='Bradford')
    C = ((R * L) @ S4.T) / (S4 @ L); m3 = CE.fit(C[:, :3], X @ Bm.T, F.FM[:, :3], lam=0, white=np.ones(3))
    c.setdefault('FM_rgb_by_light', {})[key] = m3.round(6).tolist()
    json.dump(c, open(CACHE, 'w'), indent=1)
    return m3


def chroma_dir(fm, n):
    """Raw-space unit vector u, orthogonal to the neutral n, that fm diag(1/n) amplifies most."""
    G = fm / n[None, :]
    B = np.linalg.svd(n[None, :])[2][1:].T          # 4x3 orthonormal basis of the space orthogonal to n
    w = np.linalg.svd(G @ B)[2][0]
    return B @ w


def noise_gains(fm, n):
    """Frobenius gain from equal per-channel raw noise to XYZ: full matrix, and with u removed (= after smoothing)."""
    G = fm / n[None, :]; u = chroma_dir(fm, n)
    return float(np.linalg.norm(G)), float(np.linalg.norm(G @ (np.eye(4) - np.outer(u, u))))


def guided(I, p, r, eps):
    mI, mp = uniform_filter(I, 2 * r + 1), uniform_filter(p, 2 * r + 1)
    cov = uniform_filter(I * p, 2 * r + 1) - mI * mp; var = uniform_filter(I * I, 2 * r + 1) - mI * mI
    a = cov / (var + eps); b = mp - a * mI
    return uniform_filter(a, 2 * r + 1) * I + uniform_filter(b, 2 * r + 1)


def denoise(wbi, n, fm, r=RADIUS):
    """White-balanced 4ch image -> same, with the emerald chroma direction replaced by its smoothed version."""
    x = wbi * n; u = chroma_dir(fm, n); c = x @ u
    Y = np.clip(wbi @ F.FM[1], 0, None); Y = Y / max(np.percentile(Y, 99), 1e-6)
    cs = guided(Y.astype(np.float32), c.astype(np.float32), max(1, int(r)), EPS)
    return (x + u * (cs - c)[..., None]) / n


def projection(key):
    """(P_eff, M_adobe): the DNG keeps Adobe's matrix; P_eff = inv(M_adobe) FM_full, so M P_eff = FM_full."""
    _, M = F.virtual_rgb(); return np.linalg.inv(M) @ fm_full(key), M
