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
