"""F828 lens corrections: distortion as a DNG WarpRectilinear opcode (OpcodeList3, applied after demosaic by Camera Raw /
Lightroom / Apple RAW), lateral chromatic aberration in the pixels (each sensor colour realigned to G in load4).

Distortion: lensfun's F828 data (ptlens model; 'Standard' and '2 feet' sets, copied into results/lens_f828.json with
provenance), the two sets averaged and smoothed over focal length (quadratic in 1/f): the published per-focal values
jump in sign from one focal length to the next beyond ~10 mm, so only the smooth trend is kept.
Lateral CA: measured here from the raws: per tile, the sub-pixel shift of the R, B and E sensor planes against G (phase
correlation on high-passed planes, on their true site positions).

Radii: lensfun r = 1 at half the shorter side; DNG r = 1 at the farthest corner (4:3 -> factor 5/3).
-> results/lens_f828.json, results/lens_ca.png
"""
import json, os, re, sys
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'results', 'lens_f828.json')
LENSFUN = '/Applications/darktable.app/Contents/Resources/share/lensfun/version_1/compact-sony.xml'
K_LF = 5 / 3                                         # lensfun radius at the DNG corner (r_dng = 1)
RG = np.linspace(0, 1, 41)                           # DNG radius grid for fits


# ---------------------------------------------------------------- distortion
def lensfun_sets():
    x = open(LENSFUN).read(); sets = {}
    for blk in re.findall(r'<lens>(.*?)</lens>', x, re.S):
        if 'sony828' not in blk: continue
        name = re.search(r'<model>(.*?)</model>', blk).group(1).replace('&amp;', '&')
        sets[name] = [list(map(float, t)) for t in re.findall(r'focal="([\d.]+)" a="([-\d.]+)" b="([-\d.]+)" c="([-\d.]+)"', blk)]
    return sets


def ptlens_ratio(a, b, c, r_lf):
    """Rd / Ru for undistorted radius r_lf (lensfun units)."""
    return a * r_lf ** 3 + b * r_lf ** 2 + c * r_lf + 1 - a - b - c


def fit_distortion(sets):
    """Smooth model: ratio(r, f) - 1 = sum_j c_j(f) r_lf^j (j=1..3 as ptlens), c_j quadratic in 1/f. Returns coeffs."""
    rows, ys = [], []
    for pts in sets.values():
        for f, a, b, c in pts:
            r = RG * K_LF; y = ptlens_ratio(a, b, c, r) - 1
            for ri, yi in zip(r, y):
                u = 1 / f; rows.append([ri ** j * u ** p for j in (1, 2, 3) for p in (0, 1, 2)] + [u ** p for p in (0, 1, 2)]); ys.append(yi)
    A, y = np.array(rows), np.array(ys)
    return np.linalg.lstsq(A, y, rcond=None)[0]


def dist_ratio(coef, f, r_dng):
    r = np.asarray(r_dng) * K_LF; u = 1 / f
    feats = np.stack([r ** j * u ** p for j in (1, 2, 3) for p in (0, 1, 2)] + [np.ones_like(r) * u ** p for p in (0, 1, 2)], -1)
    return 1 + feats @ coef


