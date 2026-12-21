"""Precompute everything the browser converter needs -> web/calib.json.

Per projection (rgb-<light>, adobe, <light>): P, n_ref, camera model and the two calibration slots (ColorMatrix,
ForwardMatrix, CCT). Plus the neutral-vs-temperature table (for CCT and interpolation), the camera WB presets and the
lens warp coefficients per focal length. The emerald-denoise (edn-) projections also carry their full 4ch matrix (the
filter runs in web/convert.js); FM_adobe gives the luminance row its guide uses.

    python scripts/export_web.py [out.json]
"""
import json, os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import f828_to_3ch as F, wbcal, lens as L, emerald_dn as E

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'web', 'calib.json')
r6 = lambda a: np.round(np.asarray(a, float), 7).tolist()


def projections():
    keys = [('rgb-' + k, f'R,G,B only, fitted for {v}') for k, v in F.OPT_LIGHTS.items()]
    keys += [('adobe', "Adobe matrix space (Camera Raw's own 4-colour colour)")]
    keys += [(k, f'4 channels, optimised for {v}') for k, v in F.OPT_LIGHTS.items()]
    keys += [('edn-' + k, f'Experimental: emerald denoise, {v}') for k, v in F.OPT_LIGHTS.items()]

    out = {}
    for k, label in keys:
        cal = wbcal.calibration(k); P = cal['P']
        s = cal['slots']
        out[k] = {'label': label, 'P': r6(P), 'n_ref': r6(cal['n_ref']), 'model': 'DSC-F828 3ch' + cal['suffix'],
                  'peak': 1.0, 'native_ev': F.NATIVE_EV,
                  'slots': {str(c): {'CM': r6(s[c][0]), 'FM': r6(s[c][1]), 'T': float(s[c][3])} for c in (17, 21)}}
        ls = wbcal.calibration(k, look=True)['slots']                          # with an embedded look (Adobe-fitted)
        out[k]['look_slots'] = {str(c): {'CM': r6(ls[c][0]), 'FM': r6(ls[c][1]), 'T': float(ls[c][3])} for c in (17, 21)}
        if k.startswith('edn-'): out[k]['fm_full'] = r6(E.fm_full(k[4:]))
    return out


def looks():
    """Embeddable looks fitted in this project (data/looks: Real / Standard SOOC); third-party DCPs are not published."""
    import config, dcp_read
    out = []
    for label, p in config.looks():
        if not (os.path.isfile(p) and os.path.abspath(p).startswith(os.path.join(ROOT, 'data', 'looks'))): continue
        d = dcp_read.read(p); name = d['ProfileName']
        if not isinstance(name, str): name = bytes(np.asarray(name, 'uint8')).split(b'\0')[0].decode()
        r6 = lambda k: [round(float(v), 6) for v in d[k]]
        lk = {'label': label, 'name': name, 'curve': r6('ToneCurve'), 'ev_offset': float(d.get('BaselineExposureOffset', [0])[0])}
        if 'HueSatMap1' in d: lk['hsm'] = {'dims': [int(v) for v in d['HueSatMapDims']], 't1': r6('HueSatMap1'), 't2': r6('HueSatMap2')}
        if 'LookTable' in d: lk['lut'] = {'dims': [int(v) for v in d['LookTableDims']], 't': r6('LookTable')}
        out.append(lk)
    return out


if __name__ == '__main__':
    Ts = list(range(2000, 12001, 25))
    lens = {}
    for f10 in range(71, 511):
        f = f10 / 10
        k, zoom = L.warp_coeffs(f); lens[f'{f:.1f}'] = {'k': r6(k), 'zoom': round(float(zoom), 6)}      # distortion
    ac = json.load(open(os.path.join(ROOT, 'results', 'real', 'acr_default_curve.json')))   # Camera Raw's curve, measured
    res = {'version': 1, 'lights': F.OPT_LIGHTS, 'default_proj': 'adobe', 'looks': looks(),
           'acr_curve': [v for xy in zip(ac['x'], ac['y']) for v in xy],
           'projections': projections(),
           'neutral_T': {'T': Ts, 'n': r6([wbcal.neutral_T(T) for T in Ts])}, 'ref_T': wbcal.REF_T,
           'presets': {k: r6(wbcal.preset_neutral(k)) for k in wbcal.SONY_K},
           'lens': lens, 'ca': L.data()['ca']['fit'], 'FM_adobe': r6(F.FM), 'CM4': {'17': r6(F.CM_A), '21': r6(F.CM_D65)}, 'edn': {'radius': E.RADIUS, 'eps': E.EPS}}
    json.dump(res, open(OUT, 'w'), separators=(',', ':'))
    # the Tech view's data (gui/server.py tech_data), next to calib.json
    sys.path.insert(0, os.path.join(ROOT, 'gui')); import server
    TECH = os.path.join(os.path.dirname(OUT), 'tech.json')
    json.dump(server.tech_data(), open(TECH, 'w'), separators=(',', ':'))
    print(TECH, os.path.getsize(TECH) // 1024, 'KB')
    print(OUT, os.path.getsize(OUT) // 1024, 'KB', list(res['projections']))
