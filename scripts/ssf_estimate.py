"""Estimate the F828's 4 spectral sensitivities (R, G, B, E) from chart shots under a measured light, then show how the
4 curves become the converted DNG's 3 channels, and test the Luther condition.

No published F828 / ICX456 curves exist (web search, 2026-12-16), so this is an estimate:
  raw_c(patch) = sum_lambda R_patch(l) * L(l) * S_c(l),   380-730 nm / 10 nm
  model: each channel = 2 Gaussians x a shared UV / IR-cut envelope (smooth by construction; a free non-negative
  curve put the blue and emerald peaks at 380 nm, so it was dropped). E's main peak is kept in 480-570 nm (Sony patent).
  Check: fit on the SG only, predict the Passport.
Data: DSC00296 (Passport) + DSC00297 (SG) under the i1Pro daylight reading (6474 K), 166 patches.
Then:
  - virtual 3-channel curves of the DNG: S3 = P . S4 (the 4->3 projection used by f828_to_3ch);
  - Luther fit: best linear combination of the curves to the CIE 1931 2-degree CMFs (4ch vs DNG 3ch vs R,G,B only);
  - simulated colour error (white-preserving matrix, dE00) on 1700+ public reflectances under several of the user's
    measured lights (daylight, LED, fluorescent, RGB LED), for 4ch vs DNG 3ch vs R,G,B only.
Output: results/ssf_f828.json (read by the GUI's Tech view).
"""
import json, os, sys
import numpy as np, colour
from scipy.optimize import nnls
sys.path.insert(0, os.path.dirname(__file__))
import f828_to_3ch as F, chart_eval as CE

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WL = np.arange(380, 731, 10)
LIGHT = os.path.join(ROOT, 'samples', 'chart_shoot_daylight.csv')
import config
TEST_LIGHTS = [(name, src) for _, name, src in config.get('lights')]   # (name, 'CIE:<illuminant>' or spectrum file)
PUBLIC = config.get('public_spectra')


def light_ok(src):
    return src.startswith('CIE:') or os.path.isfile(os.path.join(ROOT, src))
CMF = colour.MSDS_CMFS['CIE 1931 2 Degree Standard Observer'].copy().align(colour.SpectralShape(380, 730, 10)).values.T  # 3 x 36


def light_on_grid(path):
    if path.startswith('CIE:'):                       # standard illuminant from colour-science
        sd = colour.SDS_ILLUMINANTS[path[4:]]; w, p = sd.wavelengths, sd.values
    else:
        w, p = CE.read_light(os.path.join(ROOT, path))
    L = np.interp(WL, w, p, left=0, right=0); return L / L.max()


def chart_data():
    """-> A (patches x wl) = reflectance x light, raw (patches x 4), names."""
    cfgs = json.load(open(os.path.join(ROOT, 'samples', 'charts.json')))
    CE.DATA_ONLY = True; CE.LIGHT = LIGHT; A, Y, N = [], [], []
    L = light_on_grid(LIGHT)
    for s in ('DSC00296', 'DSC00297'):
        Cw, _, names = CE.evaluate(s, cfgs[s]); n4 = CE.LAST_N4               # back to raw ratios (white-balance undone)
        wl, R = CE.cgats_spectra(CE.REF[cfgs[s]['chart']])
        Rg = np.array([np.interp(WL, wl, R[n]) for n in names])
        A.append(Rg * L); Y.append(Cw * n4); N += [f'{s}:{n}' for n in names]
    return np.vstack(A), np.vstack(Y), N


CH0 = {  # init / bounds per channel: (main peak nm, bounds of main peak); a second, weaker lobe is free
    'R': (600, (570, 640)), 'G': (530, (500, 570)), 'B': (460, (430, 490)), 'E': (515, (480, 570))}   # E: Sony patent range


def model(p):
    """4 curves = sum of 2 Gaussians each x shared UV / IR-cut envelope (smooth by construction)."""
    uv, wuv, ir, wir = p[:4]
    env = 1 / (1 + np.exp(-(WL - uv) / wuv)) / (1 + np.exp(-(ir - WL) / wir))
    S = []
    for c in range(4):
        a1, m1, s1, a2, m2, s2 = p[4 + 6 * c: 10 + 6 * c]
        S.append(env * (a1 * np.exp(-0.5 * ((WL - m1) / s1) ** 2) + a2 * np.exp(-0.5 * ((WL - m2) / s2) ** 2)))
    return np.array(S)


