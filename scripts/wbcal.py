"""White balance + dual-illuminant DNG calibration for the 3-channel DNGs.

The DNG stores data that has not been white-balanced: 3ch = P (raw4 / n_ref), with n_ref the camera neutral at 5500 K
daylight (a fixed per-channel scale, so the Bayer data stays balanced). AsShotNeutral = P (n_scene / n_ref). Each
DNG and DCP carries two calibrations, Standard A (17) and D65 (21), so Camera Raw / Resolve can interpolate any white
balance, presets included ("Daylight" 5500 K etc.).

Camera neutrals come from the estimated curves (results/ssf_f828.json). They match the chart greys under the
measured daylight (R 0.398 vs 0.395-0.399); Adobe's F828 ColorMatrix puts R about 8% high, so whites came out off.

Per slot, ForwardMatrix = white-preserving least-squares fit on 1947 reflectances:
  rgb-<light>  target = true XYZ (D50-adapted)                       E dropped, exact white balance (P = [I|0])
  adobe        target = Adobe's 4ch ForwardMatrix applied to 4ch-balanced data   (keeps Camera Raw's look)
  <light>      target = that light's optimised 4ch matrix;  edn-<light>  target = its full 4ch matrix
The slot nearest the projection's light uses that light's spectrum; the other slot uses CIE A or D65.
"""
import json, os
import numpy as np
import f828_to_3ch as F

REF_T = 5500
WL = np.arange(380, 731, 10)
# "Daylight" = the camera's: the raw neutral of the sunlit + shaded white walls in DSC01867 (WB set to Daylight on the
# camera, walls white in its JPEG). ~4800 K on the curve scale, tint included. The other presets keep Sony's
# spacing in mired from Daylight (Daylight 5200, Cloudy 6000, Shade 7000, Tungsten 3200, Fluorescent 4000, Flash 5500).
DAYLIGHT_N = np.array([0.4968000054359436, 1.0, 0.6164000034332275, 0.7613999843597412])
SONY_K = {'daylight': 5200, 'cloudy': 6000, 'shade': 7000, 'tungsten': 3200, 'fluorescent': 4000, 'flash': 5500}
PRESETS = {'d65': 6504, 'd50': 5003, 'a': 2856}          # physical (curve-predicted) neutrals
EXIF_LS = {'Daylight': 'daylight', 'Fine Weather': 'daylight', 'Cloudy': 'cloudy', 'Shade': 'shade',
           'Tungsten (Incandescent)': 'tungsten', 'Tungsten': 'tungsten', 'Flash': 'flash', 'Fluorescent': 'fluorescent',
           'Cool White Fluorescent': 'fluorescent', 'Day White Fluorescent': 'fluorescent',
           'Daylight Fluorescent': 'fluorescent', 'White Fluorescent': 'fluorescent'}
_cache = {}


def _S4():
    if 'S4' not in _cache: _cache['S4'] = np.array(json.load(open(F.SSF_JSON))['S4'])
    return _cache['S4']


def spd(T):
    """Relative SPD on WL: CIE daylight (>= 4000 K) or blackbody; T = 2856 gives CIE A."""
    import colour
    sh = colour.SpectralShape(380, 730, 10)
    if abs(T - 2856) < 1: sd = colour.SDS_ILLUMINANTS['A']
    elif T >= 4000: sd = colour.sd_CIE_illuminant_D_series(colour.temperature.CCT_to_xy_CIE_D(T * 1.4388 / 1.4380))
    else: sd = colour.sd_blackbody(T, sh)
    return sd.copy().align(sh).values


def neutral_T(T):
    n = _S4() @ spd(T); return n / n.max()


def preset_neutral(name):
    """Camera preset: the measured Daylight neutral, moved along the curve-predicted locus by Sony's mired spacing."""
    if name == 'daylight': return DAYLIGHT_N.copy()
    Td = cct_of(DAYLIGHT_N); Tp = 1 / (1 / Td + 1 / SONY_K[name] - 1 / SONY_K['daylight'])
    n = DAYLIGHT_N * neutral_T(Tp) / neutral_T(Td); return n / n.max()


