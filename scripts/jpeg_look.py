"""Camera-JPEG look as a DCP: makes the raw render like the F828's own JPEG (e.g. its "Real" colour mode).

Pairs = raw + in-camera JPEG of the same frame. The JPEG is a plain crop of the raw (found by correlation).
Samples = flat 12x12 blocks (half-size raw), matched JPEG pixels decoded to linear sRGB -> ProPhoto.
Raw side = what Camera Raw feeds the profile's LookTable for a DNG of this project (Adobe projection):
  ProPhoto linear of Adobe's ForwardMatrix . (raw / n), times 2^NATIVE_EV (the DNG's exposure), n = the white patch.
Model (DNG order): LookTable (hue shift, sat scale; 1 value division) -> ToneCurve (Adobe's hue-preserving RGB tone).
  tone curve: monotone, fitted on the grey blocks across the exposure bracket;
  table: smooth (Laplacian-regularised) fit of hue/sat on the colour blocks; neutrals untouched.
usage: python jpeg_look.py  ->  results/real/<mode>.json + data/looks/Sony DSC-F828 - <Mode> SOOC.dcp (4-colour, for the SRF;
       make_profiles.py copies it to every projection of the 3-channel DNGs)
"""
import glob, json, os, sys
import numpy as np
from PIL import Image
sys.path.insert(0, os.path.dirname(__file__))
import f828_to_3ch as F

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'results', 'real')
XYZ_TO_PP = np.linalg.inv(np.array([[0.7976749, 0.1351917, 0.0313534], [0.2880402, 0.7118741, 0.0000857],
                                    [0.0, 0.0, 0.8252100]]))                      # ProPhoto (ROMM) linear, D50
SRGB_TO_XYZ_D50 = np.array([[0.4360747, 0.3850649, 0.1430804], [0.2225045, 0.7168786, 0.0606169],
                            [0.0139322, 0.0971045, 0.7141733]])
B = 12                                                                            # block size, half-size raw px


def srgb_lin(j):
    return np.where(j <= 0.04045, j / 12.92, ((j + 0.055) / 1.055) ** 2.4)


def align(R, J):
    """(dy, dx) of the JPEG (half size) inside the raw (half size), by correlation of log G."""
    lg = lambda a: (lambda l: (l - l.mean()) / l.std())(np.log(np.clip(a, 1e-4, None)))
    Jg = lg(J[..., 1]); best = None
    for dy in range(0, R.shape[0] - J.shape[0] + 1):
        for dx in range(0, R.shape[1] - J.shape[1] + 1):
            c = np.mean(lg(R[dy:dy + J.shape[0], dx:dx + J.shape[1], 1]) * Jg)
            if best is None or c > best[0]: best = (c, dy, dx)
    return best


def samples(srf, jpg):
    """-> raw4 (N,4), jpeg linear sRGB (N,3) of flat blocks, plus alignment."""
    img, clip = F.load4(srf, half=True)
    j = np.asarray(Image.open(jpg)).astype(np.float32) / 255
    h, w = j.shape[0] // 2, j.shape[1] // 2
    J = srgb_lin(j[:2 * h, :2 * w]).reshape(h, 2, w, 2, 3).mean((1, 3))
    c, dy, dx = align(img, J)
    R = img[dy:dy + h, dx:dx + w]; K = clip[dy:dy + h, dx:dx + w]
    hb, wb = h // B, w // B
    blk = lambda a: a[:hb * B, :wb * B].reshape(hb, B, wb, B, -1)
    Rb, Jb, Kb = blk(R), blk(J), blk(K[..., None].astype(np.float32))
    rm, jm = Rb.mean((1, 3)), Jb.mean((1, 3))
    rs = Rb[..., 1].std((1, 3)); js = Jb.std((1, 3)).max(-1)                    # flat = texture below 4-6 % + noise
    ok = (rs < 0.04 * rm[..., 1] + 0.003) & (js < 0.06 * jm.max(-1) + 0.002) & (Kb.max((1, 3))[..., 0] == 0)
    return rm[ok], jm[ok], dict(corr=float(c), dy=int(dy), dx=int(dx), n=int(ok.sum()))


