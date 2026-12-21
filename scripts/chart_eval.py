"""F828 colour accuracy on a chart shot: Adobe ForwardMatrix (3x4) vs a fitted 3x4 vs a 3x3 on R,G,B only (E dropped).

Patches: median of the exact half-size 4ch image (no demosaic). Chart layout per shot in samples/charts.json
(patch-centre corners in a 1000-px-wide preview; grid rows top->bottom of the image; names per cell).
White balance from the mid greys; exposure anchored on the greys of each chart page (uneven light on a rushed shot).
Fits are white-preserving, lightly ridge-regularised toward the Adobe matrix (smooth > lowest error), and scored
leave-one-out, so the numbers are honest predictions for colours not in the fit.
usage: python chart_eval.py [shot ...]   (default: all shots in charts.json)
"""
import json, os, sys
import numpy as np, colour
sys.path.insert(0, os.path.dirname(__file__))
import f828_to_3ch as F
from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
D50 = np.array([0.9642, 1, 0.8249]); D50xy = colour.XYZ_to_xy(D50)
import config
REF = {'passport': config.get('passport_ref'), 'sg': config.get('sg_ref')}  # i1Pro 3, M0, D50 Lab (CGATS)


def cgats_lab(path):
    L = open(path, encoding='latin1').read().splitlines()
    fmt = L[L.index('BEGIN_DATA_FORMAT') + 1].split('\t'); i0 = L.index('BEGIN_DATA') + 1; i1 = L.index('END_DATA')
    key = 'SAMPLE_NAME' if 'SAMPLE_NAME' in fmt else 'SAMPLE_ID'
    out = {}
    for l in L[i0:i1]:
        v = l.split('\t'); d = dict(zip(fmt, v)); out[d[key]] = np.array([float(d['LAB_L']), float(d['LAB_A']), float(d['LAB_B'])])
    return out


def cgats_spectra(path):
    """-> (wl, {name: spectrum}) from a CGATS file with SPECTRAL_NMxxx fields."""
    L = open(path, encoding='latin1').read().splitlines()
    fmt = L[L.index('BEGIN_DATA_FORMAT') + 1].split('\t'); i0 = L.index('BEGIN_DATA') + 1; i1 = L.index('END_DATA')
    key = next((k for k in ('SAMPLE_NAME', 'SAMPLE_ID') if k in fmt), fmt[0])
    import re
    cols = [i for i, f in enumerate(fmt) if re.fullmatch(r'(SPECTRAL_NM|SPEC_|nm)\d+(\.\d+)?', f)]
    wl = np.array([float(re.sub(r'^(SPECTRAL_NM|SPEC_|nm)', '', fmt[i])) for i in cols])
    return wl, {l.split('\t')[fmt.index(key)]: np.array([float(l.split('\t')[i]) for i in cols]) for l in L[i0:i1]}


def read_light(path):
    """Illuminant spectrum: CGATS (first row with SPECTRAL_*), Argyll .sp, or 2-column text (nm, power)."""
    txt = open(path, encoding='latin1').read()
    if path.endswith('.csv') and 'nm,' in txt.splitlines()[0]:               # spectrometer CSV export (header row of "<nm>nm" columns)
        import csv
        rows = list(csv.reader(txt.splitlines())); h = rows[0]; c = [i for i, k in enumerate(h) if k.endswith('nm')]
        return np.array([float(h[i][:-2]) for i in c]), np.array([float(rows[1][i]) for i in c])
    if 'BEGIN_DATA_FORMAT' in txt:
        wl, d = cgats_spectra(path); return wl, next(iter(d.values()))
    rows = [l.replace(',', ' ').split() for l in txt.splitlines()]
    rows = [r for r in rows if len(r) >= 2 and all(_isnum(x) for x in r[:2])]
    a = np.array([[float(r[0]), float(r[1])] for r in rows]); return a[:, 0], a[:, 1]


def _isnum(x):
    try: float(x); return True
    except ValueError: return False