def cct_of(n4):
    """Colour temperature whose curve-predicted neutral is closest to n4 (green/emerald-normalised log distance)."""
    n4 = np.asarray(n4, float); best = (1e9, REF_T)
    for T in range(2000, 12001, 25):
        m = neutral_T(T); e = float(np.abs(np.log((m / m[1]) / (n4 / n4[1]))).sum())
        if e < best[0]: best = (e, T)
    return best[1]


_TT = {}


def _table():
    if 'T' not in _TT:
        Ts = np.arange(2000, 12001, 25); _TT['T'] = Ts; _TT['n'] = np.array([neutral_T(T) for T in Ts])
    return _TT['T'], _TT['n']


def _planck_uv(T):   # Krystek 1985, CIE 1960 uv
    return np.array([(0.860117757 + 1.54118254e-4 * T + 1.28641212e-7 * T * T) / (1 + 8.42420235e-4 * T + 7.08145163e-7 * T * T),
                     (0.317398726 + 4.22806245e-5 * T + 4.20481691e-8 * T * T) / (1 - 2.89741816e-5 * T + 1.61456053e-7 * T * T)])


def _xyz_tt(T, tint):
    uv = _planck_uv(T); d = _planck_uv(T + 10) - uv; nrm = np.array([-d[1], d[0]]); nrm /= np.linalg.norm(nrm)
    if nrm[1] < 0: nrm = -nrm
    u, v = uv + tint / 3000 * nrm; den = 2 * u - 8 * v + 4; x, y = 3 * u / den, 2 * v / den
    return np.array([x / y, 1, (1 - x - y) / y])


def neutral_tt(T, tint):
    """Lightroom-style Temp / Tint -> camera neutral (4, max 1). Temperature on the curve-predicted neutral table; tint =
    distance from the Planckian locus in uv (Duv = tint / 3000, + = greener light), applied through Adobe's 4x3
    ColorMatrix blended at T. Same as web/convert.js neutralTT."""
    Ts, N = _table(); t = min(Ts[-1], max(Ts[0], T)); n = np.array([np.interp(t, Ts, N[:, c]) for c in range(4)])
    g = min(1, max(0, (1 / T - 1 / 6504) / (1 / 2856 - 1 / 6504))); CM = g * F.CM_A + (1 - g) * F.CM_D65
    n = n * (CM @ _xyz_tt(T, tint)) / (CM @ _xyz_tt(T, 0)); return n / n.max()


def tt_of(n4):
    """Nearest (T, tint) for a camera neutral (presets, picked greys)."""
    n4 = np.asarray(n4, float); err = lambda m: float(np.abs(np.log((m / m[1]) / (n4 / n4[1]))).sum())
    best = (1e9, 5500, 0)
    for mired in range(83, 501, 4):
        for ti in range(-150, 151, 6):
            T = 1e6 / mired; e = err(neutral_tt(T, ti))
            if e < best[0]: best = (e, T, ti)
    for dm, dt in ((2, 3), (1, 1), (0.4, 0.5)):
        _, T0, t0 = best
        for i in range(-2, 3):
            for j in range(-2, 3):
                T = 1e6 / (1e6 / T0 + i * dm); ti = t0 + j * dt; e = err(neutral_tt(T, ti))
                if e < best[0]: best = (e, T, ti)
    return int(round(best[1] / 10) * 10), int(round(best[2]))


def neutral(img, wb):
    """wb: preset name | 'k5200' | 4 numbers | 'x,y,w,h' grey area -> camera neutral (4,), max 1."""
    if isinstance(wb, str) and wb in SONY_K: return preset_neutral(wb)
    if isinstance(wb, str) and wb in PRESETS: return neutral_T(PRESETS[wb])
    if isinstance(wb, str) and wb[:1] == 'k' and wb[1:].isdigit(): return neutral_T(int(wb[1:]))
    return F.neutral(img, wb)


def exif_wb(path):
    """Camera WB setting from EXIF -> preset name, or None (Auto: no multipliers are stored in the SRF)."""
    import subprocess
    try:
        o = subprocess.run(['exiftool', '-s', '-s', '-s', '-LightSource', '-WhiteBalance', path], capture_output=True,
                           text=True, timeout=10).stdout.split('\n')
    except Exception:
        return None
    ls = o[0].strip() if o else ''
    return EXIF_LS.get(ls)


def _light_spd(key):
    import ssf_estimate as SE
    return SE.light_on_grid(dict(SE.TEST_LIGHTS)[F.OPT_LIGHTS[key]])


