"""Blotches: colour noise in lumps of about 4 to 60 pixels, which denoisers leave because it looks like colour.

Only colour is touched, never brightness. It is split into sizes; at each one, colour variation no stronger than the sensor's
own noise at that brightness is taken out, anything stronger (a red cheek, an edge) stays, so nothing smears. The noise level
comes from the sensor as measured at each ISO (decoder.noise) and the white balance, not from the
picture, so a part of the photo gives the same as the whole. Shadows get the full amount, highlights less."""
import numpy as np
import par
from neural_dn import LUM

SIG = (1., 2., 4., 8., 16.)                            # sizes, in pixels of the half-size colour picture
BETA = (.0203, .0077, .0022, .00057)                   # share of one sensor pixel's noise in each size after the demosaic (simulated flat greys)
RAW, DECODED = (1., 1., 1., 1.), (.06, .14, .38, .7)    # how much of it is still there: 8 MP (denoised or not) | after the 4-channel decoder


def _noise(n, cal, iso, white=1.0, slow=False):
    """-> f(Y): variance of the two colour differences together, one sensor pixel, at white-balanced brightness Y."""
    P = np.asarray(cal['P'], float); w = P @ (np.asarray(n) / cal['n_ref']); A = P / cal['n_ref'] / w[:, None]; Q = (A - LUM @ A)[[0, 2]]; q = (Q ** 2).sum(0); from decoder import noise; full, read = noise(iso, slow)
    k1, k0 = float((q * n).sum()) / full, float(q.sum()) * read ** 2; return lambda Y: white * k1 * np.maximum(Y, 0) + white ** 2 * k0


def _bands(c):
    from scipy.ndimage import gaussian_filter
    G = par.each(lambda i: gaussian_filter(c[..., i % 2], SIG[i // 2], mode='nearest', truncate=3), range(2 * len(SIG))); G = [np.stack(G[2 * i:2 * i + 2], -1) for i in range(len(SIG))]
    return [G[i] - G[i + 1] for i in range(len(SIG) - 1)]


def reduce(a, n, cal, amount, iso=64, left=RAW, step=1, white=1.0, slow=False):
    """a: (H, W, 3) white-balanced; amount 0..1; step: 1 at the sensor's size, 2 at 2x, .5 at half size;
    left: RAW or DECODED; white: the value a clipped neutral has in a."""
    from scipy.ndimage import gaussian_filter, map_coordinates
    if amount <= 0: return a
    s = int(2 * step); H, W = a.shape[:2]; h, w = H // s, W // s; lo = np.empty((h, w, 3), np.float32)
    def bin_(i, j): lo[i:j] = a[i * s:j * s, :w * s].reshape(j - i, s, w, s, 3).mean((1, 3))
    par.rows(bin_, h, 1); Y = lo @ LUM; c = (lo - Y[..., None])[..., [0, 2]]; Ys = gaussian_filter(Y, 2, mode='nearest'); v = _noise(n, cal, iso, white, slow)(Ys)
    t = np.clip(np.log2(np.maximum(Ys / white, 1e-5) / .1) / 3, 0, 1); k = 3 * amount * (1 - .6 * t)            # full up to 10 % of white, 40 % at white
    D = _bands(c)
    def one(i):
        d = D[i]; e = gaussian_filter((d * d).sum(-1), 1.5 * SIG[i + 1], mode='nearest', truncate=2); return d * (np.clip(k * BETA[i] * left[i] ** 2 * v / np.maximum(e, 1e-20), 0, 1) * min(1, 1.25 * amount))[..., None]
    x = -sum(par.each(one, range(len(D)))); out = np.empty(a.shape, np.float32); X = (np.arange(W) + .5) / s - .5
    def put(i, j):
        at = np.meshgrid((np.arange(i, j) + .5) / s - .5, X, indexing='ij'); r, b = (map_coordinates(x[..., q], at, order=1, mode='nearest') for q in (0, 1)); o = a[i:j]
        out[i:j, :, 0] = o[..., 0] + r; out[i:j, :, 2] = o[..., 2] + b; out[i:j, :, 1] = o[..., 1] - (LUM[0] * r + LUM[2] * b) / LUM[1]       # brightness unchanged
    par.rows(put, H); return out


def measure(a, n, cal, iso=64, step=1):
    """Energy of the colour variation at each size over one sensor pixel's noise: gives BETA on a flat grey."""
    s = 2 * step; h, w = a.shape[0] // s, a.shape[1] // s; lo = a[:h * s, :w * s].reshape(h, s, w, s, 3).mean((1, 3)); Y = lo @ LUM; v = _noise(n, cal, iso)(Y)
    return np.array([((d * d).sum(-1) / v)[24:-24, 24:-24].mean() for d in _bands((lo - Y[..., None])[..., [0, 2]])])