def to_pp(raw4, n):
    """Raw (normalised, 1 = clip) -> ProPhoto linear as the DNG feeds the profile tables (Adobe projection)."""
    X = (raw4 / n) @ F.FM.T
    return (X @ XYZ_TO_PP.T) * 2 ** F.NATIVE_EV


def jpeg_pp(jl):
    return jl @ SRGB_TO_XYZ_D50.T @ XYZ_TO_PP.T


# ---------------------------------------------------------------- DNG reference maths (dng_reference.cpp)
def rgb_tone(rgb, curve):
    """Adobe's hue-preserving RGB tone: curve on max and min, the middle channel keeps its ratio."""
    rgb = np.clip(rgb, 0, 1); o = np.argsort(rgb, 1); r = np.take_along_axis(rgb, o, 1)
    lo, mid, hi = curve(r[:, 0]), r[:, 1], curve(r[:, 2])
    den = np.where(r[:, 2] > r[:, 0], r[:, 2] - r[:, 0], 1)
    mid = lo + (hi - lo) * (mid - r[:, 0]) / den
    out = np.empty_like(r); out[:, 0], out[:, 1], out[:, 2] = lo, mid, hi
    res = np.empty_like(out); np.put_along_axis(res, o, out, 1); return res


def rgb_tone_inv(rgb, inv):
    return rgb_tone(rgb, inv)                      # same structure: inverse curve on max/min, ratio kept


def rgb_to_hsv(rgb):
    mx, mn = rgb.max(1), rgb.min(1); d = mx - mn
    s = np.where(mx > 0, d / np.where(mx > 0, mx, 1), 0); dd = np.where(d > 0, d, 1)
    r, g, b = rgb.T
    h = np.where(mx == r, (g - b) / dd, np.where(mx == g, 2 + (b - r) / dd, 4 + (r - g) / dd))
    h = np.where(d > 0, np.mod(h, 6), 0); return h, s, mx


def hsv_to_rgb(h, s, v):
    h = np.mod(h, 6); i = np.floor(h).astype(int); f = h - i
    p, q, t = v * (1 - s), v * (1 - s * f), v * (1 - s * (1 - f))
    c = [(v, t, p), (q, v, p), (p, v, t), (p, q, v), (t, p, v), (v, p, q)]
    out = np.zeros((len(h), 3))
    for k in range(6):
        m = i == k; out[m] = np.stack([c[k][j][m] for j in range(3)], 1)
    return out


def lut_weights(h, s, HD, SD):
    """Bilinear weights (N,4) and entry indices (N,4) of a (HD hue x SD sat x 1 value) table."""
    hs = h * HD / 6; h0 = np.floor(hs).astype(int) % HD; hf = hs - np.floor(hs); h1 = (h0 + 1) % HD
    ss = s * (SD - 1); s0 = np.minimum(np.floor(ss).astype(int), SD - 2); sf = ss - s0
    idx = np.stack([h0 * SD + s0, h0 * SD + s0 + 1, h1 * SD + s0, h1 * SD + s0 + 1], 1)
    w = np.stack([(1 - hf) * (1 - sf), (1 - hf) * sf, hf * (1 - sf), hf * sf], 1)
    return idx, w


def apply_lut(rgb, table, HD, SD):
    h, s, v = rgb_to_hsv(rgb); idx, w = lut_weights(h, s, HD, SD)
    t = table.reshape(-1, 3); e = (t[idx] * w[..., None]).sum(1)
    return hsv_to_rgb(h + e[:, 0] * 6 / 360, np.clip(s * e[:, 1], 0, 1), v * e[:, 2])