def _cct(L):
    import colour, ssf_estimate as SE
    return float(colour.xy_to_CCT(colour.XYZ_to_xy(SE.CMF @ L), 'McCamy 1992'))


def calibration(proj, look=False):
    """-> dict: P, n_ref, slots {17: (CM, FM, n3, T), 21: (...)}. Cached per projection.
    look=True: both slots fit Adobe's 4ch ForwardMatrix, whatever the projection, for the 3ch copies of DCPs built on
    Adobe's matrix (DNG Profile Editor, Lumariver): their tables then see the same colours as on the SRF."""
    proj = proj or 'adobe'
    ck = (proj, 'look') if look else proj
    if ck in _cache: return _cache[ck]
    import colour, ssf_estimate as SE, chart_eval as CE
    P, M, suffix = F.projection(proj)
    S4 = _S4(); R = SE.public_R(); n_ref = neutral_T(REF_T)
    P = P / (P @ (1 / n_ref))[:, None]   # a fully clipped raw pixel -> 1.0 in every channel (Camera Raw sees the clip)
    key = proj.split('-', 1)[1] if '-' in proj else (proj if proj in F.OPT_LIGHTS else None)
    own = _light_spd(key) if key else None
    own_is_warm = own is not None and _cct(own) < 4000
    slots = {}
    for code, base in ((17, spd(2856)), (21, spd(6504))):
        L = own if (own is not None and (code == 17) == own_is_warm) else base
        raw = (R * L) @ S4.T; w4 = S4 @ L; s = w4.max(); raw, n4 = raw / s, w4 / s
        stored = (raw / n_ref) @ P.T; n3 = P @ (n4 / n_ref); wb3 = stored / n3
        Xw = SE.CMF @ L; Xw = Xw / Xw[1]
        Bm = colour.adaptation.matrix_chromatic_adaptation_VonKries(Xw, CE.D50, transform='Bradford')
        if look:
            X = (raw / n4) @ F.FM.T
        elif proj.startswith('rgb-'):
            X = ((R * L) @ SE.CMF.T / (SE.CMF @ L)[1]) @ Bm.T
        else:
            fm4 = F.FM if proj == 'adobe' else (np.array(json.load(open(F.SSF_JSON))['FM_opt_by_light'][F.OPT_LIGHTS[key]])
                                                 if not proj.startswith('edn-') else __import__('emerald_dn').fm_full(key))
            X = (raw / n4) @ fm4.T
        FM = CE.fit(wb3, X, M, lam=0, white=np.ones(3))
        slots[code] = [FM, n3, Bm, Xw, _cct(L)]
    cal = {'P': P, 'n_ref': n_ref, 'suffix': suffix, 'slots': {c: (None, v[0], None, v[4]) for c, v in slots.items()}}
    Mc = {17: np.eye(3), 21: np.eye(3)} if look else chart_correction(cal)
    for code, (FM, n3, Bm, Xw, T) in slots.items():
        FM = Mc[code] @ FM; CM = np.diag(n3) @ np.linalg.inv(FM) @ Bm; CM = CM / (CM @ Xw).max()
        slots[code] = (CM, FM, n3 / n3.max(), T)
    cal['slots'] = slots; _cache[ck] = cal
    return cal


CHART_PATCHES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'results', 'chart_patches.json')


def slot_weight(cal, cct):
    """Weight of slot 17 (Std. A) for a light of this CCT: DNG SDK interpolation in 1/CCT, clipped."""
    T17, T21 = cal['slots'][17][3], cal['slots'][21][3]
    return float(np.clip((1 / cct - 1 / T21) / (1 / T17 - 1 / T21), 0, 1))