def fit_parametric(A, Y):
    from scipy.optimize import least_squares
    x0, lo, hi = [405, 8, 665, 10], [385, 3, 620, 4], [440, 25, 710, 30]
    for c in 'RGBE':
        pk, (l, h) = CH0[c]
        x0 += [1, pk, 35, 0.05, 450 if c == 'R' else 600, 40]; lo += [0, l, 15, 0, 400, 15]; hi += [50, h, 80, 5, 700, 90]
    den = np.maximum(Y, 0.02 * Y.max(0))
    # scale init amplitudes to data
    S0 = model(np.array(x0)); g = np.median(Y / np.maximum(A @ S0.T, 1e-9), 0)
    for c in range(4): x0[4 + 6 * c] *= g[c]; x0[7 + 6 * c] *= g[c]; hi[4 + 6 * c] = hi[7 + 6 * c] = 50 * g[c]
    def res(p): return ((A @ model(p).T - Y) / den).ravel()
    f = least_squares(res, x0, bounds=(lo, hi), x_scale='jac')
    return f.x


def fit_all(A, Y, N):
    p = fit_parametric(A, Y); S = model(p)
    rel = lambda A_, Y_, S_: 100 * np.sqrt(np.mean(((A_ @ S_.T - Y_) / np.maximum(Y_, 0.02 * Y_.max(0))) ** 2, 0))
    pp = np.array([n.startswith('DSC00296') for n in N])               # hold out the Passport: fit on the SG only
    S_sg = model(fit_parametric(A[~pp], Y[~pp]))
    stats = {c: {'fit_rel_rms_%': round(float(a), 2), 'passport_predicted_from_SG_rel_rms_%': round(float(b), 2)}
             for c, a, b in zip('RGBE', rel(A, Y, S), rel(A[pp], Y[pp], S_sg))}
    return S, p, stats


def white_fit(C, X, Cw, Xw):
    """Least-squares matrix camera->XYZ, white mapped exactly."""
    k = C.shape[1]; Mx = np.zeros((3, k)); A = C.T @ C
    for r in range(3):
        K = np.block([[A, Cw[:, None]], [Cw[None, :], np.zeros((1, 1))]])
        Mx[r] = np.linalg.solve(K, np.r_[C.T @ X[:, r], Xw[r]])[:k]
    return Mx


def public_R():
    if PUBLIC and os.path.isfile(PUBLIC):            # a large reflectance set (380-780/5 -> 380-730/10)
        d = np.load(PUBLIC); return np.vstack([d[k] for k in d.files])[:, ::2][:, :36]
    R = []                                            # default: the measured Passport + ColorChecker SG patches
    for ref in (CE.REF['passport'], CE.REF['sg']):
        wl, d = CE.cgats_spectra(ref); R += [np.interp(WL, wl, v) for v in d.values()]
    return np.array(R)


def optimal_fm(S4, light=LIGHT):
    """3x4 'ForwardMatrix' fitted on the public reflectances under the measured daylight (white -> D50). Its row space
    is the best 3-D subspace of the 4 channels for colour, used by the converter's 'optimised' projection."""
    R = public_R(); L = light_on_grid(light); Xw = CMF @ L; X = (R * L) @ CMF.T / Xw[1]; Xw = Xw / Xw[1]
    Bm = colour.adaptation.matrix_chromatic_adaptation_VonKries(Xw, CE.D50, transform='Bradford')
    C = ((R * L) @ S4.T) / (S4 @ L); X50 = X @ Bm.T
    # robust: ridge toward Adobe's FM, the smallest ridge whose noise gain (Frobenius norm) stays within 1.25x Adobe's.
    # Unconstrained, the fit uses a large G-E difference (+1.9 G, -1.3 E): fine on noise-free curves, noisy in photos.
    lim = 1.25 * np.linalg.norm(F.FM)
    for lam in (0, 1e-4, 3e-4, 1e-3, 3e-3, 1e-2, 3e-2, 0.1, 0.3, 1, 3, 10):
        Mx = CE.fit(C, X50, F.FM, lam=lam * len(C), white=np.ones(4))
        if np.linalg.norm(Mx) <= lim: return Mx
    return F.FM.copy()