# ---------------------------------------------------------------- fits
def fit_curve(X, Y, ev):
    """Monotone tone curve on x' = X 2^ev in [0, 1] -> (xs, ys) knots + callable, and its inverse."""
    x = X * 2 ** ev; m = (x > 1e-5) & (x < 1.0) & (Y > 1e-5)
    lx = np.log2(x[m]); ly = np.log2(Y[m]); edges = np.arange(-11, 0.01, 0.25)
    cx, cy = [], []
    for a, b in zip(edges[:-1], edges[1:]):
        s = (lx >= a) & (lx < b)
        if s.sum() >= 8: cx.append(np.median(lx[s])); cy.append(np.median(ly[s]))
    cx, cy = np.array(cx), np.array(cy)
    from scipy.interpolate import UnivariateSpline
    sp = UnivariateSpline(cx, cy, s=len(cx) * 0.002)                       # smooth in log-log
    g = np.linspace(cx.min(), 0, 200); yy = np.maximum.accumulate(np.minimum(sp(g), 0))   # monotone, <= 1
    xs = np.r_[0, 2 ** g]; ys = np.r_[0, 2 ** yy]; ys[-1] = 1.0                # pin black and white
    cur = lambda v: np.interp(np.clip(v, 0, 1), xs, ys)
    inv = lambda v: np.interp(np.clip(v, 0, 1), ys, xs)
    return xs, ys, cur, inv


def fit_lut(xin, ytar, HD=36, SD=8, lam=3.0, wt=None, split=None):
    """Hue shift (deg), sat scale, value scale per entry: weighted least squares + Laplacian smoothness.
    split: per-sample weight of table 1 -> (T1, T2) fitted jointly, the sample seeing split*T1 + (1-split)*T2, as the DNG
    SDK blends HueSatMap1 / 2 between the two calibration illuminants."""
    from scipy.sparse import lil_matrix, vstack, csr_matrix
    from scipy.sparse.linalg import lsqr
    h0, s0, v0 = rgb_to_hsv(xin); h1, s1, v1 = rgb_to_hsv(ytar)
    idx, w = lut_weights(h0, s0, HD, SD); N, E = len(h0), HD * SD
    sw = np.ones(N) if wt is None else np.asarray(wt, float) / np.mean(wt)       # per-sample weights
    K = 1 if split is None else 2
    def A_of(scale):
        from scipy.sparse import coo_matrix, hstack
        a = lambda f: coo_matrix(((w * (scale * sw * f)[:, None]).ravel(), (np.repeat(np.arange(N), 4), idx.ravel())), shape=(N, E)).tocsr()
        return a(np.ones(N)) if K == 1 else hstack([a(np.asarray(split, float)), a(1 - np.asarray(split, float))]).tocsr()
    L = lil_matrix((2 * E, E))                                                  # hue and sat neighbours
    for hi in range(HD):
        for si in range(SD):
            e = hi * SD + si; L[e, e] = 1; L[e, ((hi + 1) % HD) * SD + si] = -1
            if si < SD - 1: L[E + e, e] = 1; L[E + e, e + 1] = -1
    from scipy.sparse import block_diag
    L = block_diag([L.tocsr()] * K).tocsr() * lam * np.sqrt(N / E)
    R0 = csr_matrix(np.eye(K * E)) * 0.05 * np.sqrt(N / E)                     # weak pull to identity
    dh = np.mod(h1 - h0 + 3, 6) - 3                                             # wrapped, in hue units
    out = []
    for A, b, ident in ((A_of(s0), dh * 360 / 6 * s0 * sw, 0.0),               # hue: weighted by chroma
                        (A_of(s0), s1 * sw, 1.0), (A_of(v0), v1 * sw, 1.0)):
        M = vstack([A, L, R0]).toarray(); rhs = np.r_[b, np.zeros(2 * K * E), np.full(K * E, ident) * 0.05 * np.sqrt(N / E)]
        out.append(np.linalg.solve(M.T @ M, M.T @ rhs))
    Ts = np.stack(out, 1).reshape(K, HD, SD, 3)
    Ts[:, :, 0] = [0, 1, 1]                                                      # neutrals untouched
    return Ts[0] if K == 1 else (Ts[0], Ts[1])


