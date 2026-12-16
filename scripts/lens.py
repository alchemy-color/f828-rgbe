"""F828 lens corrections for the DNGs: distortion + lateral chromatic aberration, as a DNG WarpRectilinear opcode
(OpcodeList3, applied after demosaic by Camera Raw / Lightroom / Apple RAW).

Distortion: lensfun's F828 data (ptlens model; 'Standard' and '2 feet' sets, copied into results/lens_f828.json with
provenance), the two sets averaged and smoothed over focal length (quadratic in 1/f): the published per-focal values
jump in sign from one focal length to the next beyond ~10 mm, so only the smooth trend is kept.
Lateral CA: measured here from the raws. Per tile in the outer image, the sub-pixel shift of the R and B sensor planes
against G (phase correlation on high-passed planes, on their true site positions); the radial part is fitted as
d_r = r (k1 + k3 r^2) per raw, then smoothed over focal length.

Radii: lensfun r = 1 at half the shorter side; DNG r = 1 at the farthest corner (4:3 -> factor 5/3).
-> results/lens_f828.json, results/lens_ca.png
"""
import json, os, re, subprocess, sys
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
    black = np.array(r.black_level_per_channel, np.float32); h, w = (s // 2 * 2 for s in raw.shape)
    P = {}
    for dy in (0, 1):
        for dx in (0, 1):
            c = int(col[dy, dx]); P[c] = (raw[dy:h:2, dx:w:2] - black[c], dy, dx)
    return P, (h, w)


def ca_measure(path, tile=96):
    """Radial shift (full-res px) of R and B against G per tile -> fit d = r*(k1 + k3 r^2), r in DNG units."""
    from scipy.ndimage import gaussian_filter, shift as nd_shift
    from skimage.registration import phase_cross_correlation
    P, (h, w) = planes(path); cy, cx = (h - 1) / 2, (w - 1) / 2; rmax = np.hypot(cy, cx)
    hp = lambda a: (lambda l: l - gaussian_filter(l, 3))(np.log(np.maximum(a, 1) / np.median(a)))
    G, gy, gx = P[1]; Gh = hp(G); res = {}
    for c, name in ((0, 'R'), (2, 'B')):
        X, dy, dx = P[c]
        Xh = nd_shift(hp(X), ((dy - gy) / 2, (dx - gx) / 2), order=1, mode='nearest')   # onto G's site grid
        rs, ds, ws = [], [], []
        for y0 in range(0, Gh.shape[0] - tile, tile // 2):
            for x0 in range(0, Gh.shape[1] - tile, tile // 2):
                g = Gh[y0:y0 + tile, x0:x0 + tile]; x = Xh[y0:y0 + tile, x0:x0 + tile]
                if g.std() < 0.03 or x.std() < 0.03: continue
                py, px = (y0 + tile / 2) * 2 + gy - cy, (x0 + tile / 2) * 2 + gx - cx; r = np.hypot(py, px) / rmax
                if r < 0.35: continue
                (sy, sx), err, _ = phase_cross_correlation(g, x, upsample_factor=50, normalization=None)
                if err > 0.9: continue
                d = -2 * (sy * py + sx * px) / np.hypot(py, px)                         # radial shift of X vs G, full-res px
                rs.append(r); ds.append(d); ws.append(g.std() * (1 - err))
        rs, ds, ws = map(np.array, (rs, ds, ws))
        if len(rs) < 30: res[name] = None; continue
        A = np.c_[rs, rs ** 3] * ws[:, None]
        for _ in range(3):                                                             # robust: drop >3 MAD outliers
            k = np.linalg.lstsq(A, ds * ws, rcond=None)[0]; e = ds - np.c_[rs, rs ** 3] @ k
            keep = np.abs(e) < 3 * 1.4826 * np.median(np.abs(e)) + 0.05
            A, ds, rs, ws = A[keep], ds[keep], rs[keep], ws[keep]
        res[name] = {'k1': float(k[0]), 'k3': float(k[1]), 'n': int(len(rs)), 'corner_px': float(k.sum()),
                     'rms_px': float(np.sqrt(np.mean((ds - np.c_[rs, rs ** 3] @ k) ** 2)))}
    res['rmax_px'] = float(rmax)
    return res


def focal(path):
    out = subprocess.run(['exiftool', '-s3', '-n', '-FocalLength', '-FNumber', path], capture_output=True, text=True).stdout.split()
    return float(out[0]), float(out[1])


def fit_ca(rows):
    """Per channel: corner shift (in units of rmax) and shape, smoothed: k1, k3 each linear in 1/f, robust."""
    out = {}
    for ch in ('R', 'B'):
        f = np.array([r['focal'] for r in rows if r[ch]]); k1 = np.array([r[ch]['k1'] / r['rmax_px'] for r in rows if r[ch]])
        k3 = np.array([r[ch]['k3'] / r['rmax_px'] for r in rows if r[ch]]); n = np.array([r[ch]['n'] for r in rows if r[ch]])
        A = np.c_[np.ones_like(f), 1 / f]; W = np.sqrt(n)
        c = {}
        for nm, y in (('k1', k1), ('k3', k3)):
            keep = np.ones(len(y), bool)
            for _ in range(3):
                b = np.linalg.lstsq(A[keep] * W[keep, None], y[keep] * W[keep], rcond=None)[0]
                e = y - A @ b; s = 1.4826 * np.median(np.abs(e[keep])); keep = np.abs(e) < 3 * s + 1e-6
            c[nm] = b.tolist()
        out[ch] = c
    return out


def ca_scale(ca, ch, f, r_dng):
    """Source radius ratio for plane ch (relative to G): 1 + d(r)/r."""
    if ch == 'G': return np.ones_like(np.asarray(r_dng, float))
    c = ca[ch]; u = 1 / f; k1 = c['k1'][0] + c['k1'][1] * u; k3 = c['k3'][0] + c['k3'][1] * u
    return 1 + k1 + k3 * np.asarray(r_dng) ** 2


# ---------------------------------------------------------------- DNG opcode
_DATA = None


def data():
    global _DATA
    if _DATA is None: _DATA = json.load(open(OUT))
    return _DATA


def warp_coeffs(f, distortion=True, ca=True):
    """Per plane R,G,B: DNG WarpRectilinear radial k0..k3 (src_r = r (k0 + k1 r^2 + k2 r^4 + k3 r^6)), fitted on RG.
    Normalised (slight zoom) so every output edge samples inside the source image: no empty borders."""
    d = data(); ratios = []
    for ch in 'RGB':
        m = dist_ratio(np.array(d['distortion']['coef']), f, RG) if distortion else np.ones_like(RG)
        if ca: m = m * ca_scale(d['ca']['fit'], ch, f, RG)
        ratios.append(m)
    s = max(np.max(m[RG >= 0.6]) for m in ratios)    # 4:3 frame edges lie at r 0.6-1: keep every edge sampling inside
    ks = []
    for m in ratios:
        A = np.stack([RG ** (2 * j) for j in range(4)], -1)
        ks.append(np.linalg.lstsq(A, m / s, rcond=None)[0])
    return np.array(ks), s


def opcode_list3(f, distortion=True, ca=True):
    import struct
    ks, _ = warp_coeffs(f, distortion, ca)
    params = struct.pack('>I', 3)
    for k in ks: params += struct.pack('>6d', *k, 0.0, 0.0)
    params += struct.pack('>2d', 0.5, 0.5)
    op = struct.pack('>IIII', 1, 0x01030000, 0, len(params)) + params    # WarpRectilinear, DNG 1.3, not optional
    return struct.pack('>I', 1) + op


def main(paths):
    sets = lensfun_sets(); coef = fit_distortion(sets)
    rows = []
    for p in paths:
        try: f, N = focal(p); m = ca_measure(p)
        except Exception as e: print(os.path.basename(p), 'skipped:', e); continue
        rows.append({'file': os.path.basename(p), 'focal': f, 'fnumber': N, **m})
        fmt = lambda x: f"{x['corner_px']:+.2f}px n={x['n']}" if x else '—'
        print(f"{os.path.basename(p)} {f:5.1f} mm f/{N:<4} R {fmt(m['R'])}  B {fmt(m['B'])}", flush=True)
    ca = fit_ca(rows)
    res = {'source_distortion': 'lensfun database (compact-sony.xml, via darktable): "' + '", "'.join(sets) + '" (ptlens); averaged, smoothed over 1/f',
           'lensfun_data': sets, 'distortion': {'coef': coef.tolist(), 'model': 'ratio-1 = sum_j r_lf^j (c_j0 + c_j1/f + c_j2/f^2), j=1..3 (+const)'},
           'ca': {'per_raw': rows, 'fit': ca, 'method': 'phase correlation per tile, R/B vs G planes, radial part fitted r(k1+k3 r^2); k linear in 1/f, robust'},
           'note': 'Vignetting not included: needs flat-field shots (see TODO.md).'}
    json.dump(res, open(OUT, 'w'), indent=1); global _DATA; _DATA = res
    plot(res)
    for f in (7.1, 10, 15, 25, 41):
        _, s = warp_coeffs(f)
        dc = (dist_ratio(np.array(coef), f, 1.0) - 1) * 100
        cr = [(ca_scale(ca, ch, f, 1.0) - 1) * rows[0]['rmax_px'] for ch in 'RB']
        print(f'{f:5.1f} mm: distortion at corner {dc:+.2f}%  CA at corner R {cr[0]:+.2f}px B {cr[1]:+.2f}px  crop scale {s:.4f}')


def plot(res):
    import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
    fig, ax = plt.subplots(1, 2, figsize=(11, 4))
    fs = np.linspace(7.1, 51, 100); coef = np.array(res['distortion']['coef'])
    for nm, pts in res['lensfun_data'].items():
        ax[0].plot([p[0] for p in pts], [(ptlens_ratio(*p[1:], K_LF) - 1) * 100 for p in pts], 'o', ms=4, label='lensfun ' + nm.split('(')[-1].split(',')[-1].strip(' )'))
    ax[0].plot(fs, [(dist_ratio(coef, f, 1.0) - 1) * 100 for f in fs], 'k-', label='smoothed (used)')
    ax[0].set(xlabel='focal length (mm)', ylabel='radius change at corner (%)', title='Distortion (<0 = barrel)'); ax[0].legend(fontsize=7); ax[0].axhline(0, c='#999', lw=.5)
    rows = res['ca']['per_raw']; rm = rows[0]['rmax_px']
    for ch, col in (('R', 'C3'), ('B', 'C0')):
        ff = [r['focal'] for r in rows if r[ch]]; v = [r[ch]['corner_px'] for r in rows if r[ch]]
        ax[1].plot(ff, v, 'o', c=col, ms=4, alpha=.6, label=ch + ' per raw')
        ax[1].plot(fs, [(ca_scale(res['ca']['fit'], ch, f, 1.0) - 1) * rm for f in fs], '-', c=col, label=ch + ' smoothed (used)')
    ax[1].set(xlabel='focal length (mm)', ylabel='shift vs G at corner (full-res px)', title='Lateral CA'); ax[1].legend(fontsize=7); ax[1].axhline(0, c='#999', lw=.5)
    fig.tight_layout(); fig.savefig(os.path.join(ROOT, 'results', 'lens_ca.png'), dpi=110)


if __name__ == '__main__':
    main([l.strip() for l in open(sys.argv[1]) if l.strip()])
