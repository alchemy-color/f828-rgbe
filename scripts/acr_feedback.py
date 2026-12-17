"""Closed loop: how Camera Raw renders a look compared with jpeg_look's model of the DNG pipeline.

python scripts/acr_feedback.py <folder of Camera Raw TIFFs> <folder of the DCPs they were rendered with>
The TIFFs: DSC00305 / DSC00314 (Passport, 4776 K / tungsten) with Real and Standard embedded, no edits, white balance
from the DNG, ProPhoto 16-bit. -> results/real/acr_feedback.json: grey level ratio Camera Raw / model against model level
(pooled), and saturation ratio per light. jpeg_look pre-compensates its tone curve and tables with it.
"""
import json, os, sys
import numpy as np, colour, tifffile
sys.path.insert(0, os.path.dirname(__file__))
import chart_eval as CE, jpeg_look as JL, dcp_read, f828_to_3ch as F

OUT = os.path.join(JL.ROOT, 'results', 'real', 'acr_feedback.json')
SHOTS = (('DSC00305', 'D'), ('DSC00314', 'A'))
PP = colour.RGB_COLOURSPACES['ProPhoto RGB']


def pts(shot):
    c = json.load(open(os.path.join(JL.ROOT, 'samples', 'charts.json')))[shot]; P, N = [], []
    for g in c['grids']: P += list(CE.lattice(g['corners'], g['nx'], g['ny']) * 1.643 * 2); N += g['names']
    return np.array(P), N


def measure(tifs, dcps):
    img = {s: F.load4(JL.cal_file(s, 'SRF'), half=True)[0] for s, _ in SHOTS}; lum, ratio, sat = [], [], {'A': [], 'D': []}
    for mode in ('Real', 'Standard'):
        d = dcp_read.read(os.path.join(dcps, f'Sony DSC-F828 - {mode} SOOC.dcp'))
        T1, T2 = (np.array(d[k]).reshape(36, 8, 3) for k in ('HueSatMap1', 'HueSatMap2')); k = np.array(d['ToneCurve']).reshape(-1, 2)
        cur = lambda v: np.interp(np.clip(v, 0, 1), k[:, 0], k[:, 1])
        for shot, ses in SHOTS:
            P, N = pts(shot); s = JL.SESSIONS[ses]; n = JL.neutral_from(*s['wb']); w = JL.split_A(s['cct'])
            raw = np.array([np.median(img[shot][int(y / 2) - 7:int(y / 2) + 7, int(x / 2) - 7:int(x / 2) + 7].reshape(-1, 4), 0) for x, y in P])
            m = JL.rgb_tone(np.clip(JL.apply_lut(np.clip(JL.to_pp(raw, n) * 2 ** JL.EV, 0, None), w * T1 + (1 - w) * T2, 36, 8), 0, 1), cur)
            f = [x for x in os.listdir(tifs) if x.startswith(f'{shot} - {mode}') and x.endswith('.tif')][0]
            im = tifffile.imread(os.path.join(tifs, f)).astype(float) / 65535
            a = PP.cctf_decoding(np.array([np.median(im[int(y) - 14:int(y) + 14, int(x) - 14:int(x) + 14].reshape(-1, 3), 0) for x, y in P]))
            neu = np.array([q.startswith('NEU') or q[0] == 'D' for q in N]); lum += list(m[neu].mean(1)); ratio += list(a[neu].mean(1) / m[neu].mean(1))
            s0, s1 = JL.rgb_to_hsv(m)[1], JL.rgb_to_hsv(a)[1]; ch = s0 > 0.15; sat[ses].append(float(np.median(s1[ch] / s0[ch])))
    lum, ratio = np.array(lum), np.array(ratio); o = np.argsort(lum)
    co = np.polyfit(np.log(lum), np.log(ratio), 3)                            # smooth in log-log
    grid = np.geomspace(lum.min(), 1, 24)
    return {'lum': grid.round(5).tolist(), 'ratio': np.exp(np.polyval(co, np.log(grid))).round(4).tolist(),
            'sat': {k: round(float(np.mean(v)), 4) for k, v in sat.items()}, 'samples': [lum[o].round(4).tolist(), ratio[o].round(4).tolist()]}


if __name__ == '__main__':
    r = measure(*sys.argv[1:3]); json.dump(r, open(OUT, 'w'), indent=1)
    print('ratio', dict(zip(r['lum'][::4], r['ratio'][::4])), 'sat', r['sat'])


