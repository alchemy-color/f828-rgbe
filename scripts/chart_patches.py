"""Collect the chart patches of the real shots for the Calibrated correction (wbcal.chart_correction).

-> results/chart_patches.json: per shot, the white-balanced 4-channel camera values (raw / chart neutral, exposure set
from the greys), the reference XYZ (chart spectra x the light measured at the shoot, Bradford-adapted to D50), the
neutral and the light's CCT. Kept as data so the correction needs no raws (public repo, browser).
"""
import json, os, sys
import numpy as np, colour
sys.path.insert(0, os.path.dirname(__file__))
import chart_eval as CE

ROOT = CE.ROOT; OUT = os.path.join(ROOT, 'results', 'chart_patches.json')


def main():
    cfgs = json.load(open(os.path.join(ROOT, 'samples', 'charts.json'))); CE.DATA_ONLY = True; out = {}
    for shot, cfg in cfgs.items():
        if not cfg.get('light'): continue
        C, X, names = CE.evaluate(shot, cfg)
        _, Xw = CE.ref_under_light(cfg['chart'], names[:1], os.path.join(ROOT, cfg['light']))
        out[shot] = {'chart': cfg['chart'], 'names': names, 'cam': np.round(C, 6).tolist(), 'XYZ': np.round(X, 6).tolist(),
                     'n4': np.round(CE.LAST_N4, 6).tolist(), 'cct': round(float(colour.xy_to_CCT(colour.XYZ_to_xy(Xw), 'McCamy 1992')))}
        print(shot, cfg['chart'], len(names), 'patches', out[shot]['cct'], 'K')
    json.dump(out, open(OUT, 'w'))


if __name__ == '__main__':
    main()
