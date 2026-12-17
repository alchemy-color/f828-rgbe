"""Sony DSC-F828 (RGBE 4-colour CFA) .SRF -> standard 3-channel DNG that Resolve & co. can read.

Pipeline (same maths as Camera Raw's 4-colour path, so colour is preserved exactly for matrix profiles):
  raw 4ch (R,G,B,E) -> black/white -> demosaic (bilinear per plane, or exact half-size)
  -> white balance in native 4ch space (diag 1/n)
  -> P (3x4): a "virtual 3-channel F828" = Adobe ForwardMatrix row space, rotated to be as close as possible to
     the camera's own R,G,B channels and normalised so white = (1,1,1)
  -> write DNG: 3 samples, ForwardMatrix1 = M (3x3) with M.P == FM exactly, ColorMatrix1 = inv(M), D50.
Camera Raw itself reduces 4->3 with the 3x4 ForwardMatrix, so nothing Camera Raw uses is lost.
Modes: linear (LinearRaw, 3 samples/pixel) or bayer (re-mosaicked RGGB CFA DNG: the most compatible).
Optional --dcp copies a DCP's HueSatMap/LookTable/tone curve (e.g. the user's calibrated F828 DCP) into the DNG:
those tables act after the FM in ProPhoto-linear, so they mean the same thing here.

usage: python f828_to_3ch.py in.SRF out.dng [--mode bayer|linear] [--wb asshot|daylight|cloudy|shade|tungsten|x,y,w,h]
       [--proj adobe|rgb-daylight|<light>|edn-<light>] [--dcp prof.dcp] [--half] [--ev N] [--rotate 0|90|180|270]
       [--denoise 0..1] [--no-lens]
"""
import argparse, struct, sys, os
import numpy as np, rawpy
from scipy.ndimage import convolve
sys.path.insert(0, os.path.dirname(__file__))
import dcp_read

# Adobe / dcraw / LibRaw F828 data (identical in all three; rows R,G,B,E; XYZ -> camera)
CM_A = np.array([[0.8771, -0.3148, -0.0125], [-0.5926, 1.2567, 0.3815], [-0.0871, 0.1575, 0.6633], [-0.4678, 0.8486, 0.4548]])
CM_D65 = np.array([[0.7925, -0.1910, -0.0776], [-0.8227, 1.5459, 0.2998], [-0.1517, 0.2198, 0.6817], [-0.7241, 1.1401, 0.3481]])
FM = np.array([[0.7281, 0.2721, 0.0203, -0.0562], [0.3961, 0.6730, -0.2625, 0.1934], [0.0328, -0.2171, 0.9508, 0.0586]])
WHITE = {'a': [1.0985, 1, 0.3558], 'd50': [0.9642, 1, 0.8249], 'd65': [0.9505, 1, 1.0890]}


import config
OPT_LIGHTS = {k: name for k, name, _ in config.get('lights')}   # key -> light name in results/ssf_f828.json (FM_opt_by_light)
SSF_JSON = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'results', 'ssf_f828.json')


def projection(name='adobe'):
    """-> (P, M, model suffix). 'adobe' = Adobe FM's row space (exact with all Adobe-based DCPs, incl. the user's);
    an OPT_LIGHTS key = the 3-D subspace that keeps the most colour under that light (from the estimated curves)."""
    if name in (None, '', 'adobe'):
        P, M = virtual_rgb(); return P, M, ''
    if name.startswith('rgb-'):                         # R,G,B only: DNG channels = the sensor's R,G,B; E dropped
        import emerald_dn
        return np.hstack([np.eye(3), np.zeros((3, 1))]), emerald_dn.fm_rgb(name[4:]), ' rgb ' + name[4:]
    if name.startswith('edn-'):                         # emerald denoise: full-accuracy matrix through Adobe's M
        import emerald_dn
        P, M = emerald_dn.projection(name[4:]); return P, M, ' edn ' + name[4:]
    import json
    fm = np.array(json.load(open(SSF_JSON))['FM_opt_by_light'][OPT_LIGHTS[name]])
    P, M = virtual_rgb(fm); return P, M, ' opt ' + name