def ref_under_light(chart, names, light):
    """Reference XYZ of the patches under the measured light, Bradford-adapted to D50 (what a profile should give)."""
    wl, R = cgats_spectra(REF[chart]); lw, lp = read_light(light)
    S = np.interp(wl, lw, lp, left=0, right=0)
    cmf = colour.MSDS_CMFS['CIE 1931 2 Degree Standard Observer'].copy().align(colour.SpectralShape(wl[0], wl[-1], wl[1] - wl[0])).values
    Wt = S[:, None] * cmf; Xw = Wt.sum(0) / Wt[:, 1].sum()
    X = np.array([R[n] @ Wt for n in names]) / Wt[:, 1].sum()
    Mb = colour.adaptation.matrix_chromatic_adaptation_VonKries(Xw, D50, transform='Bradford')
    return X @ Mb.T, Xw


def lattice(c, nx, ny):
    """Patch centres: homography from the 4 corner-patch centres (TL, TR, BL, BR), or a line for 1-row strips."""
    TL, TR = np.array(c[0], float), np.array(c[1], float)
    if c[2] is None: return np.array([TL + (TR - TL) * u for u in np.linspace(0, 1, nx)])
    src = np.array([[0, 0], [nx - 1, 0], [0, ny - 1], [nx - 1, ny - 1]], float); dst = np.array(c, float)
    A = []
    for (x, y), (u, v) in zip(src, dst):
        A += [[x, y, 1, 0, 0, 0, -u * x, -u * y, -u], [0, 0, 0, x, y, 1, -v * x, -v * y, -v]]
    H = np.linalg.svd(np.array(A))[2][-1].reshape(3, 3)
    g = np.array([[i, j, 1] for j in range(ny) for i in range(nx)], float) @ H.T
    return g[:, :2] / g[:, 2:]


def extract(img, grids, prev_w=1000, frac=0.28):
    s = img.shape[1] / prev_w; vals, names, page, pts = [], [], [], []
    for g in grids:
        P = lattice(g['corners'], g['nx'], g['ny']); pitch = np.linalg.norm(P[1] - P[0]) * s; w = max(2, int(frac * pitch))
        for (x, y), nm in zip(P, g['names']):
            if nm is None: continue
            X, Y = int(x * s), int(y * s); box = img[Y - w:Y + w + 1, X - w:X + w + 1].reshape(-1, 4)
            vals.append(np.median(box, 0)); names.append(nm); page.append(g['page']); pts.append((x, y, w / s))
    return np.array(vals), names, np.array(page), pts


def fit(C, X, prior, lam=0.02, white=None, wts=None):
    """min ||C M^T - X||^2 + lam ||M - prior||^2, s.t. M @ white = D50 (white-preserving)."""
    k = C.shape[1]; Wt = np.ones(len(C)) if wts is None else wts
    A = (C * Wt[:, None]).T @ C + lam * np.eye(k); M = np.zeros((3, k))
    for r in range(3):
        b = (C * Wt[:, None]).T @ X[:, r] + lam * prior[r]
        if white is None: M[r] = np.linalg.solve(A, b); continue
        K = np.block([[A, white[:, None]], [white[None, :], np.zeros((1, 1))]])
        M[r] = np.linalg.solve(K, np.r_[b, D50[r]])[:k]
    return M


def de(Xa, Xb): return colour.delta_E(colour.XYZ_to_Lab(Xa, D50xy), colour.XYZ_to_Lab(Xb, D50xy), method='CIE 2000')


RAW_PATCHES = os.path.join(ROOT, 'samples', 'chart_raw_patches.json')   # patch values of shots whose raw is not published


def raw_patches(shot, cfg):
    """(image or None, patch RGBE, names, page, points): from the raw when it is here, else from RAW_PATCHES."""
    src = os.path.join(ROOT, cfg.get('src', f'samples/{shot}.SRF'))
    if not os.path.exists(src) and os.path.exists(RAW_PATCHES):
        d = json.load(open(RAW_PATCHES))[shot]
        return None, np.array(d['C']), d['names'], np.array(d['page']), [tuple(p) for p in d['pts']]
    img = np.load(cache) if os.path.exists(cache := f'/tmp/f828_{shot}.npy') else F.load4(src, half=True)[0]
    np.save(cache, img)
    return (img, *extract(img, cfg['grids']))