def simulate(S4, P, P_opt):
    R = public_R()
    variants = {'4 channels (R,G,B,E)': None, 'DNG 3ch, Adobe projection': P, 'DNG 3ch, optimised projection': P_opt,
                'R,G,B only (E dropped)': 'rgb'}   # projections act on white-balanced 4ch, as in the converter
    out = []
    for lname, path in TEST_LIGHTS:
        if not light_ok(path): continue
        L = light_on_grid(path); Xw = CMF @ L; X = (R * L) @ CMF.T / Xw[1]; Xw = Xw / Xw[1]
        Bm = colour.adaptation.matrix_chromatic_adaptation_VonKries(Xw, CE.D50, transform='Bradford')
        X50 = X @ Bm.T; row = {'light': lname, 'CCT': round(float(colour.xy_to_CCT(colour.XYZ_to_xy(Xw), 'McCamy 1992')))}
        S4n = S4 / (S4 @ L)[:, None]                                          # 4ch white balance for this light
        for vname, Pv in variants.items():
            S = S4n if Pv is None else (S4n[:3] if isinstance(Pv, str) else Pv @ S4n)
            C = (R * L) @ S.T; Cw = S @ L
            C = C / Cw; Mx = white_fit(C, X50, np.ones(S.shape[0]), CE.D50)    # white-balanced, white -> D50
            de = CE.de(C @ Mx.T, X50)
            row[vname] = {'mean': round(float(de.mean()), 2), 'p90': round(float(np.percentile(de, 90)), 2), 'max': round(float(de.max()), 1)}
        out.append(row)
    return out, len(R)


def luther(S):
    T = np.linalg.lstsq(S.T, CMF.T, rcond=None)[0].T
    return round(100 * float(np.linalg.norm(T @ S - CMF) / np.linalg.norm(CMF)), 2), (T @ S)


def main():
    A, Y, N = chart_data()
    S4, prm, stats = fit_all(A, Y, N); S4 = S4 / S4.max()
    P, M = F.virtual_rgb(); S3 = P @ S4
    M4o = optimal_fm(S4); P_opt, M_opt = F.virtual_rgb(M4o)
    Ld = light_on_grid(LIGHT); S4n = S4 / (S4 @ Ld)[:, None]                 # daylight-balanced, as the DNG holds it
    S3 = P @ S4n; S3o = P_opt @ S4n
    lu = {k: luther(S) for k, S in (('4 channels', S4), ('DNG 3ch, Adobe projection', S3), ('DNG 3ch, optimised projection', S3o), ('R,G,B only', S4[:3]))}
    sim, nref = simulate(S4, P, P_opt)
    peaks = {c: int(WL[np.argmax(S4[i])]) for i, c in enumerate('RGBE')}
    res = {'wl': WL.tolist(), 'S4': S4.round(5).tolist(), 'S3_virtual': (S3 / S3.max()).round(5).tolist(), 'channels': list('RGBE'),
           'peaks_nm': peaks, 'fit': stats, 'envelope_nm': {'uv_cut': round(float(prm[0]), 1), 'ir_cut': round(float(prm[2]), 1)}, 'n_patches': len(N),
           'P': P.round(5).tolist(), 'M': M.round(5).tolist(), 'FM_adobe': F.FM.tolist(), 'CM_D65': F.CM_D65.tolist(),
           'cmf': CMF.round(5).tolist(),
           'luther_residual_%': {k: v[0] for k, v in lu.items()},
           'luther_fit': {k: v[1].round(5).tolist() for k, v in lu.items()},
           'simulation': sim, 'n_reflectances': nref,
           'FM_opt_by_light': {ln: optimal_fm(S4, lp).round(6).tolist() for ln, lp in TEST_LIGHTS if light_ok(lp)},
           'FM_opt': M4o.round(6).tolist(), 'P_opt': P_opt.round(6).tolist(), 'M_opt': M_opt.round(6).tolist(),
           'S3_virtual_opt': (S3o / S3o.max()).round(5).tolist(),
           'note': 'Estimated from 166 chart patches under one measured daylight; 2-Gaussian x UV/IR-cut model. Not a monochromator measurement.'}
    os.makedirs(os.path.join(ROOT, 'results'), exist_ok=True)
    json.dump(res, open(os.path.join(ROOT, 'results', 'ssf_f828.json'), 'w'))
    return res


if __name__ == '__main__':
    r = main()
    print('peaks', r['peaks_nm']); print('fit', r['fit']); print('Luther residual %', r['luther_residual_%'])
    for row in r['simulation']:
        print(f"{row['light']:32s} {row['CCT']:5d} K  " + '  '.join(f"{v['mean']:.2f}/{v['p90']:.2f}" for k, v in row.items() if isinstance(v, dict)))
    print('columns:', [k for k in r['simulation'][0] if k not in ('light', 'CCT')])