def table_feedback(mode, shot, jpg_stem, tif, wb_xy, lam=2.0, lmin=25, keep=None):
    """Per-hue correction of a look's tungsten table from one Camera Raw render of a chart: hue shift, saturation and
    value ratios render -> camera JPEG at each patch, mapped back to the table's input HSV and smoothed into a 36 x 8
    correction (identity where there are no patches). Patches darker than L* lmin left out (JPEG noise reduction)."""
    from PIL import Image
    sR = colour.RGB_COLOURSPACES['sRGB']
    c = json.load(open(os.path.join(JL.ROOT, 'samples', 'charts.json')))[shot]; g = c['grids'][0]
    P = CE.lattice(g['corners'], g['nx'], g['ny']) * 1.643 * 2
    box = lambda im, dy=0, dx=0: np.array([np.median(im[int(y - dy) - 12:int(y - dy) + 12, int(x - dx) - 12:int(x - dx) + 12].reshape(-1, im.shape[2]), 0) for x, y in P])
    a = PP.cctf_decoding(box(tifffile.imread(tif).astype(float) / 65535))
    _, _, info = JL.samples(JL.cal_file(jpg_stem, 'SRF'), JL.cal_file(jpg_stem, 'JPG'))
    jv = sR.cctf_decoding(box(np.asarray(Image.open(JL.cal_file(jpg_stem, 'JPG'))).astype(float) / 255, 2 * info['dy'], 2 * info['dx']))
    j = colour.XYZ_to_RGB(colour.RGB_to_XYZ(jv, sR.whitepoint, CE.D50xy, sR.matrix_RGB_to_XYZ, 'Bradford'), PP.whitepoint, PP.whitepoint, PP.matrix_XYZ_to_RGB)
    img = F.load4(JL.cal_file(shot, 'SRF'), half=True)[0]; x0, y0 = wb_xy
    n = np.median(img[y0 - 10:y0 + 10, x0 - 10:x0 + 10].reshape(-1, 4), 0); n = n / n.max()
    raw = np.array([np.median(img[int(y / 2) - 6:int(y / 2) + 6, int(x / 2) - 6:int(x / 2) + 6].reshape(-1, 4), 0) for x, y in P])
    x = np.clip(JL.to_pp(raw, n) * 2 ** JL.EV, 1e-6, None)
    d = dcp_read.read(os.path.join(JL.ROOT, 'data', 'looks', f'Sony DSC-F828 - {mode} SOOC.dcp'))
    k = np.array(d['ToneCurve']).reshape(-1, 2); inv = lambda v: np.interp(np.clip(v, 0, 1), k[:, 1], k[:, 0])
    ha, sa, va = JL.rgb_to_hsv(np.clip(a, 1e-6, None)); hj, sj, vj = JL.rgb_to_hsv(np.clip(j, 1e-6, None))
    hx, sx, vx = JL.rgb_to_hsv(x)
    Lj = colour.XYZ_to_Lab(colour.RGB_to_XYZ(j, PP.whitepoint, PP.whitepoint, PP.matrix_RGB_to_XYZ), CE.D50xy)[:, 0]
    ok = (Lj > lmin) & (sx > 0.05) & (a.max(1) < 0.97) & (j.max(1) < 0.97)
    if keep is not None: ok &= keep
    dh = np.mod(hj - ha + 3, 6) - 3; rs = sj / sa; rv = inv(vj) / np.clip(inv(va), 1e-6, None)
    ytar = JL.hsv_to_rgb(hx + dh, np.clip(sx * rs, 0, 1), vx * rv)
    C = JL.fit_lut(x[ok], ytar[ok], lam=lam)
    return C, int(ok.sum())


def default_curve(pairs, out=os.path.join(JL.ROOT, 'results', 'real', 'acr_default_curve.json')):
    """Camera Raw's own tone curve (used when a profile has none, e.g. Calibrated), measured from renders of the same
    DNG with the Calibrated and Calibrated linear profiles: max channel in -> max channel out (Adobe's RGB tone keeps the
    max/min on the curve). Measured up to ~0.3 linear; above, a smooth power roll-off to (1, 1) with matching slope."""
    x, y = [], []
    for lin, cal in pairs:
        a = PP.cctf_decoding(tifffile.imread(lin)[::3, ::3].astype(float) / 65535).reshape(-1, 3).max(1)
        b = PP.cctf_decoding(tifffile.imread(cal)[::3, ::3].astype(float) / 65535).reshape(-1, 3).max(1)
        x.append(a); y.append(b)
    x, y = np.concatenate(x), np.concatenate(y); ok = (x > 1e-4) & (x < 0.99) & (y < 0.99)
    g = np.geomspace(2e-4, 1, 60); e = np.digitize(x[ok], g); X, Y = [0.0], [0.0]
    for i in range(1, len(g)):
        m = e == i
        if m.sum() > 200: X.append(float(np.median(x[ok][m]))); Y.append(float(np.median(y[ok][m])))
    X, Y = np.array(X), np.maximum.accumulate(np.array(Y))
    x0, y0 = X[-1], Y[-1]; s = (np.log(Y[-1]) - np.log(Y[-4])) / (np.log(X[-1]) - np.log(X[-4])) * y0 / x0   # slope at x0
    k = s * (1 - x0) / (1 - y0)                                                  # y = 1 - (1-y0)((1-x)/(1-x0))^k
    xt = np.linspace(x0, 1, 12)[1:]; yt = 1 - (1 - y0) * ((1 - xt) / (1 - x0)) ** k
    X, Y = np.r_[X, xt], np.r_[Y, yt]
    r = {'x': X.round(5).tolist(), 'y': Y.round(5).tolist(), 'measured_to': round(float(x0), 4)}
    json.dump(r, open(out, 'w'), indent=1); return r
