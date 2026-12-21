"""Emerald denoising on the real charts: colour (patch medians vs reference) and noise (Lab spread inside patches).

Methods, all through matrices from the estimated curves for the measured daylight (or Adobe's):
  Adobe FM | R,G,B only (curves) | Full 4ch (curves, no smoothing) | Full 4ch + emerald denoise (edn)
Caveat: the curves were fitted to DSC00296 + DSC00297, so colour on those two is not independent; DSC00294 is.
-> results/emerald_dn_eval.json, results/emerald_dn_crops.jpg. Needs the chart raws, which are not in the public repository.
"""
import json, os, sys
import numpy as np, colour
from PIL import Image, ImageDraw
import f828_to_3ch as F, chart_eval as CE, emerald_dn as E, ssf_estimate as SE

ROOT = E.ROOT
CFG = json.load(open(os.path.join(ROOT, 'samples', 'charts.json')))


def rgb_only_fm(key='daylight'):
    return np.c_[E.fm_rgb(key), np.zeros(3)]


def _rgb_only_fm_old(key='daylight'):
    s = json.load(open(F.SSF_JSON)); S4 = np.array(s['S4'])
    path = dict(SE.TEST_LIGHTS)[F.OPT_LIGHTS[key]]
    R = SE.public_R(); L = SE.light_on_grid(path); Xw = SE.CMF @ L; X = (R * L) @ SE.CMF.T / Xw[1]; Xw = Xw / Xw[1]
    Bm = colour.adaptation.matrix_chromatic_adaptation_VonKries(Xw, CE.D50, transform='Bradford')
    C = ((R * L) @ S4.T) / (S4 @ L)
    m3 = CE.fit(C[:, :3], X @ Bm.T, F.FM[:, :3], lam=0, white=np.ones(3))
    return np.c_[m3, np.zeros(3)]                       # as a 3x4 with E unused


def boxes(img, grids, prev_w=1000, frac=0.28):
    s = img.shape[1] / prev_w; out = []
    for g in grids:
        P = CE.lattice(g['corners'], g['nx'], g['ny']); pitch = np.linalg.norm(P[1] - P[0]) * s; w = max(2, int(frac * pitch))
        for (x, y), nm in zip(P, g['names']):
            if nm is not None: out.append((nm, g['page'], int(y * s), int(x * s), w))
    return out


def lab(X): return colour.XYZ_to_Lab(np.clip(X, 1e-6, None), CE.D50xy)


def run(shot, light_key='daylight'):
    cfg = CFG[shot]
    CE.DATA_ONLY = True; CE.LIGHT = SE.LIGHT if shot in ('DSC00296', 'DSC00297') else None   # 294: other day, D50 ref
    Cu, Xu, Nu = CE.evaluate(shot, cfg); n4 = CE.LAST_N4; CE.DATA_ONLY = False
    ref = dict(zip(Nu, Xu))
    img = F.load4(os.path.join(ROOT, 'samples', shot + '.SRF'), half=True)[0]
    wbi = img / n4
    fm = E.fm_full(light_key)
    meths = {'Adobe FM': (F.FM, wbi), 'R,G,B only': (rgb_only_fm(light_key), wbi),
             'Adobe + same smoothing (control)': (F.FM, E.denoise(wbi, n4, F.FM, E.RADIUS / 2)),
             'Full 4ch (noisy)': (fm, wbi), 'Full 4ch + emerald denoise': (fm, E.denoise(wbi, n4, fm, E.RADIUS / 2))}
    bx = [b for b in boxes(img, cfg['grids']) if b[0] in ref]
    refs = cgref = CE.cgats_lab(CE.REF[cfg['chart']])
    nl = cfg['neutrals'] if cfg['neutrals'] != 'auto' else [k for k, v in refs.items() if abs(v[1]) < 1.5 and abs(v[2]) < 2.5 and 30 < v[0] < 90]
    res = {'shot': shot, 'chart': cfg['chart'], 'n_patches': len(bx), 'light_key': light_key,
           'reference': 'measured light' if CE.LIGHT else 'chart D50 Lab', 'methods': {}}
    imgs = {}
    for name, (M, x) in meths.items():
        XYZ = np.einsum('ij,hwj->hwi', M, x); imgs[name] = XYZ
        med, noise, pages = [], [], []
        for nm, pg, Y, X, w in bx:
            b = XYZ[Y - w:Y + w + 1, X - w:X + w + 1].reshape(-1, 3); med.append(np.median(b, 0)); pages.append(pg)
        med = np.array(med); pages = np.array(pages); Xr = np.array([ref[b[0]] for b in bx])
        neu = np.array([b[0] in nl for b in bx])
        g = {p: np.median(Xr[neu & (pages == p), 1] / med[neu & (pages == p), 1]) for p in set(pages)}
        gp = np.array([g[p] for p in pages])
        d = CE.de(med * gp[:, None], Xr)
        for (nm, pg, Y, X, w), k in zip(bx, gp):     # noise: rms Lab distance of pixels from the patch median
            b = XYZ[Y - w:Y + w + 1, X - w:X + w + 1].reshape(-1, 3) * k; L = lab(b)
            noise.append(float(np.sqrt(((L - np.median(L, 0)) ** 2).sum(1).mean())))
        noise = np.array(noise); dark = Xr[:, 1] < 0.2
        res['methods'][name] = {'dE00_mean': round(float(d.mean()), 2), 'dE00_p90': round(float(np.percentile(d, 90)), 2),
                                'noise_Lab_rms_mean': round(float(noise.mean()), 2),
                                'noise_Lab_rms_dark_patches': round(float(noise[dark].mean()), 2),
                                'noise_gain': round(float(np.linalg.norm(M / n4)), 2)}
    return res, imgs, bx


if __name__ == '__main__':
    out = []; crops = []
    for shot in ('DSC00296', 'DSC00297', 'DSC00294'):
        r, imgs, bx = run(shot); out.append(r); print(json.dumps(r, indent=1))
        if shot == 'DSC00297':                          # 100% crops of the SG centre, same exposure for every method
            ys = [b[2] for b in bx]; xs = [b[3] for b in bx]; cy, cx = int(np.median(ys)), int(np.median(xs)); h = 110
            k = 0.5 / np.percentile(imgs['Adobe FM'][..., 1], 99)
            for name, XYZ in imgs.items():
                c = np.einsum('ij,hwj->hwi', F.XYZ_D50_TO_SRGB, XYZ[cy - h:cy + h, cx - h:cx + h] * k)
                c = np.clip(c, 0, 1); c = np.where(c <= 0.0031308, 12.92 * c, 1.055 * c ** (1 / 2.4) - 0.055)
                im = Image.fromarray((c * 255).astype(np.uint8)).resize((2 * 2 * h, 2 * 2 * h), Image.NEAREST)
                ImageDraw.Draw(im).text((6, 6), name, fill=(255, 255, 0)); crops.append(im)
    W = sum(c.width for c in crops); sheet = Image.new('RGB', (W, crops[0].height))
    x = 0
    for c in crops: sheet.paste(c, (x, 0)); x += c.width
    sheet.save(os.path.join(ROOT, 'results', 'emerald_dn_crops.jpg'), quality=92)
    json.dump(out, open(os.path.join(ROOT, 'results', 'emerald_dn_eval.json'), 'w'), indent=1)
