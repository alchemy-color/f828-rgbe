"""Camera Raw / Lightroom DCP profiles for the converted 3-channel F828 DNGs (UniqueCameraModel "Sony DSC-F828 3ch").

The DNGs hold white-balanced "virtual RGB" V = P.(raw4/n). Camera Raw maps V -> XYZ D50 with the profile's ForwardMatrix.
  1. Matrix (linear): FM = M (M.P = Adobe's 3x4 FM): renders exactly like Camera Raw's own 4-colour matrix path.
  2. Chart fit: a white-preserving 3x3 fitted on today's Passport + SG (DSC00296/297) under the measured 6474 K
     daylight, pulled toward M (smooth > lowest error). Scored leave-one-out.
  3. 3-channel versions of the user's F828 DCPs: their HueSatMap / LookTable / tone curve are copied unchanged and the
     matrix is M. Those tables act after the FM in ProPhoto linear, so the render is identical to the 4-colour original.
usage: python make_profiles.py [outdir]     (default: <project>/profiles)
"""
import os, struct, sys
import numpy as np
sys.path.insert(0, os.path.dirname(__file__))
import f828_to_3ch as F, dcp_read, chart_eval as CE

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UCM = 'Sony DSC-F828 3ch'                       # must equal the DNG's UniqueCameraModel (f828_to_3ch.write_dng)
import config
SOURCES = list({lbl.split(' (')[0]: p for lbl, p in [*config.get('dcps'), *config.looks()]}.items())   # (name, source DCP); looks win; missing skipped
LIGHT = os.path.join(ROOT, 'samples', 'chart_shoot_daylight.csv')
LINEAR = [0.0, 0.0, 1.0, 1.0]


def srat(v, d=10000): return [(int(round(x * d)), d) for x in np.ravel(v)]


def write_dcp(path, tags):
    with open(path, 'wb') as f: f.write(dcp_bytes(tags))


def dcp_bytes(tags):
    """DCP = TIFF-like file, magic 'IIRC'. tags: [(tag, type, values)]."""
    T = sorted(tags, key=lambda t: t[0])

    def enc(typ, val):
        if typ in (1, 7): return bytes(val), len(val)
        if typ == 2: return val, len(val)
        if typ == 3: return struct.pack('<%dH' % len(val), *val), len(val)
        if typ == 4: return struct.pack('<%dI' % len(val), *val), len(val)
        if typ == 11: return struct.pack('<%df' % len(val), *val), len(val)
        if typ in (5, 10): return b''.join(struct.pack('<II' if typ == 5 else '<ii', a, b) for a, b in val), len(val)
    n = len(T); off = 8 + 2 + 12 * n + 4; blob = b''; offs = {}
    for tag, typ, val in T:
        rb, _ = enc(typ, val)
        if len(rb) > 4: blob += b'\0' * (len(blob) % 2); offs[tag] = off + len(blob); blob += rb
    ent = b''
    for tag, typ, val in T:
        rb, cnt = enc(typ, val)
        ent += struct.pack('<HHI', tag, typ, cnt) + (rb.ljust(4, b'\0') if len(rb) <= 4 else struct.pack('<I', offs[tag]))
    return b'IIRC' + struct.pack('<I', 8) + struct.pack('<H', n) + ent + b'\0\0\0\0' + blob


def matrix_tags(cal, name, curve=LINEAR, fm21=None, ucm=UCM):
    """Dual-illuminant matrices (Standard A + D65) of the projection's calibration (scripts/wbcal.py), the same the
    converter writes into the DNG; fm21 replaces the D65 ForwardMatrix (chart fit, ColorMatrix-only sources)."""
    import wbcal
    t = [(50708, 2, (ucm + '\0').encode())] + wbcal.tags(cal, fm21) + [
         (50936, 2, (name + '\0').encode('utf8')), (50941, 4, [0]), (50942, 2, b'F828 RGBE project\0'),
         (50932, 2, b'com.adobe\0')]
    if curve is not None: t += [(50940, 11, [float(v) for v in curve])]
    return t