def chart_correction(cal, shots=None, lam=0.02, wY=0.05):
    """{17: M_A, 21: M_D65}: white-preserving 3x3s (XYZ D50) fitted jointly to the real chart shots
    (results/chart_patches.json, from scripts/chart_patches.py) through the DNG's slot interpolation, applied to each
    slot's ForwardMatrix of the Calibrated profile: the Std. A shot sets slot 17, the daylight shots slot 21, the 4800 K
    shot a blend. The matrices above come from the estimated sensitivities (~9 % rms error) or, for the Adobe projection,
    Adobe's bare matrix, which twists hues by ~6 deg without Adobe's tables. Ridge towards identity (lam) keeps it smooth;
    patches weighted per shot and by 1/(Y + wY), so dark colours count about as much as light ones."""
    import chart_eval as CE
    I = {17: np.eye(3), 21: np.eye(3)}
    if not os.path.exists(CHART_PATCHES): return I
    D = json.load(open(CHART_PATCHES)); rows, B, W = [], [], []
    for s in (shots or D):
        d = D[s]; X = np.array(d['XYZ']); w = slot_weight(cal, d['cct'])
        U17, U21 = chart_predict(cal, d, parts=True)
        rows.append(np.c_[w * U17, (1 - w) * U21]); B.append(X); W.append(np.ones(len(X)) / len(X) / (X[:, 1] + wY))
    A, B, W = np.vstack(rows), np.vstack(B), np.concatenate(W); W = W / W.mean()
    AtA = (A * W[:, None]).T @ A + lam * np.eye(6)
    Cn = np.zeros((2, 6)); Cn[0, :3] = CE.D50; Cn[1, 3:] = CE.D50                 # each M keeps D50 white
    K = np.block([[AtA, Cn.T], [Cn, np.zeros((2, 2))]]); M17, M21 = np.zeros((3, 3)), np.zeros((3, 3))
    for r in range(3):
        prior = np.r_[np.eye(3)[r], np.eye(3)[r]]
        sol = np.linalg.solve(K, np.r_[(A * W[:, None]).T @ B[:, r] + lam * prior, CE.D50[r], CE.D50[r]])
        M17[r], M21[r] = sol[:3], sol[3:6]
    return {17: M17, 21: M21}


def chart_predict(cal, d, parts=False):
    """XYZ D50 that a DNG with these slots renders for a shot's patches (slot FMs interpolated by 1/CCT, as the DNG SDK)."""
    P, nr = cal['P'], cal['n_ref']; cam, n4 = np.array(d['cam']), np.array(d['n4'])
    wb3 = ((cam * n4 / nr) @ P.T) / (P @ (n4 / nr))
    if parts: return wb3 @ cal['slots'][17][1].T, wb3 @ cal['slots'][21][1].T
    w = slot_weight(cal, d['cct'])
    return wb3 @ (w * cal['slots'][17][1] + (1 - w) * cal['slots'][21][1]).T


def as_shot(cal, n_scene):
    a = cal['P'] @ (np.asarray(n_scene, float) / cal['n_ref']); return a / a.max()


def scene_fm(cal, n_scene):
    """Interpolated ForwardMatrix for the scene (DNG rule: linear in 1/CCT between the two slots)."""
    T = cct_of(n_scene); (C1, F1, _, T1), (C2, F2, _, T2) = cal['slots'][17], cal['slots'][21]
    g = np.clip((1 / T - 1 / T2) / (1 / T1 - 1 / T2), 0, 1)
    return g * F1 + (1 - g) * F2, T


def render_matrix(cal, n_scene):
    """3x4 mapping scene-white-balanced 4ch -> XYZ D50, as Camera Raw would render the DNG at As Shot."""
    FMs, T = scene_fm(cal, n_scene); a = as_shot(cal, n_scene)
    return FMs @ np.diag(1 / a) @ cal['P'] @ np.diag(np.asarray(n_scene, float) / cal['n_ref']), T


def tags(cal, fm21=None):
    """DNG/DCP tags: ColorMatrix1/2, CalibrationIlluminant1/2, ForwardMatrix1/2. fm21 replaces the D65 slot's FM."""
    (C1, F1, _, _), (C2, F2, n3, _) = cal['slots'][17], cal['slots'][21]
    if fm21 is not None:
        import colour, chart_eval as CE
        F2 = np.asarray(fm21); Xw = colour.xy_to_XYZ(colour.CCS_ILLUMINANTS['CIE 1931 2 Degree Standard Observer']['D65'])
        Bm = colour.adaptation.matrix_chromatic_adaptation_VonKries(Xw, CE.D50, transform='Bradford')
        C2 = np.diag(n3) @ np.linalg.inv(F2) @ Bm; C2 = C2 / (C2 @ Xw).max()
    return [(50721, 10, F.srat(C1)), (50722, 10, F.srat(C2)), (50778, 3, [17]), (50779, 3, [21]),
            (50964, 10, F.srat(F1)), (50965, 10, F.srat(F2))]
