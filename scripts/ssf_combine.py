"""Combined F828 sensitivities: the measured shapes (Lelong et al. 2008, traced) adapted to this camera with the
chart raws. Per channel:
    S_c(wl) = g_c * M_c(wl - d_c) * exp(sum_k a_ck L_k(x)),   x = wl scaled to [-1, 1] over 400-700 nm
g = gain (their channel heights do not match this camera), d = shift (|d| <= 8 nm, figure / unit tolerance),
L_k = Legendre polynomials 1..3 (a smooth tilt / bow, ridge-penalised: smooth over lowest error).
Fitted on the same per-patch relative error as ssf_estimate.fit_all, so the numbers compare directly.
"""
import json, os
import numpy as np
from numpy.polynomial import legendre
from scipy.optimize import least_squares

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WL = np.arange(380, 731, 10)
X = np.clip((WL - 550) / 150, -1, 1)
BASIS = np.array([legendre.legval(X, np.eye(4)[k]) for k in (1, 2, 3)])          # 3 x 36
MU = 0.3                                                                           # ridge on the correction (chosen by hold-out)


def measured():
    d = json.load(open(os.path.join(ROOT, 'results', 'ssf_f828_lelong2008.json')))
    return np.array(d['wl_5nm'], float), {k: np.array(v) / 100 for k, v in d['S_5nm'].items()}


def channel(p, wl5, m):
    g, d, a = np.exp(p[0]), p[1], p[2:]                # p[0] = log gain
    s = np.interp(WL - d, wl5, m, left=0, right=0)
    return g * s * np.exp(a @ BASIS)


def fit_channel(A, y, wl5, m, mu=MU):
    w = 1 / np.maximum(y, 0.02 * y.max())
    def res(p): return np.r_[(A @ channel(p, wl5, m) - y) * w, np.sqrt(mu * len(y)) * p[2:]]
    s0 = np.interp(WL, wl5, m, left=0, right=0); g0 = (A @ s0 @ y) / (A @ s0 @ (A @ s0))
    best = None
    for d0 in (-6, -3, 0, 3, 6):                       # the shift makes the cost bumpy: a few starts
        r = least_squares(res, np.r_[np.log(g0), d0, 0, 0, 0], bounds=([-10, -8, -3, -3, -3], [10, 8, 3, 3, 3]),
                          x_scale='jac', diff_step=1e-3)
        if best is None or r.cost < best.cost: best = r
    return best.x


def fit(A, Y, mu=MU):
    wl5, M = measured(); ps = [fit_channel(A, Y[:, i], wl5, M[c], mu) for i, c in enumerate('RGBE')]
    return np.array([channel(p, wl5, M[c]) for p, c in zip(ps, 'RGBE')]), ps


def rel(A, Y, S): return 100 * np.sqrt(np.mean(((A @ S.T - Y) / np.maximum(Y, 0.02 * Y.max(0))) ** 2, 0))


def fit_all(A, Y, N, mu=MU):
    """Same outputs as ssf_estimate.fit_all: (S4, params, stats incl. Passport predicted from an SG-only fit)."""
    S, ps = fit(A, Y, mu)
    pp = np.array([n.startswith('DSC00296') for n in N]); S_sg, _ = fit(A[~pp], Y[~pp], mu)
    stats = {c: {'fit_rel_rms_%': round(float(a), 2), 'passport_predicted_from_SG_rel_rms_%': round(float(b), 2)}
             for c, a, b in zip('RGBE', rel(A, Y, S), rel(A[pp], Y[pp], S_sg))}
    prm = {c: {'gain': round(float(np.exp(p[0])), 4), 'shift_nm': round(float(p[1]), 2), 'correction': np.round(p[2:], 3).tolist()}
           for c, p in zip('RGBE', ps)}
    return S, prm, stats


if __name__ == '__main__':
    import ssf_estimate as SE
    A, Y, N = SE.chart_data()
    _, _, st0 = SE.fit_all(A, Y, N)
    print('estimate (2-Gaussian)   fit / Passport-from-SG:', {c: (v['fit_rel_rms_%'], v['passport_predicted_from_SG_rel_rms_%']) for c, v in st0.items()})
    wl5, M = measured()
    S_raw = np.array([np.interp(WL, wl5, M[c], left=0, right=0) for c in 'RGBE'])
    k = np.array([(A @ S_raw[i] @ Y[:, i]) / (A @ S_raw[i] @ (A @ S_raw[i])) for i in range(4)])
    pp = np.array([n.startswith('DSC00296') for n in N])
    print('measured, gains only    fit:', rel(A, Y, S_raw * k[:, None]).round(2))
    for mu in (0.03, 0.1, 0.3, 1, 3):
        S, prm, st = fit_all(A, Y, N, mu)
        print(f'combined mu={mu:<5} fit / Passport-from-SG:', {c: (v['fit_rel_rms_%'], v['passport_predicted_from_SG_rel_rms_%']) for c, v in st.items()},
              ' shifts', [prm[c]['shift_nm'] for c in 'RGBE'])