def dump_patches(shots, cfgs, out=RAW_PATCHES):
    """Write the raw patch values of these shots (for publishing the numbers without the photos)."""
    d = {}
    for s in shots:
        _, C, names, page, pts = raw_patches(s, cfgs[s])
        d[s] = {'C': np.round(C, 6).tolist(), 'names': list(names), 'page': [str(p) for p in page], 'pts': [[round(float(a), 2) for a in p[:2]] for p in pts]}
    json.dump(d, open(out, 'w'))


def evaluate(shot, cfg):
    img, C, names, page, pts = raw_patches(shot, cfg)
    ref = cgats_lab(REF[cfg['chart']])
    Xr = colour.Lab_to_XYZ(np.array([ref[n] for n in names]), D50xy)
    light = LIGHT or (os.path.join(ROOT, cfg['light']) if cfg.get('light') else None)
    if light:                                                                  # chart spectra x measured light, adapted to D50
        Xr, Xw = ref_under_light(cfg['chart'], names, light)
    clip = C.max(1) > 0.97
    nl = cfg['neutrals'] if cfg['neutrals'] != 'auto' else [k for k, v in ref.items() if abs(v[1]) < 1.5 and abs(v[2]) < 2.5 and 30 < v[0] < 90]
    neu = np.array([n in nl for n in names]) & ~clip
    if cfg.get('flatfield'):                                                  # uneven light (one lamp): smooth gain map from the greys
        xy = np.array([(p[0], p[1]) for p in pts]); xy = (xy - xy.mean(0)) / xy.std(0)
        A = np.c_[np.ones(len(xy)), xy, xy[:, 0] * xy[:, 1], xy ** 2]
        r = np.log((C[:, :3].mean(1) / Xr[:, 1])); co = np.linalg.lstsq(A[neu], r[neu] - np.median(r[neu]), rcond=None)[0]
        C = C / np.exp(A @ co)[:, None]
    flare = {}
    if FLARE:                                                                  # veiling glare: per page, per channel offset
        for p in set(page):                                                    # = intercept of camera vs reference Y on its greys
            m = neu & (page == p); A = np.c_[Xr[m, 1], np.ones(m.sum())]
            b = np.linalg.lstsq(A, C[m], rcond=None)[0][1]; flare[p] = np.clip(b, 0, None)
            C = C - np.where((page == p)[:, None], flare[p], 0)
    n4 = np.median(C[neu] / Xr[neu, 1:2], 0); n4 /= n4.max()                  # camera neutral from the greys
    Cw = C / n4
    # exposure per page from its greys (Y of camera-white-balanced green-ish sum vs ref Y), using Adobe FM luminance
    gain = {}
    for p in set(page):
        m = neu & (page == p)
        gain[p] = np.median(Xr[m, 1] / (Cw[m] @ F.FM[1]))
    Cw = Cw * np.array([gain[p] for p in page])[:, None]
    use = ~clip & np.array([cfg.get('use_neutrals', True) or n not in nl for n in names])
    Cu, Xu, Nu = Cw[use], Xr[use], [n for n, u in zip(names, use) if u]
    global LAST_N4; LAST_N4 = n4
    if DATA_ONLY: return Cu, Xu, Nu
    res = {'shot': shot, 'chart': cfg['chart'], 'n_patches': int(use.sum()), 'neutral_RGBE': n4.round(4).tolist(),
           'page_gain': {k: round(float(v), 3) for k, v in gain.items()}, 'clipped': [n for n, c in zip(names, clip) if c],
           'flare_%clip': {k: (100 * v).round(3).tolist() for k, v in flare.items()},
           'light': os.path.basename(light) if light else 'D50 (chart Lab)', 'light_CCT': round(float(colour.xy_to_CCT(colour.XYZ_to_xy(Xw), 'McCamy 1992'))) if light else 5003}
    P, _ = F.virtual_rgb()
    prior3 = np.linalg.lstsq(np.eye(3), (F.FM[:, :3] + F.FM[:, 3:] * 0.5), rcond=None)[0]   # rough prior for RGB-only
    methods = {
        'Adobe FM 3x4 (ACR / our DNG)': lambda tr, te: Cu[te] @ F.FM.T,
        'Fitted 3x4 (RGBE, LOO)': lambda tr, te: Cu[te] @ fit(Cu[tr], Xu[tr], F.FM, white=np.ones(4)).T,
        'Fitted 3x3 on R,G,B only (LOO)': lambda tr, te: Cu[te, :3] @ fit(Cu[tr, :3], Xu[tr], prior3, white=np.ones(3)).T,
        'Fitted 3x3 after DNG reduction (LOO)': lambda tr, te: (Cu[te] @ P.T) @ fit(Cu[tr] @ P.T, Xu[tr], F.FM @ np.linalg.pinv(P), white=np.ones(3)).T,
    }
    for name, f in methods.items():
        if 'LOO' in name:
            Xp = np.zeros_like(Xu)
            for i in range(len(Cu)):
                tr = np.ones(len(Cu), bool); tr[i] = False; Xp[i] = f(tr, np.array([i]))[0]
        else:
            Xp = f(None, np.ones(len(Cu), bool))
        d = de(Xp, Xu)
        res[name] = {'mean': round(float(d.mean()), 2), 'median': round(float(np.median(d)), 2), 'p90': round(float(np.percentile(d, 90)), 2),
                     'max': round(float(d.max()), 2), 'worst': Nu[int(d.argmax())]}
    M34 = fit(Cu, Xu, F.FM, white=np.ones(4)); res['fitted_FM_3x4'] = M34.round(4).tolist()
    if img is None: return res                                                # published as patch values only
    # overlay to check placement
    s = img.shape[1] / 1000; x = np.einsum('ij,hwj->hwi', F.FM, img / n4); x = np.clip(x * 0.5 / np.percentile(x[..., 1], 99), 0, 1) ** (1 / 2.2)
    im = Image.fromarray((x * 255).astype(np.uint8)).resize((1000, round(img.shape[0] / s))); d = ImageDraw.Draw(im)
    for (px, py, w), nm, c in zip(pts, names, clip):
        d.rectangle([px - w, py - w, px + w, py + w], outline=(255, 0, 0) if c else (0, 255, 0)); d.text((px - w, py + w + 1), nm, fill=(255, 255, 0))
    os.makedirs(os.path.join(ROOT, 'results'), exist_ok=True)
    im.save(os.path.join(ROOT, 'results', f'{shot}_patches.jpg'), quality=85)
    return res