# ---------------------------------------------------------------- lateral CA
def planes(path):
    import rawpy
    r = rawpy.imread(path); raw = r.raw_image_visible.astype(np.float32); col = r.raw_colors_visible
    import f828_to_3ch as F
    black = F.black_of(r); h, w = (s // 2 * 2 for s in raw.shape)
    P = {}
    for dy in (0, 1):
        for dx in (0, 1):
            c = int(col[dy, dx]); P[c] = (raw[dy:h:2, dx:w:2] - black[c], dy, dx)
    return P, (h, w)


CA_CH = {0: 'R', 2: 'B', 3: 'E'}                     # sensor planes measured against G
CA_NODES = (7.1, 9.5, 13.0, 18.5, 27.0, 51.0)        # focal lengths the curves are fitted at (interpolated in log f)


def ca_measure(path, tile=64):
    """Shift (full-res px) of the R, B and E planes against G per tile: [(plane, y, x, dy, dx)], from the image centre."""
    from scipy.ndimage import gaussian_filter
    from skimage.registration import phase_cross_correlation
    P, (h, w) = planes(path); cy, cx = (h - 1) / 2, (w - 1) / 2; T = tile; out = []
    hp = lambda a: (lambda l: gaussian_filter(l, .7) - gaussian_filter(l, 3))(np.log(np.maximum(a, 20)))
    G, gy, gx = P[1]; Gh = hp(G); H = {c: hp(P[c][0]) for c in CA_CH}
    sat = max(p[0].max() for p in P.values()) * .97; win = np.outer(np.hanning(T), np.hanning(T))
    for y0 in range(0, Gh.shape[0] - T + 1, T // 2):
        for x0 in range(0, Gh.shape[1] - T + 1, T // 2):
            q = np.s_[y0:y0 + T, x0:x0 + T]; g = Gh[q]
            if g.std() < .04 or G[q].max() > sat: continue
            for c in CA_CH:
                X, dy, dx = P[c]; x = H[c][q]
                if x.std() < .04 or X[q].max() > sat: continue
                (sy, sx), err, _ = phase_cross_correlation(g * win, x * win, upsample_factor=50, normalization=None)
                if err > .45 or max(abs(sy), abs(sx)) > 3: continue
                out.append((c, (y0 + T / 2) * 2 + gy - cy, (x0 + T / 2) * 2 + gx - cx, -2 * sy + dy - gy, -2 * sx + dx - gx))
    return out


def _ca_job(a):
    try: return [(a[1], *r) for r in ca_measure(a[0])]
    except Exception as e: print(os.path.basename(a[0]), 'skipped:', e); return []


def focal(path):
    import f828_to_3ch as F
    e = F.exif(path); return float(e['FocalLength']), float(e.get('FNumber') or 0)


def fit_ca(rows, rmax=2051.7):
    """rows: (focal, plane, y, x, dy, dx). Radial shift d(r) / rmax = k1 r + k3 r^3 + k5 r^5 per plane, fitted on the medians
    of radius bins, at each node with the photos near that focal length (Gaussian weights in log f)."""
    A = np.asarray(rows, float); r = np.hypot(A[:, 2], A[:, 3]); d = (A[:, 4] * A[:, 2] + A[:, 5] * A[:, 3]) / r; r = r / rmax
    edges = np.linspace(.05, 1, 20); k = {}
    for c, name in CA_CH.items():
        bins = []
        for f in np.unique(A[:, 0]):
            q = (A[:, 1] == c) & (A[:, 0] == f)
            for lo, hi in zip(edges[:-1], edges[1:]):
                m = q & (r >= lo) & (r < hi)
                if m.sum() >= 12:
                    v = np.median(d[m]); bins.append((f, np.median(r[m]), v, m.sum(), 1.4826 * np.median(np.abs(d[m] - v))))
        B = np.array(bins); X = B[:, 1:2] ** np.array([1, 3, 5]); k[name] = []
        for f0 in CA_NODES:
            w = np.exp(-.5 * (np.log(B[:, 0] / f0) / .12) ** 2) * np.minimum(np.sqrt(B[:, 3]), 30) / (B[:, 4] + .05); u = np.ones(len(B), bool)
            for _ in range(5):
                Xw = np.vstack([X[u] * w[u, None], np.diag([0, .5, .5])]); b = np.linalg.lstsq(Xw, np.r_[B[u, 2] * w[u], 0, 0, 0], rcond=None)[0]
                u = np.abs(B[:, 2] - X @ b) < .35
            k[name].append((b / rmax).tolist())
    return {'nodes': list(CA_NODES), 'k': k}


def ca_coef(f):
    """(R,G,B,E) x (k1, k3, k5): plane c shows a point of G's radius r at r (1 + k1 + k3 r^2 + k5 r^4), r = 1 at the corner."""
    fit = data()['ca']['fit']; lf = np.log(np.clip(f, fit['nodes'][0], fit['nodes'][-1])); ln = np.log(fit['nodes'])
    get = lambda ch: [float(np.interp(lf, ln, np.array(fit['k'][ch])[:, j])) for j in range(3)]
    return np.array([get('R'), [0, 0, 0], get('B'), get('E')])


# ---------------------------------------------------------------- DNG opcode
_DATA = None


def data():
    global _DATA
    if _DATA is None: _DATA = json.load(open(OUT))
    return _DATA


def warp_coeffs(f):
    """Distortion as DNG WarpRectilinear radial k0..k3 (src_r = r (k0 + k1 r^2 + k2 r^4 + k3 r^6)), fitted on RG, the same for
    all planes. Normalised (slight zoom) so every output edge samples inside the source image: no empty borders.
    Lateral CA is not in here: it differs per sensor colour, so it is corrected before the four are mixed (load4)."""
    m = dist_ratio(np.array(data()['distortion']['coef']), f, RG)
    s = np.max(m[RG >= 0.6])                         # 4:3 frame edges lie at r 0.6-1: keep every edge sampling inside
    A = np.stack([RG ** (2 * j) for j in range(4)], -1)
    return np.linalg.lstsq(A, m / s, rcond=None)[0], s


def warp_preview(a, f):
    """Preview the DNG WarpRectilinear opcode: bilinear resampling on the same fitted radial curve."""
    from scipy.ndimage import map_coordinates
    import par
    k, _ = warp_coeffs(f)
    h, w = a.shape[:2]; cy, cx = (h - 1) / 2, (w - 1) / 2; X = np.arange(w)[None] - cx; out = np.empty_like(a)
    def go(i, j):
        Y = np.arange(i, j)[:, None] - cy; r2 = (Y * Y + X * X) / (cy * cy + cx * cx); m = k[0] + r2 * (k[1] + r2 * (k[2] + r2 * k[3]))
        at = [cy + Y * m, cx + X * m]
        for c in range(3): out[i:j, :, c] = map_coordinates(a[..., c], at, order=1, mode='nearest', prefilter=False)
    par.rows(go, h); return out


def opcode_list3(f, planes=3):
    import struct
    k, _ = warp_coeffs(f)
    params = struct.pack('>I', planes) + planes * struct.pack('>6d', *k, 0.0, 0.0) + struct.pack('>2d', 0.5, 0.5)
    op = struct.pack('>IIII', 1, 0x01030000, 0, len(params)) + params    # WarpRectilinear, DNG 1.3, not optional
    return struct.pack('>I', 1) + op


def main(paths):
    """Refit the lateral CA from raws; the distortion data stays as stored (from lensfun, fit_distortion)."""
    from concurrent.futures import ProcessPoolExecutor
    res = json.load(open(OUT)); jobs = [(p, focal(p)[0]) for p in paths]
    with ProcessPoolExecutor(max(1, (os.cpu_count() or 4) - 2)) as ex: rows = [r for x in ex.map(_ca_job, jobs) for r in x]
    save_ca(res, rows, len(jobs))


def save_ca(res, rows, n):
    res['ca'] = {'fit': fit_ca(rows), 'n_raws': n, 'n_tiles': len(rows), 'method': 'phase correlation per 64 px tile of the R, B, E sensor planes against G; '
                 'radial part k1 r + k3 r^3 + k5 r^5 (unit: half diagonal), fitted near each node focal length, interpolated in log f'}
    json.dump(res, open(OUT, 'w'), indent=1); global _DATA; _DATA = res
    plot(res, rows)
    for f in (7.1, 10, 15, 25, 51): print(f'{f:5.1f} mm: CA at corner (px)', {c: round(float(k.sum() * 2051.7), 2) for c, k in zip('RGBE', ca_coef(f))})


def plot(res, rows):
    import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
    A = np.array(rows, float); r = np.hypot(A[:, 2], A[:, 3]); d = (A[:, 4] * A[:, 2] + A[:, 5] * A[:, 3]) / r; r /= 2051.7
    fig, ax = plt.subplots(1, 3, figsize=(14, 4), sharey=True); x = np.linspace(0, 1, 60)
    for a, f in zip(ax, (7.1, 13.0, 51.0)):
        for c, ch, col in ((0, 'R', 'C3'), (2, 'B', 'C0'), (3, 'E', 'C2')):
            q = (A[:, 1] == c) & (np.abs(np.log(A[:, 0] / f)) < .12)
            for lo in np.arange(.05, 1, .05):
                m = q & (r >= lo) & (r < lo + .05)
                if m.sum() > 11: a.plot(np.median(r[m]), np.median(d[m]), 'o', c=col, ms=4)
            k = ca_coef(f)['RGBE'.index(ch)]; a.plot(x, 2051.7 * (k[0] * x + k[1] * x ** 3 + k[2] * x ** 5), c=col, label=ch)
        a.set(title=f'Lateral CA, {f:g} mm', xlabel='radius (1 = corner)', ylabel='shift against G (px)'); a.axhline(0, c='#999', lw=.5); a.legend()
    fig.tight_layout(); fig.savefig(os.path.join(ROOT, 'results', 'lens_ca.png'), dpi=110); plt.close(fig)


if __name__ == '__main__':
    main([l.strip() for l in open(sys.argv[1]) if l.strip()])