# ---------------------------------------------------------------- build
CAL = os.path.join(ROOT, 'calibration')
# Sessions: one light each, Passport + spectro reading of the light. WB patch = Passport neutral 8 (2nd-brightest white),
# half-size raw px, in the frame named. cct: of the measured light (calibration/<session>/Light *.cgats).
SESSIONS = {
    'D': dict(dir='2026-12-17 Passport D50 Yuji 4776K', cct=4776, wb=('DSC00304', (1035, 455))),
    'A': dict(dir='2026-12-17 Passport StdA 2536K', cct=2536, wb=('DSC00314', (997, 510))),   # + SG frames (same bulb), WB per frame below
}
# mode -> {session: frames}. The F828 does not record its colour mode: the JPEGs are named by hand (<stem> <mode> <shutter>).
MODES = {
    'Real': {'D': [f'DSC00{i}' for i in range(299, 310)] + ['DSC00328'], 'A': [f'DSC00{i}' for i in range(312, 317)] + ['DSC00324']},   # tone curve from the D bracket (1/15-0.6 s)
    'Standard': {'D': ['DSC00310', 'DSC00329'], 'A': ['DSC00311'] + [f'DSC00{i}' for i in range(317, 322)] + ['DSC00325']},   # own contrast curve
}
EV, VMIN, LAM = 1.5, 0.15, 1.0  # profile exposure offset; darker samples (noise, JPEG NR) left out; table smoothness
T_A, T_D65 = 2856, 6504          # calibration illuminants of the profile (17, 21)


def cal_file(stem, ext):
    import glob
    f = glob.glob(os.path.join(CAL, '*', f'{stem}*.{ext}')); assert len(f) == 1, (stem, ext, f); return f[0]


def split_A(cct):
    """Weight of HueSatMap1 (Std. A) at this light: DNG SDK interpolation in 1/CCT."""
    return float(np.clip((1 / cct - 1 / T_D65) / (1 / T_A - 1 / T_D65), 0, 1))


def neutral_from(stem, xy):
    img, _ = F.load4(cal_file(stem, 'SRF'), half=True); x, y = xy
    n = np.median(img[y - 10:y + 10, x - 10:x + 10].reshape(-1, 4), 0); return n / n.max()


