"""Sharpen, the last step before the DNG is written (as web/sharpen.js). Brightness only: the three channels of a pixel are
scaled together, so colour stays.

One plain step on the square root of the brightness: what a small blur takes away is added back. It fades out where the local
contrast is no more than the noise that Denoise left at that ISO and brightness, and stays near the range of the pixels
around it, so edges get no halos. Tuned per size (docs/NOTES.md, 2026-12-28): at 50, edges are as steep as in the simulated
originals, at 100 twice that step. It needs REACH pixels around a part to give the same as the whole."""
import numpy as np
import par
from neural_dn import LUM

REACH = 34
RADIUS = {1: .9, 2: 1.3}                               # blur, pixels of the saved picture
STEP = {1: (.5, .5, .5, .5, .5), 2: (.47, .53, .6, .72, .93)}      # strength at 50, for ISO 64 100 200 400 800
LEFT = {1: (1.08, .51), 2: (1., .465)}                 # noise in the picture over the sensor's: factor, share left at Luma 100


def shrink(a):
    """2x -> 1x, plain averages (the best of the filters tried). Sharpen at 1x = the 4-channel decoder's 2x, sharpened by half the
    amount, then this: about 2.5 dB closer to the simulated originals than sharpening the ordinary 1x picture."""
    h, w = a.shape[0] // 2, a.shape[1] // 2; o = np.empty((h, w, 3), a.dtype)
    def go(i, j): o[i:j] = a[2 * i:2 * j].reshape(j - i, 2, w, 2, 3).mean((1, 3))
    par.rows(go, h); return o


def strength(amount, iso, size):
    from decoder import ISOS
    return 2 * amount * float(np.interp(np.log2(iso), np.log2(ISOS), STEP[size]))


def gain(Y, amount, iso=64, slow=False, luma=0., size=1):
    """Y: brightness, a clipped neutral = 1 -> what to multiply each pixel by."""
    from scipy.ndimage import gaussian_filter as g, maximum_filter, minimum_filter
    from decoder import noise
    b = lambda v, s: g(v, s, mode='nearest'); f, r = noise(iso, slow); k, left = LEFT[size]; y = np.maximum(Y, 1e-5).astype(np.float32); e = np.sqrt(y)
    v = np.maximum(b(np.maximum(Y, 0).astype(np.float32), 3), 1e-4); t = k * np.hypot(left, 1 - luma) * np.sqrt(v / f + r * r) / (2 * np.sqrt(v + r))
    w = np.clip(np.sqrt(b((e - b(e, 2 * size)) ** 2, 2 * size)) / t - 1.2, 0, 1)
    lo, hi = minimum_filter(y, 3, mode='nearest'), maximum_filter(y, 3, mode='nearest'); d = .25 * (hi - lo)
    u = np.maximum(e + strength(amount, iso, size) * (e - b(e, RADIUS[size])), 0) ** 2
    return np.maximum(np.clip(y + w * (u - y), lo - d, hi + d), 0) / y


def sharpen(a, amount, iso=64, slow=False, luma=0., size=1, white=(1., 1., 1.)):
    """a: (H, W, 3); amount 0..1; luma: Denoise's own amount (0 = off); size 1 or 2; white: a clipped neutral in a."""
    if amount <= 0: return a
    H = len(a); l = LUM / np.asarray(white, np.float32); out = np.empty_like(a)
    def go(i, j): p, q = max(0, i - REACH), min(H, j + REACH); out[i:j] = a[i:j] * gain((a[p:q] @ l).astype(np.float32), amount, iso, slow, luma, size)[i - p:j - p, :, None]
    par.rows(go, H); return out