def table_tags(d):
    t = []
    if 'HueSatMap1' in d:
        t += [(50937, 4, [int(v) for v in d['HueSatMapDims']]), (50938, 11, [float(v) for v in d['HueSatMap1']]),
              (50939, 11, [float(v) for v in d.get('HueSatMap2', d['HueSatMap1'])])]
        if 'HueSatMapEncoding' in d: t += [(51107, 4, [int(d['HueSatMapEncoding'][0])])]
    if 'LookTable' in d:
        t += [(50981, 4, [int(v) for v in d['LookTableDims']]), (50982, 11, [float(v) for v in d['LookTable']])]
        if 'LookTableEncoding' in d: t += [(51108, 4, [int(d['LookTableEncoding'][0])])]
    if 'BaselineExposureOffset' in d: t += [(51109, 10, srat(d['BaselineExposureOffset']))]
    if 'DefaultBlackRender' in d: t += [(51110, 4, [int(d['DefaultBlackRender'][0])])]
    return t


DOWNLOADS = ('Calibrated', 'Calibrated linear', 'Real SOOC', 'Standard SOOC')


def download(name):
    """The apps' Profile choices as DCP bytes: the same matrices, tables and curve the converter embeds in the DNG."""
    import wbcal
    if name.startswith('Calibrated'):                            # no curve = Camera Raw's own, as in the DNG
        return dcp_bytes(matrix_tags(wbcal.calibration('adobe'), 'F828 ' + name, LINEAR if name.endswith('linear') else None))
    d = dcp_read.read(dict(config.looks())[name])
    return dcp_bytes(matrix_tags(wbcal.calibration('adobe', look=True), profile_name(d, name), d.get('ToneCurve')) + table_tags(d))


def chart_fit(P, M, lam=0.02):
    """White-preserving 3x3 on V for DSC00296 + DSC00297 under the measured light; LOO score."""
    import json
    cfgs = json.load(open(os.path.join(ROOT, 'samples', 'charts.json')))
    CE.DATA_ONLY = True; CE.LIGHT = LIGHT
    V, X = [], []
    for s in ('DSC00296', 'DSC00297'):
        C, Xr, _ = CE.evaluate(s, cfgs[s]); V.append(C @ P.T); X.append(Xr)
    V, X = np.vstack(V), np.vstack(X)
    Mf = CE.fit(V, X, M, lam=lam, white=np.ones(3))
    pred = np.array([V[i] @ CE.fit(np.delete(V, i, 0), np.delete(X, i, 0), M, lam=lam, white=np.ones(3)).T for i in range(len(V))])
    return Mf, {'n': len(V), 'loo_mean': float(CE.de(pred, X).mean()), 'fit_mean': float(CE.de(V @ Mf.T, X).mean()),
                'matrix_mean': float(CE.de(V @ M.T, X).mean())}