def dropped_variance(wbi, P, step=4):
    """Share of the photo's colour variation (4ch chromaticities, brightness removed) that lies along the one 4-D
    direction the DNG cannot store (P's null space). 0 = nothing of the scene is lost by going to 3 channels."""
    c = wbi[::step, ::step].reshape(-1, 4); s = c.sum(1); c = c[s > 0.02][:, :] / s[s > 0.02, None]
    v = np.linalg.svd(P)[2][-1]; c = c - c.mean(0)
    tot = (c ** 2).sum(1).mean(); return float(((c @ v) ** 2).mean() / max(tot, 1e-12))


def black_of(r):
    """Black per CFA colour: MEDIAN of the masked columns right of the image (LibRaw's region, 3293-3343). LibRaw takes
    the mean, and a few of those columns catch light in bright frames: its R/G black grew with exposure (G 552 at
    1/15 s, 954 at 0.6 s against a true 496), over-subtracting R and G and turning shadows blue."""
    x0 = r.sizes.left_margin + r.sizes.width
    R = r.raw_image[:, x0:r.raw_image.shape[1] - 17].astype(np.float64); c = r.raw_colors[:, x0:r.raw_image.shape[1] - 17]
    return np.array([np.median(R[c == k]) for k in range(4)], np.float32)