FLARE = False; LIGHT = None; DATA_ONLY = False; LAST_N4 = None
if __name__ == '__main__':
    if '--light' in sys.argv: i = sys.argv.index('--light'); LIGHT = sys.argv[i + 1]; del sys.argv[i:i + 2]
    if "--flare" in sys.argv: FLARE = True; sys.argv.remove("--flare")
    cfgs = json.load(open(os.path.join(ROOT, 'samples', 'charts.json')))
    known = json.load(open(RAW_PATCHES)) if os.path.exists(RAW_PATCHES) else {}
    have = [s for s in cfgs if s in known or os.path.exists(os.path.join(ROOT, cfgs[s].get('src', f'samples/{s}.SRF')))]   # raw or patch values here
    out = [evaluate(s, cfgs[s]) for s in (sys.argv[1:] or have)]
    json.dump(out, open(os.path.join(ROOT, 'results', 'chart_eval%s.json' % ('_flare' if FLARE else '')), 'w'), indent=1)
    for r in out:
        print(f"\n== {r['shot']} [{r['light']}, {r['light_CCT']} K] ({r['chart']}, {r['n_patches']} patches, clipped {len(r['clipped'])}) neutral {r['neutral_RGBE']} gains {r['page_gain']} flare% {r['flare_%clip']}")
        for k, v in r.items():
            if isinstance(v, dict) and 'mean' in v: print(f"  {k:40s} mean {v['mean']:5.2f}  median {v['median']:5.2f}  p90 {v['p90']:5.2f}  max {v['max']:5.2f} ({v['worst']})")