def build(mode, cache={}):
    import colour
    X, Y, S, G, NX, NY, NS = [], [], [], [], [], [], []
    for ses, frames in MODES[mode].items():
        c = SESSIONS[ses]; n = neutral_from(*c['wb'])
        for stem in frames:
            r, j, info = samples(cal_file(stem, 'SRF'), cal_file(stem, 'JPG')); print(mode, ses, stem, info)
            x, y = to_pp(r, n), jpeg_pp(j)
            neu = ((x.max(1) - x.min(1)) < 0.08 * x.max(1) + 0.0015) & ((y.max(1) - y.min(1)) < 0.08 * y.max(1) + 0.004)
            NX.append(x[neu].mean(1)); NY.append(y[neu].mean(1)); NS += [ses] * int(neu.sum())
            X.append(x * 2 ** EV); Y.append(y); S += [ses] * len(x)
    NX, NY, X, Y = map(np.concatenate, (NX, NY, X, Y)); S, NS = np.array(S), np.array(NS)
    xs, ys, _, _ = fit_curve(NX[NS == 'D'], NY[NS == 'D'], EV)                 # tone from the daylight frames
    cur = lambda v: np.interp(np.clip(v, 0, 1), xs, ys); inv = lambda v: np.interp(np.clip(v, 0, 1), ys, xs)
    m = (X.max(1) > VMIN) & (X.min(1) > 0.002) & (X.max(1) < 0.97) & (Y.max(1) < 0.97) & (Y.min(1) > 0.002)
    split = np.array([split_A(SESSIONS[s]['cct']) for s in S])
    wt = np.array([1 / (S[m] == s).sum() for s in S[m]])                        # each light counts the same
    TA, TD = fit_lut(X[m], rgb_tone_inv(Y[m], inv), lam=LAM, wt=wt, split=split[m])
    lab = lambda pp: colour.XYZ_to_Lab(np.clip(pp, 0, None) @ np.linalg.inv(XYZ_TO_PP).T, colour.CCS_ILLUMINANTS['CIE 1931 2 Degree Standard Observer']['D50'])
    rep = {'mode': mode, 'frames': MODES[mode], 'ev_offset': EV, 'tables': 'HueSatMap1 = Std. A, HueSatMap2 = D65 (blended by the DNG SDK)'}
    for ses in SESSIONS:
        k = m & (S == ses); w = split_A(SESSIONS[ses]['cct']); T = w * TA + (1 - w) * TD
        L0 = lab(Y[k]); sat = np.hypot(L0[:, 1], L0[:, 2]) > 20
        e0 = colour.delta_E(L0, lab(rgb_tone(X[k], cur)), method='CIE 2000')
        e1 = colour.delta_E(L0, lab(rgb_tone(np.clip(apply_lut(X[k], T, 36, 8), 0, 1), cur)), method='CIE 2000')
        q = (NS == ses) & (NX * 2 ** EV > 0.01) & (NX * 2 ** EV < 0.95)
        rep[ses] = {'cct': SESSIONS[ses]['cct'], 'weight_A': round(w, 3), 'samples': int(k.sum()),
                    'dE00_tone_only': [round(float(e0.mean()), 2), round(float(np.percentile(e0, 95)), 2)],
                    'dE00_profile': [round(float(e1.mean()), 2), round(float(np.percentile(e1, 95)), 2)],
                    'dE00_profile_saturated': round(float(e1[sat].mean()), 2),
                    'neutral_curve_err_EV': round(float(np.median(np.log2(np.clip(cur(NX[q] * 2 ** EV), 1e-6, None) / NY[q]))), 3)}
    cache[mode] = dict(xs=xs, ys=ys, TA=TA, TD=TD, rep=rep); return cache[mode]


ACR_FB = os.path.join(OUT, 'acr_feedback.json')


def acr_compensate(r, mode=None):
    """Pre-compensate for where Camera Raw departs from this model (scripts/acr_feedback.py, measured on Camera Raw
    renders of the previous looks): it renders greys darker at both ends (x0.80 in deep shadows, x0.93 in the whites,
    ~x0.97 in the mids) and, at tungsten, 4 % less saturated. -> (curve x, y, TA, TD) to write."""
    xs, ys, TA, TD = r['xs'], r['ys'], r['TA'].copy(), r['TD'].copy()
    if not os.path.exists(ACR_FB): return xs, ys, TA, TD
    fb = json.load(open(ACR_FB)); L, Rt = np.log(fb['lum']), np.array(fb['ratio'])
    q = lambda m: m * np.exp(np.interp(np.log(np.clip(m, 1e-6, None)), L, np.log(Rt)))     # what Camera Raw shows for model value m
    grid = np.linspace(0, 1, 4001); qg = q(grid); qg = np.maximum.accumulate(qg)
    ys2 = np.interp(ys, qg, grid)                                               # model value whose Camera Raw render is ys
    fade = np.clip((1 - ys) / 0.3, 0, 1)                                        # Camera Raw tops out at ~0.93: no flat clip,
    ys2 = np.maximum.accumulate(ys + (ys2 - ys) * fade)                         # the correction fades out above 0.7
    wD = split_A(SESSIONS['D']['cct']); fA = 1 / fb['sat']['A']; fD = (1 / fb['sat']['D'] - wD * fA) / (1 - wD)
    TA[:, 1:, 1] *= fA; TD[:, 1:, 1] *= fD
    tc = fb.get('tables', {}).get(mode, {}).get('A')                            # per-hue tungsten correction from a render
    if tc:                                                                      # (acr_feedback.table_feedback): composed
        C = np.array(tc['C']).reshape(TA.shape); C[:, 0] = [0, 1, 1]
        TA[..., 0] += C[..., 0]; TA[..., 1] *= C[..., 1]; TA[..., 2] *= C[..., 2]
    return xs, ys2, TA, TD