def load4(path, half=False):
    """-> (H,W,4) float, 1.0 = clip, planes R,G,B,E; plus clip mask."""
    r = rawpy.imread(path)
    raw = r.raw_image_visible.astype(np.float32); col = r.raw_colors_visible
    black = black_of(r); white = float(r.white_level)
    assert r.num_colors == 4 and r.color_desc == b'RGBE', r.color_desc
    norm = (raw - black[col]) / (white - black[col])
    clip = raw >= white - 64
    if half:                                           # exact: one R,G,B,E per 2x2 cell, no interpolation
        h, w = (s // 2 * 2 for s in raw.shape)
        out = np.zeros((h // 2, w // 2, 4), np.float32); cm = np.zeros((h // 2, w // 2), bool)
        for dy in (0, 1):
            for dx in (0, 1):
                c = col[dy, dx]; out[..., c] = norm[dy:h:2, dx:w:2]; cm |= clip[dy:h:2, dx:w:2]
        return out, cm
    k = np.outer([1, 2, 1], [1, 2, 1]).astype(np.float32)   # bilinear for quarter-site planes
    out = np.zeros(raw.shape + (4,), np.float32)
    for c in range(4):
        m = (col == c).astype(np.float32)
        out[..., c] = convolve(norm * m, k, mode='mirror') / convolve(m, k, mode='mirror')
    cm = convolve(clip.astype(np.float32), k, mode='mirror') > 0
    return out, cm


def neutral(img, wb):
    """Camera neutral n (4,), max 1: from an illuminant via the matching ColorMatrix, or from a grey area x,y,w,h."""
    if isinstance(wb, (list, tuple, np.ndarray)):
        n = np.asarray(wb, float)
    elif wb in WHITE:
        n = (CM_A if wb == 'a' else CM_D65) @ np.array(WHITE[wb])   # d50: D65 matrix is close enough
    else:
        x, y, w, h = map(int, wb.split(',')); n = np.median(img[y:y + h, x:x + w].reshape(-1, 4), 0)
    return n / n.max()


def virtual_rgb(fm=FM):
    """P = D A FM: same row space as FM (so exact), closest to [I|0] (native R,G,B), rows sum to 1 (white = 1,1,1)."""
    A = np.hstack([np.eye(3), np.zeros((3, 1))]) @ np.linalg.pinv(fm)
    P = A @ fm
    D = np.diag(1 / P.sum(1)); P = D @ P
    M = np.linalg.inv(D @ A)                           # M @ P == FM
    assert np.allclose(M @ P, fm, atol=1e-9)
    return P, M


def srat(v, d=1000000): return [(int(round(x * d)), d) for x in np.ravel(v)]


# Raw-IFD (per image) tags; everything else goes into IFD0 with the preview.
RAW_ONLY = {51022, 254, 256, 257, 258, 259, 262, 273, 277, 278, 279, 284, 33421, 33422, 50710, 50711, 50713, 50714, 50717}
_BRAD = np.array([[0.9555766, -0.0230393, 0.0631636], [-0.0282895, 1.0099416, 0.0210077], [0.0122982, -0.0204830, 1.3299098]])
XYZ_D50_TO_SRGB = np.array([[3.2404542, -1.5371385, -0.4985314], [-0.9692660, 1.8760108, 0.0415560],
                            [0.0556434, -0.2040259, 1.0572252]]) @ _BRAD


def thumbnail(lin, M, width=256, ev=0.0):
    """8-bit sRGB preview from white-balanced virtual RGB (white = 1), auto exposure + the extra EV."""
    st = max(1, lin.shape[1] // width); t = lin[::st, ::st]
    xyz = np.einsum('ij,hwj->hwi', M, t); rgb = np.einsum('ij,hwj->hwi', XYZ_D50_TO_SRGB, xyz)
    y = xyz[..., 1]; g = min(0.18 / max(np.percentile(y, 50), 1e-4), 0.98 / max(np.percentile(y, 99.5), 1e-4))
    rgb = np.clip(rgb * g * 2 ** ev, 0, 1)
    rgb = np.where(rgb <= 0.0031308, 12.92 * rgb, 1.055 * rgb ** (1 / 2.4) - 0.055)
    return (rgb * 255 + .5).astype(np.uint8)


def _enc(typ, val):
    if typ == 1: return bytes(val), len(val)
    if typ in (2, 7): return val, len(val)
    if typ == 3: return struct.pack("<%dH" % len(val), *val), len(val)
    if typ == 4: return struct.pack("<%dI" % len(val), *val), len(val)
    if typ == 11: return struct.pack("<%df" % len(val), *val), len(val)
    if typ in (5, 10): return b"".join(struct.pack("<II" if typ == 5 else "<ii", a, b) for a, b in val), len(val)


def _ifd(T, start, img, next_ifd=0, sub=None):
    """One IFD at file offset `start`, followed by its out-of-line values and the image strip. Returns bytes."""
    T = sorted(T, key=lambda t: t[0]); n = len(T)
    data_off = start + 2 + 12 * n + 4; blob = b""; offs = {}
    for tag, typ, val in T:
        rb, _ = _enc(typ, val)
        if len(rb) > 4: blob += b"\0" * (len(blob) % 2); offs[tag] = data_off + len(blob); blob += rb
    blob += b"\0" * (len(blob) % 2); img_off = data_off + len(blob); ent = b""
    for tag, typ, val in T:
        if tag == 273: val = [img_off]
        if tag == 330: val = [sub]
        rb, cnt = _enc(typ, val)
        ent += struct.pack("<HHI", tag, typ, cnt) + (rb.ljust(4, b"\0") if len(rb) <= 4 else struct.pack("<I", offs[tag]))
    out = struct.pack("<H", n) + ent + struct.pack("<I", next_ifd) + blob + img
    return out + b"\0" * (len(out) % 2)


# Camera Raw renders the native SRF 1.28 EV below 'raw G = k -> Y = k' (DSC00297.tif vs its raw, pixel-aligned,
# -1.25..-1.35 EV from midtones to highlights). The DNGs carry this in BaselineExposure so they open at the same exposure.
NATIVE_EV = -1.28
ORIENT = {0: 1, 90: 6, 180: 3, 270: 8}   # clockwise degrees -> TIFF/DNG Orientation


def write_dng(path, data, cfa, tags_extra, model, thumb=None, orientation=1):
    """IFD0 = 8-bit sRGB preview (what Finder / Resolve's browser show) + camera tags; SubIFD = the raw."""
    h, w = data.shape[:2]; spp = 1 if cfa else 3
    img = np.ascontiguousarray(data.astype('<u2')).tobytes()
    T = [(254, 4, [0]), (256, 4, [w]), (257, 4, [h]), (258, 3, [16] * spp), (259, 3, [1]), (262, 3, [32803 if cfa else 34892]),
         (271, 2, b"SONY\0"), (272, 2, (model + "\0").encode()), (273, 4, [0]), (274, 3, [orientation]), (277, 3, [spp]), (278, 4, [h]),
         (279, 4, [len(img)]), (284, 3, [1]), (305, 2, b"f828_to_3ch\0"),
         (50706, 1, [1, 4, 0, 0]), (50707, 1, [1, 3, 0, 0]), (50708, 2, ("Sony " + model + "\0").encode()),
         (50714, 4, [0] * spp), (50717, 4, [65535] * spp)]
    if cfa: T += [(33421, 3, [2, 2]), (33422, 1, [0, 1, 1, 2]), (50710, 1, [0, 1, 2]), (50711, 3, [1]), (50713, 3, [1, 1])]
    T += tags_extra
    if thumb is None:
        body = _ifd(T, 8, img)
    else:
        th, tw = thumb.shape[:2]; timg = np.ascontiguousarray(thumb).tobytes()
        T0 = [t for t in T if t[0] not in RAW_ONLY] + [
            (254, 4, [1]), (256, 4, [tw]), (257, 4, [th]), (258, 3, [8, 8, 8]), (259, 3, [1]), (262, 3, [2]),
            (273, 4, [0]), (277, 3, [3]), (278, 4, [th]), (279, 4, [len(timg)]), (284, 3, [1]), (330, 4, [0])]
        T1 = [t for t in T if t[0] in RAW_ONLY]
        ifd0 = _ifd(T0, 8, timg, sub=0)                 # length does not depend on the SubIFD offset
        sub = 8 + len(ifd0)
        body = _ifd(T0, 8, timg, sub=sub) + _ifd(T1, sub, img)
    with open(path, "wb") as f:
        f.write(b"II*\0" + struct.pack("<I", 8) + body)


def profile_tags(dcp_path, name):
    d = dcp_read.read(dcp_path); t = [(50936, 2, (name + "\0").encode()), (50941, 4, [0]), (50932, 2, b"com.adobe\0")]
    if 'HueSatMap1' in d:
        t += [(50937, 4, [int(v) for v in d['HueSatMapDims']]), (50938, 11, [float(v) for v in d['HueSatMap1']]),
              (50939, 11, [float(v) for v in d.get('HueSatMap2', d['HueSatMap1'])])]
    if 'LookTable' in d:
        t += [(50981, 4, [int(v) for v in d['LookTableDims']]), (50982, 11, [float(v) for v in d['LookTable']])]
        if 'LookTableEncoding' in d: t += [(51108, 4, [int(d['LookTableEncoding'][0])])]
    if 'ToneCurve' in d: t += [(50940, 11, [float(v) for v in d['ToneCurve']])]
    if 'BaselineExposureOffset' in d: t += [(51109, 10, srat(d['BaselineExposureOffset'], 1000))]
    return t


def convert(src, dst, mode='bayer', wb='daylight', dcp=None, half=False, model='DSC-F828 3ch', proj='adobe', ev=0.0, meta=None,
            lens=True, denoise=0.0, progress=None, rotate=0):
    import wbcal
    img, clip = load4(src, half)
    if isinstance(wb, str) and wb == 'asshot': wb = wbcal.exif_wb(src) or 'daylight'   # camera setting (Auto -> Daylight)
    n = wbcal.neutral(img, wb)                         # scene neutral -> AsShotNeutral only (WB is not baked in)
    lin = dcp == 'linear'; dcp = None if lin else dcp   # 'linear': Calibrated with a straight tone curve
    cal = wbcal.calibration(proj, look=bool(dcp))       # a look's tables expect Adobe's colour: matrices fitted to it
    P = cal['P']; model = model + cal['suffix']; n_ref = cal['n_ref']
    M, T = wbcal.scene_fm(cal, n)
    wbi = img / n
    if (proj or '').startswith('edn-'):
        import emerald_dn
        wbi = emerald_dn.denoise(wbi, n, emerald_dn.fm_full(proj[4:]), emerald_dn.RADIUS / (2 if half else 1))
    asn = wbcal.as_shot(cal, n)
    out = np.einsum('ij,hwj->hwi', P, wbi * (n / n_ref))   # stored 3ch: P (raw / n_ref)
    if denoise > 0:                                     # neural denoise (RawNIND), on the white-balanced 3ch image
        import neural_dn
        out = neural_dn.denoise(out / asn, M, denoise, progress) * asn
    lost = dropped_variance(wbi, P)
    peak = 1.0                                          # P is scaled so raw clip = white level in all 3 channels
    be = NATIVE_EV - np.log2((P @ (n / n_ref)).max())  # same brightness as Camera Raw on the native SRF
    neg = (out < 0).mean()
    q = np.clip(out / peak, 0, 1) * 65535
    if mode == 'bayer':
        h, w = (s // 2 * 2 for s in q.shape[:2]); cfa = np.empty((h, w), np.float32)
        cfa[0::2, 0::2] = q[0:h:2, 0:w:2, 0]; cfa[0::2, 1::2] = q[0:h:2, 1:w:2, 1]
        cfa[1::2, 0::2] = q[1:h:2, 0:w:2, 1]; cfa[1::2, 1::2] = q[1:h:2, 1:w:2, 2]
        q = cfa
    tags = wbcal.tags(cal) + [(50728, 5, srat(asn)),
            (50730, 10, srat([be + ev], 1000)), (50827, 2, (os.path.basename(src) + "\0").encode())]
    import json
    info = {'f828_rgbe': 2, 'mode': mode, 'proj': proj or 'adobe', 'wb': wb if isinstance(wb, str) else 'grey', 'wb_K': T,
            'neutral_RGBE': [round(float(v), 5) for v in n], 'dcp': os.path.basename(dcp) if dcp else None,
            'half': bool(half), 'ev': ev, 'denoise': round(float(denoise), 2), 'rotate': int(rotate) % 360, 'source': os.path.basename(src), **(meta or {})}
    tags.append((270, 2, ('F828 RGBE ' + json.dumps(info, ensure_ascii=True) + '\0').encode()))
    if not dcp: tags += [(50936, 2, b'F828 Calibrated linear\0' if lin else b'F828 Calibrated\0'), (50941, 4, [0])]  # own matrices, named
    if lin: tags += [(50940, 11, [0.0, 0.0, 1.0, 1.0])]                                # ProfileToneCurve: identity (scene-linear)
    if dcp: tags += profile_tags(dcp, os.path.splitext(os.path.basename(dcp))[0] + " (3ch)")
    if lens:                                            # distortion + lateral CA, applied by the raw converter
        import lens as L
        f_mm = L.focal(src)[0]; tags.append((51022, 7, L.opcode_list3(f_mm)))
        info['lens'] = {'focal_mm': f_mm, 'zoom': round(float(1 / L.warp_coeffs(f_mm)[1]), 4)}
        tags = [t for t in tags if t[0] != 270] + [(270, 2, ('F828 RGBE ' + json.dumps(info, ensure_ascii=True) + '\0').encode())]
    thumb = thumbnail(np.clip(out / asn, 0, None), M, ev=ev)     # as Camera Raw renders it at As Shot
    write_dng(dst, np.round(q), mode == 'bayer', tags, model, thumb=thumb, orientation=ORIENT[int(rotate) % 360])
    return dict(neutral=n, P=P, M=M, wb_K=T, as_shot=asn, peak=peak, neg_frac=neg, clip_frac=clip.mean(), shape=q.shape, lost_frac=lost,
                model='Sony ' + model)


if __name__ == '__main__':
    a = argparse.ArgumentParser(); a.add_argument('src'); a.add_argument('dst')
    a.add_argument('--mode', default='bayer', choices=['linear', 'bayer']); a.add_argument('--wb', default='asshot', help='asshot | daylight | cloudy | shade | tungsten | fluorescent | flash | k5200 | x,y,w,h')
    a.add_argument('--dcp'); a.add_argument('--half', action='store_true')
    a.add_argument('--no-lens', action='store_true', help='no distortion / CA correction opcode')
    a.add_argument('--rotate', type=int, default=0, choices=[0, 90, 180, 270], help='clockwise; written as the DNG Orientation tag')
    a.add_argument('--denoise', type=float, default=0.0, help='neural denoise amount 0..1 (RawNIND model; 0 = off)')
    a.add_argument('--proj', default='adobe', help='adobe | <light> | rgb-<light> | edn-<light>; light = ' + ' | '.join(OPT_LIGHTS)); a.add_argument('--ev', type=float, default=0.0)
    o = a.parse_args()
    np.set_printoptions(precision=4, suppress=True)
    r = convert(o.src, o.dst, o.mode, o.wb, o.dcp, o.half, proj=o.proj, ev=o.ev, lens=not o.no_lens, denoise=o.denoise, rotate=o.rotate)
    for k, v in r.items(): print(k, v)
