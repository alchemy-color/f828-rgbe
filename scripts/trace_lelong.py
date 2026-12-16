"""Trace the measured F828 spectral responses from Lelong et al. 2008, Sensors 8(5):3557, Fig. 3b
(lab measurement at ONERA Toulouse; relative response, 400-700 nm; four channels R, G, B, 'Cyan' = emerald).

Source: data/sensors-08-03557.pdf (the embedded raster of Fig. 3b, a noisy JPEG). Method:
  pixels classified by hue (saturation/value thresholds drop JPEG fringes and anti-aliasing),
  each curve followed column by column from its strongest column, keeping the run nearest the previous row,
  gaps (crossings, curves hidden under others, the 0 line) bridged linearly, then a light Savitzky-Golay smooth.
Axes from the tick marks: x 400 nm = col 56, 700 nm = col 509; y 0 = row 438, 100 = row 11.
-> results/ssf_f828_lelong2008.json, results/lelong2008_trace.png (overlay to check)
"""
import json, os
import numpy as np, pymupdf
from PIL import Image, ImageDraw
from scipy.signal import savgol_filter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PDF = os.path.join(ROOT, 'data', 'sensors-08-03557.pdf')
X0, X1, Y0, Y100 = 56, 509, 438, 11
HUES = {'R': (0, 18), 'G': (120, 30), 'B': (238, 22), 'E': (182, 14)}     # centre, half-width (degrees)
LEGEND = (395, 0, 509, 75)                                                # x0, y0, x1, y1 to ignore


def figure():
    d = pymupdf.open(PDF)
    for p in d:
        if 'Figure 3.' in p.get_text() and 'DSC-F828' in p.get_text():
            for x in p.get_images(full=True):
                pix = pymupdf.Pixmap(d, x[0])
                if pix.n - pix.alpha > 3: pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
                a = np.frombuffer(pix.samples, np.uint8).reshape(pix.h, pix.w, pix.n)[..., :3]
                a = np.ascontiguousarray(a); b = a.astype(int)
                if ((b[..., 0] < 90) & (b[..., 1] > 180) & (b[..., 2] > 180)).sum() > 500: return a   # the panel with cyan
    raise SystemExit('figure not found')


def masks(a):
    hsv = np.asarray(Image.fromarray(a).convert('HSV')).astype(float)
    h, s, v = hsv[..., 0] * 360 / 255, hsv[..., 1] / 255, hsv[..., 2] / 255
    out = {}
    for k, (c, w) in HUES.items():
        dh = np.minimum(np.abs(h - c), 360 - np.abs(h - c))
        m = (dh < w) & (s > 0.45) & (v > 0.35)
        m[:, :X0 + 1] = False; m[:, X1:] = False; m[Y0 + 3:] = False
        x0, y0, x1, y1 = LEGEND; m[y0:y1, x0:x1] = False
        out[k] = m
    return out


def runs(col):
    idx = np.flatnonzero(col)
    if not len(idx): return []
    sp = np.split(idx, np.flatnonzero(np.diff(idx) > 2) + 1)
    return [s.mean() for s in sp]


def trace(m, lam=0.05, skip=30):
    """Globally best path through the candidate runs (one per column at most): maximise columns covered minus
    lam x total vertical travel; up to `skip` columns may be missed (crossings, occlusion). Stray runs (JPEG blends,
    other curves' fringes) add travel without adding coverage, so they are left out."""
    W = m.shape[1]
    cand = [runs(m[:Y0 - 2, c]) if X0 < c < X1 else [] for c in range(W)]
    best = [np.full(len(cs), -np.inf) for cs in cand]; back = [[None] * len(cs) for cs in cand]
    for c in range(W):
        for i, r in enumerate(cand[c]):
            v, bk = 1.0, None
            for d in range(1, skip + 1):
                p = c - d
                if p < 0: break
                for j, rp in enumerate(cand[p]):
                    sc = best[p][j] + 1.0 - lam * abs(r - rp)
                    if sc > v: v, bk = sc, (p, j)
            best[c][i] = v; back[c][i] = bk
    c, i = max(((c, i) for c in range(W) for i in range(len(cand[c]))), key=lambda t: best[t[0]][t[1]])
    y = np.full(W, np.nan)
    while (c, i) is not None and c is not None:
        y[c] = cand[c][i]; nxt = back[c][i]
        if nxt is None: break
        c, i = nxt
    return y


def main():
    a = figure(); M = masks(a)
    cols = np.arange(X0, X1 + 1); nm = 400 + (cols - X0) * 300 / (X1 - X0)
    curves = {}
    for k, m in M.items():
        y = trace(m)[cols]
        ok = ~np.isnan(y)
        y = np.interp(cols, cols[ok], y[ok], left=Y0, right=Y0)          # bridge gaps; ends -> 0 line
        v = (Y0 - y) / (Y0 - Y100) * 100
        v = np.clip(savgol_filter(v, 11, 2), 0, None)                   # ~7 nm window: removes JPEG jitter only
        curves[k] = v
    wl5 = np.arange(400, 701, 5); wl10 = np.arange(380, 731, 10)
    S5 = {k: np.interp(wl5, nm, v).round(2).tolist() for k, v in curves.items()}
    S10 = np.array([np.interp(wl10, nm, curves[k], left=0, right=0) for k in 'RGBE'])
    S10[:, wl10 > 700] = 0; S10[:, wl10 < 400] = 0
    peaks = {k: int(round(float(nm[np.argmax(v)]))) for k, v in curves.items()}
    out = {'source': 'Lelong et al. 2008, Sensors 8(5):3557, doi:10.3390/s8053557, Fig. 3b (measured at ONERA Toulouse)',
           'method': __doc__.strip().split('\n\n')[1], 'units': 'relative response, % of the green peak (as published)',
           'wl_5nm': wl5.tolist(), 'S_5nm': S5, 'wl': wl10.tolist(), 'S4': (S10 / 100).round(4).tolist(),
           'channels': ['R', 'G', 'B', 'E (labelled Cyan in the paper)'], 'peaks_nm': peaks,
           'note': 'Measured only 400-700 nm; outside set to 0. Traced from a JPEG figure: about +-1-2 % of peak.'}
    json.dump(out, open(os.path.join(ROOT, 'results', 'ssf_f828_lelong2008.json'), 'w'), indent=1)
    im = Image.fromarray(a).convert('RGB'); im = im.resize((im.width * 2, im.height * 2), Image.LANCZOS); d = ImageDraw.Draw(im)
    for k, v in curves.items():
        pts = [((c) * 2, (Y0 - val / 100 * (Y0 - Y100)) * 2) for c, val in zip(cols, v)]
        d.line(pts, fill=(0, 0, 0), width=1)
    im.save(os.path.join(ROOT, 'results', 'lelong2008_trace.png'))
    print('peaks', peaks, '\nmax', {k: round(float(v.max()), 1) for k, v in curves.items()})


if __name__ == '__main__':
    main()