def shoulder(xs, ys, xk=0.65, s1=0.1):
    """Highlight roll-off: above xk the curve becomes one cubic (Hermite) from the curve's value and slope at xk to
    (1, 1) with end slope s1, kept concave (no bumps) and monotone, so highlights compress smoothly instead of
    reaching white early. The knee moves up if the cubic would not be concave."""
    xs, ys = np.asarray(xs, float), np.asarray(ys, float)
    for k in np.arange(xk, 0.9, 0.01):
        yk = np.interp(k, xs, ys); m0 = (np.interp(k + 0.03, xs, ys) - np.interp(k - 0.03, xs, ys)) / 0.06
        h, d = 1 - k, 1 - yk
        if 6 * d - 4 * m0 * h - 2 * s1 * h <= 0 and -6 * d + 2 * m0 * h + 4 * s1 * h <= 0: break   # concave at both ends
    t = np.clip((xs - k) / h, 0, 1); h00, h10, h01, h11 = 2*t**3 - 3*t**2 + 1, t**3 - 2*t**2 + t, -2*t**3 + 3*t**2, t**3 - t**2
    top = h00 * yk + h10 * h * m0 + h01 * 1.0 + h11 * h * s1
    return xs, np.where(xs > k, top, ys)


def write(mode, r, out_dir):
    from make_profiles import write_dcp
    xs, ys, TA, TD = acr_compensate(r, mode)
    xs, ys = shoulder(xs, ys)
    kk = np.unique(np.r_[np.linspace(0, 1, 40) ** 2, 1.0])                      # 41 knots, dense in the shadows
    curve = np.c_[kk, np.interp(kk, xs, ys)].ravel()
    name = f'F828 {mode} SOOC'
    tags = [(50708, 2, b'Sony DSC-F828\0'), (50721, 10, F.srat(F.CM_A)), (50722, 10, F.srat(F.CM_D65)),
            (50778, 3, [17]), (50779, 3, [21]), (50964, 10, F.srat(F.FM)), (50965, 10, F.srat(F.FM)),
            (50936, 2, (name + '\0').encode()), (50941, 4, [0]), (50942, 2, b'F828 RGBE project (fitted to the in-camera JPEG)\0'),
            (50932, 2, b'com.adobe\0'), (50937, 4, [36, 8, 1]), (50938, 11, [float(v) for v in TA.ravel()]),
            (50939, 11, [float(v) for v in TD.ravel()]),
            (50940, 11, [float(v) for v in curve]), (51109, 10, F.srat([EV], 1000))]
    os.makedirs(out_dir, exist_ok=True); p = os.path.join(out_dir, f'Sony DSC-F828 - {mode} SOOC.dcp'); write_dcp(p, tags)
    return p


def main():
    os.makedirs(OUT, exist_ok=True); made = []
    for mode in MODES:
        r = build(mode); print(json.dumps(r['rep']))
        json.dump({**r['rep'], 'curve': [r['xs'].round(6).tolist(), r['ys'].round(6).tolist()]}, open(os.path.join(OUT, mode.lower() + '.json'), 'w'), indent=1)
        made.append(write(mode, r, os.path.join(ROOT, 'data', 'looks')))
    print('\n'.join(made))


if __name__ == '__main__':
    main()