def main(out):
    os.makedirs(out, exist_ok=True)
    P, M = F.virtual_rgb()
    made = []; notes = {}
    def put(name, tags):
        p = os.path.join(out, f'{UCM} - {name}.dcp'); write_dcp(p, tags); made.append(p)
    import wbcal
    cal = wbcal.calibration('adobe')
    put('Matrix (linear)', matrix_tags(cal, 'F828 3ch Matrix (linear)'))
    Mf, sc = chart_fit(P, M)
    put('Chart fit 6474K (linear)', matrix_tags(cal, 'F828 3ch Chart fit 6474K (linear)', fm21=Mf))
    projs = ['adobe', *F.OPT_LIGHTS, *('rgb-' + k for k in F.OPT_LIGHTS), *('edn-' + k for k in F.OPT_LIGHTS)]
    for name, src in SOURCES:
        if not os.path.isfile(src): print('missing (skipped):', src); continue
        d = dcp_read.read(src)
        curve = d['ToneCurve'] if 'ToneCurve' in d else None     # none -> Camera Raw's default curve, as in the source
        pn = profile_name(d, name)
        if 'ForwardMatrix1' not in d:                            # ColorMatrix-only profile: Camera Raw inverts CM
            Ms, notes[name] = cm_only_equivalent(d, P)           # (Adobe projection only)
            put(name, matrix_tags(cal, pn, curve, fm21=Ms) + table_tags(d)); continue
        assert np.allclose(d['ForwardMatrix1'], F.FM, atol=1e-3), f'{name}: FM differs from Adobe FM, cannot carry over'
        for pr in projs:                                         # same tables on every projection's DNGs
            lc = wbcal.calibration(pr, look=True); suf = lc['suffix']
            path = os.path.join(out, f'{UCM}{suf} - {name}.dcp')
            write_dcp(path, matrix_tags(lc, pn, curve, ucm=UCM + suf) + table_tags(d)); made.append(path)
        notes[name] = 'tables unchanged, matrix fitted to Adobe 4ch on every projection'
    for key in [*F.OPT_LIGHTS, *('rgb-' + k for k in F.OPT_LIGHTS), *('edn-' + k for k in F.OPT_LIGHTS)]:   # optimised / emerald-denoise: own camera name, matrix only
        if not os.path.isfile(F.SSF_JSON): break
        c = wbcal.calibration(key); suf = c['suffix']
        p = os.path.join(out, f'{UCM}{suf} - Matrix (linear).dcp')
        t = matrix_tags(c, f'F828 3ch{suf} Matrix (linear)', ucm=UCM + suf)
        write_dcp(p, t); made.append(p)
    return made, Mf, sc, notes


def profile_name(d, name):
    pn = d.get('ProfileName')
    if isinstance(pn, np.ndarray): pn = bytes(pn.astype('uint8')).split(b'\0')[0].decode('utf8', 'replace')
    pn = (pn or f'F828 3ch {name}').strip()
    # Camera Raw makes a profile named exactly "Adobe Standard" / "Adobe Color"... the camera's default, which would
    # override the look embedded in the DNG: keep Adobe's names for Adobe's own files only
    return f'F828 3ch {pn}' if pn.startswith('Adobe ') else pn


def cm_only_equivalent(d, P):
    """Camera Raw without a ForwardMatrix: XYZ = Bradford(white->D50) . pinv(CM) . diag(n). Fixed at D65 (daylight),
    projected onto the DNG's 3 channels (least squares), white kept at D50. Returns (M, error note)."""
    import colour
    CM = d['ColorMatrix2'] if 'ColorMatrix2' in d else d['ColorMatrix1']
    W = np.array(CE.WHITE_D65) if hasattr(CE, 'WHITE_D65') else np.array([0.9505, 1, 1.0890])
    n = CM @ W; n = n / n.max()
    B = colour.adaptation.matrix_chromatic_adaptation_VonKries(W, CE.D50, transform='Bradford')
    FMe = B @ np.linalg.pinv(CM) @ np.diag(n)
    FMe = FMe * (CE.D50 / (FMe @ np.ones(4)))[:, None]          # white -> D50 exactly
    Ms = FMe @ np.linalg.pinv(P)
    Ms = Ms * (CE.D50 / (Ms @ np.ones(3)))[:, None]
    # error of the projection on the charts' colours
    import json
    cfgs = json.load(open(os.path.join(ROOT, 'samples', 'charts.json'))); CE.DATA_ONLY = True; CE.LIGHT = LIGHT
    C = np.vstack([CE.evaluate(s, cfgs[s])[0] for s in ('DSC00296', 'DSC00297')])
    e = CE.de((C @ P.T) @ Ms.T, C @ FMe.T)
    return Ms, f'approximate (CM-only profile, fixed at D65): dE00 vs 4-colour mean {e.mean():.2f}, max {e.max():.2f}'


if __name__ == '__main__':
    np.set_printoptions(precision=4, suppress=True)
    made, Mf, sc, notes = main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'profiles'))
    print('\n'.join(made)); print('chart-fit FM:\n', Mf); print(sc); print(notes)
