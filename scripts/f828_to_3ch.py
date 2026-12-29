"""Sony DSC-F828 (RGBE 4-colour CFA) .SRF -> standard 3-channel DNG that Resolve & co. can read.

Pipeline (same maths as Camera Raw's 4-colour path, so colour is preserved exactly for matrix profiles):
  raw 4ch (R,G,B,E) -> black/white -> demosaic (demosaic.py, or exact half-size)
  -> white balance in native 4ch space (diag 1/n)
  -> P (3x4): a "virtual 3-channel F828" = Adobe ForwardMatrix row space, rotated to be as close as possible to
     the camera's own R,G,B channels and normalised so white = (1,1,1)
  -> write DNG: 3 samples, ForwardMatrix1 = M (3x3) with M.P == FM exactly, ColorMatrix1 = inv(M), D50.
Camera Raw itself reduces 4->3 with the 3x4 ForwardMatrix, so nothing Camera Raw uses is lost.
Modes: linear (LinearRaw, 3 samples/pixel) or bayer (re-mosaicked CFA DNG, green where the sensor has green and emerald: the most compatible).
Optional --dcp copies a DCP's HueSatMap/LookTable/tone curve (e.g. the user's calibrated F828 DCP) into the DNG:
those tables act after the FM in ProPhoto-linear, so they mean the same thing here.

usage: python f828_to_3ch.py in.SRF out.dng [--mode bayer|linear|bw] [--wb asshot|daylight|cloudy|shade|tungsten|x,y,w,h]
       [--proj adobe|rgb-daylight|<light>|edn-<light>] [--dcp prof.dcp] [--half] [--rotate 0|90|180|270]
       [--denoise 0..1] [--no-distortion] [--no-ca] [--no-lens] [--defringe]
       [--chroma 0..1] [--blotch 0..1] [--sharpen 0..1] [--decoder | --upscale] [--filter yellow|orange|red|green|R,G]
"""
import argparse, struct, sys, os
import numpy as np, rawpy
sys.path.insert(0, os.path.dirname(__file__))
import dcp_read, par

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


def mosaic(path):
    """-> (H,W) float32 raw values, black 0, clip 1; clip mask; colour index of each pixel."""
    r = open_raw(path)
    vis = r.raw_image_visible; col = r.raw_colors_visible
    black = black_of(r); white = float(r.white_level)
    assert r.num_colors == 4 and r.color_desc == b'RGBE', r.color_desc
    norm = np.empty(vis.shape, np.float32); clip = np.empty(vis.shape, bool); bk = np.tile(black[col[:2, :2]], (1, vis.shape[1] // 2 + 1))[:, :vis.shape[1]]
    def level(a, b):                                   # strips start on even rows, so the 2x2 pattern stays in step
        for k in (0, 1): v = vis[a + k:b:2].astype(np.float32); norm[a + k:b:2] = (v - bk[k]) / (white - bk[k]); clip[a + k:b:2] = v >= white - 64
    par.rows(level, vis.shape[0]); return norm, clip, col.copy()


def load4(path, half=False, ca_focal=None, raw=None):
    """-> (H,W,4) float, 1.0 = clip, planes R,G,B,E; plus clip mask.
    ca_focal: focal length (mm) -> R, B and E are read at their laterally shifted positions (scripts/lens.py), in the
    demosaic (scripts/demosaic.py); the half size is then registered on G's sites instead of taking each site as it is.
    raw: mosaic(path), when it is there already."""
    norm, clip, col = raw or mosaic(path); raw = norm
    if not half:
        import demosaic
        from scipy.ndimage import maximum_filter
        coef = None
        if ca_focal: import lens as L; coef = L.ca_coef(ca_focal)
        return demosaic.full(norm, col[:2, :2], coef), maximum_filter(clip, 3, mode='mirror')
    if ca_focal:
        import lens as L
        from scipy.ndimage import map_coordinates
        coef = L.ca_coef(ca_focal); h, w = (s // 2 * 2 for s in raw.shape); cy, cx = (h - 1) / 2, (w - 1) / 2
        gy, gx = (int(v[0]) for v in np.where(col[:2, :2] == 1))
        Y, X = np.arange(gy, h, 2, np.float32), np.arange(gx, w, 2, np.float32)
        Y, X = Y[:, None] - cy, X[None] - cx; out = np.empty((len(Y), X.shape[1], 4), np.float32)
        def shift(a, b):
            y = Y[a:b]; r2 = (y * y + X * X) / (cy * cy + cx * cx)
            for dy in (0, 1):
                for dx in (0, 1):
                    c = int(col[dy, dx]); k = coef[c]; m = 1 + k[0] + r2 * (k[1] + r2 * k[2])
                    out[a:b, :, c] = map_coordinates(norm[dy:h:2, dx:w:2], [(cy + y * m - dy) / 2, (cx + X * m - dx) / 2], order=1, mode='nearest', prefilter=False)
        par.rows(shift, len(Y))
        return out, np.maximum.reduce([clip[dy:h:2, dx:w:2] for dy in (0, 1) for dx in (0, 1)])
    h, w = (s // 2 * 2 for s in raw.shape)             # exact: one R,G,B,E per 2x2 cell, no interpolation
    out = np.zeros((h // 2, w // 2, 4), np.float32); cm = np.zeros((h // 2, w // 2), bool)
    for dy in (0, 1):
        for dx in (0, 1):
            c = col[dy, dx]; out[..., c] = norm[dy:h:2, dx:w:2]; cm |= clip[dy:h:2, dx:w:2]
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


def _ifd(T, start, img, next_ifd=0, sub=None, ptrs=None):
    """One IFD at file offset `start`, followed by its out-of-line values and the image strip. Returns bytes.
    `ptrs` fills in child-IFD offsets (34665 = EXIF) that are not known until earlier IFDs are laid out."""
    ptrs = ptrs or {}
    T = sorted(T, key=lambda t: t[0]); n = len(T)
    data_off = start + 2 + 12 * n + 4; blob = b""; offs = {}
    for tag, typ, val in T:
        rb, _ = _enc(typ, val)
        if len(rb) > 4: blob += b"\0" * (len(blob) % 2); offs[tag] = data_off + len(blob); blob += rb
    blob += b"\0" * (len(blob) % 2); img_off = data_off + len(blob); ent = b""
    for tag, typ, val in T:
        if tag == 273: val = [img_off]
        if tag == 330: val = [sub]
        if tag in ptrs: val = [ptrs[tag]]
        rb, cnt = _enc(typ, val)
        ent += struct.pack("<HHI", tag, typ, cnt) + (rb.ljust(4, b"\0") if len(rb) <= 4 else struct.pack("<I", offs[tag]))
    out = struct.pack("<H", n) + ent + struct.pack("<I", next_ifd) + blob + img
    return out + b"\0" * (len(out) % 2)


_exif = {}
def exif(path):
    """What the converter needs from the EXIF (srf_exif.py), read once per file."""
    import srf_exif
    try: key = (path, os.stat(path).st_mtime_ns)
    except OSError: return {}
    if key not in _exif:
        try: _exif[key] = srf_exif.read(path)
        except Exception: return {}
    return _exif[key]


def open_raw(path):
    """LibRaw takes a Windows path in the system's old code page only, so there the raw is handed over as an open file."""
    return rawpy.imread(open(path, 'rb') if os.name == 'nt' else path)


def iso_of(path):
    e = exif(path)
    for k in ('ISO', 'ISOSpeedRatings', 'PhotographicSensitivity'):
        try: return float(str(e[k]).split()[0].strip('[](),'))
        except (KeyError, ValueError, IndexError): pass
    return 64.0


def slow_of(path):
    """1/25 s or longer: the camera takes a dark frame off, which adds shadow noise."""
    try: return float(exif(path)['ExposureTime']) >= .039
    except (KeyError, ValueError, TypeError): return False


def exif_date(path):
    """Source shoot date (EXIF DateTimeOriginal, else CreateDate / ModifyDate) as Sony writes it."""
    e = exif(path); return next((str(e[k]).strip() for k in ('DateTimeOriginal', 'CreateDate', 'ModifyDate') if str(e.get(k) or '').strip()), None)


# Camera Raw renders the native SRF 1.28 EV below 'raw G = k -> Y = k' (DSC00297.tif vs its raw, pixel-aligned,
# -1.25..-1.35 EV from midtones to highlights). The DNGs carry this in BaselineExposure so they open at the same exposure.
NATIVE_EV = -1.28
ORIENT = {0: 1, 90: 6, 180: 3, 270: 8}   # clockwise degrees -> TIFF/DNG Orientation


def write_dng(path, data, cfa, tags_extra, model, thumb=None, orientation=1, date=None):
    """IFD0 = 8-bit sRGB preview (what Finder / Resolve's browser show) + camera tags; SubIFD = the raw.
    `date` is copied into IFD0 DateTime and an EXIF IFD (DateTimeOriginal / DateTimeDigitized)."""
    h, w = data.shape[:2]; spp = 1 if data.ndim == 2 else 3      # one channel without a CFA = black and white
    img = np.ascontiguousarray(data.astype('<u2', copy=False)).tobytes()
    T = [(254, 4, [0]), (256, 4, [w]), (257, 4, [h]), (258, 3, [16] * spp), (259, 3, [1]), (262, 3, [32803 if cfa else 34892]),
         (271, 2, b"SONY\0"), (272, 2, (model + "\0").encode()), (273, 4, [0]), (274, 3, [orientation]), (277, 3, [spp]), (278, 4, [h]),
         (279, 4, [len(img)]), (284, 3, [1]), (305, 2, b"f828_to_3ch\0"),
         (50706, 1, [1, 4, 0, 0]), (50707, 1, [1, 3, 0, 0]), (50708, 2, ("Sony " + model + "\0").encode()),
         (50714, 4, [0] * spp), (50717, 4, [65535] * spp)]
    if cfa: T += [(33421, 3, [2, 2]), (33422, 1, [1, 0, 2, 1]), (50710, 1, [0, 1, 2]), (50711, 3, [1]), (50713, 3, [1, 1])]
    T += tags_extra
    exif_tags = []
    if date:
        s = (date + "\0").encode()
        T += [(306, 2, s), (34665, 4, [0])]
        exif_tags = [(36867, 2, s), (36868, 2, s)]
    if thumb is None:
        if exif_tags:
            exif_off = 8 + len(_ifd(T, 8, img, ptrs={34665: 0}))
            exif = _ifd(exif_tags, exif_off, b"")
            body = _ifd(T, 8, img, ptrs={34665: exif_off}) + exif
        else:
            body = _ifd(T, 8, img)
    else:
        th, tw = thumb.shape[:2]; timg = np.ascontiguousarray(thumb).tobytes()
        T0 = [t for t in T if t[0] not in RAW_ONLY] + [
            (254, 4, [1]), (256, 4, [tw]), (257, 4, [th]), (258, 3, [8, 8, 8]), (259, 3, [1]), (262, 3, [2]),
            (273, 4, [0]), (277, 3, [3]), (278, 4, [th]), (279, 4, [len(timg)]), (284, 3, [1]), (330, 4, [0])]
        T1 = [t for t in T if t[0] in RAW_ONLY]
        ifd0 = _ifd(T0, 8, timg, sub=0, ptrs={34665: 0})     # length does not depend on child offsets
        exif_off = 8 + len(ifd0); exif = _ifd(exif_tags, exif_off, b"") if exif_tags else b""
        sub = exif_off + len(exif)
        body = _ifd(T0, 8, timg, sub=sub, ptrs={34665: exif_off}) + exif + _ifd(T1, sub, img)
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


VERSION = 10        # written in the DNG's ImageDescription; raised when the same settings give different pixels (4-5: new defringe; 6: sharper demosaic; 7: Blotches uses the photo's ISO; 8: Sharpen at 1x goes through 2x; 9: BaselineSharpness almost 0 from Sharpen 50; 10: Blotches uses the measured noise of each ISO)


def adobe_tags(luma, chroma, sharpen):
    """BaselineNoise and BaselineSharpness: Camera Raw then does less of what was already done here. Its sliders stay as they are
    and still work, only more gently. (Embedded crs: settings would also fix the profile and the process version.)"""
    t = [(50731, 5, srat(1 - .4 * (luma + chroma), 1000))] if max(luma, chroma) > 0 else []
    return t + ([(50732, 5, srat(max(.01, 1 - 2 * sharpen), 1000))] if sharpen > 0 else [])


def dng_info(path):
    """The settings a DNG of this converter was made with (JSON in its ImageDescription), or None."""
    import json, struct
    try:
        with open(path, 'rb') as f:
            assert f.read(4) == b'II*\0'; f.seek(struct.unpack('<I', f.read(4))[0])
            for _ in range(struct.unpack('<H', f.read(2))[0]):
                tag, _, n, off = struct.unpack('<HHII', f.read(12))
                if tag == 270: f.seek(off); return json.loads(f.read(n).split(b'\0')[0].decode().removeprefix('F828 RGBE '))
    except Exception: pass
    return None


def same_settings(info, n, rotate, date=None):
    """The file name carries the options; what it cannot tell apart is the white balance's exact value, rotation and version,
    and another photo with the same number (its shoot date)."""
    if info and date and info.get('date') and info['date'] != date: return False
    if info and str(info.get('upscaler', '')).startswith('4-channel'):       # made with an earlier decoder model
        import decoder as D
        if info['upscaler'] != D.NAME: return False
    return bool(info) and info.get('f828_rgbe') == VERSION and (info.get('rotate') or 0) == rotate % 360 and \
        len(info.get('neutral_RGBE') or []) == 4 and np.allclose(info['neutral_RGBE'], n, atol=2e-4)


def defringe3(a, half=False, strength=1.0, step=lambda f: None):
    """Purple-fringe reduction on the white-balanced linear image (green clips at 1; red and blue go on above it).

    An edge pixel is a mix of its two sides, so it cannot be more blue-violet than both. On the dark side of sharp edges,
    B and R above G by more than the bright side's own colour, or than the dark object's further in, are taken down to that.
    Looked for on a copy whose blown green is rebuilt from R and B, as raw apps do when they recover highlights: thin wires
    against a white sky show their fringe only there. Slow gradients (clouds) and red or cyan edges are left alone. The
    mask is smooth, so noise cannot switch it on for single pixels; G is never touched. step(fraction): for a progress bar."""
    from scipy.ndimage import uniform_filter1d, maximum_filter1d
    a = np.asarray(a, np.float32); H, W = a.shape[:2]; edge, near, wide = (2, 6, 12) if half else (4, 12, 24)
    done = [0]
    def tell(x): done[0] += 1; step(done[0] / 19); return x    # after each of the 18 filters
    def two(f, x, r):                                   # a square filter: down the columns, then along the rows
        t = np.empty_like(x); out = np.empty_like(x)
        par.rows(lambda i, j: f(x[:, i:j], 2 * r + 1, axis=0, mode='nearest', output=t[:, i:j]), W)
        par.rows(lambda i, j: f(t[i:j], 2 * r + 1, axis=1, mode='nearest', output=out[i:j]), H); return out
    def px(f, *xs, n=1):                                # per-pixel arithmetic; n images out
        out = [np.empty((H, W), np.float32) for _ in range(n)]
        def go(i, j):
            v = f(*(x[i:j] for x in xs))
            for o, w in zip(out, v if n > 1 else (v,)): o[i:j] = w
        par.rows(go, H); return out if n > 1 else out[0]
    b1 = lambda x, r: two(uniform_filter1d, x, r)
    small = lambda x: tell(b1(x, 1)); box = lambda x: tell(b1(b1(x, wide), wide))
    top = lambda x, r: tell(two(maximum_filter1d, x, r))
    ss = lambda x, lo, hi: (lambda t: t * t * (3 - 2 * t))(np.clip((x - lo) / (hi - lo), 0, 1))
    R, G, B, near_clip = px(lambda a: (*(np.maximum(a[..., k], 0) for k in range(3)), ss(np.maximum(a[..., 1], 0), 0.8, 0.95)), a, n=4)
    known = px(lambda x: 1 - x, small(near_clip))       # near the clip the sky's colour means nothing
    blown, G = px(lambda R, G, B: (bl := ss(G, 0.93, 1.0), G + bl * np.maximum(0.5 * (R + B) - G, 0)), R, G, B, n=2)
    lines = lambda x: x if half else px(lambda x, s: 0.5 * (x + s), x, b1(x, 1))
    r, g, b = (tell(lines(x)) for x in (R, G, B))     # lightly: more would wash out lines 1-2 px wide
    y, yp = px(lambda r, g, b: (v := 0.2126 * r + 0.7152 * g + 0.0722 * b, v + 0.01), r, g, b, n=2); far = top(y, near)
    dark = px(lambda e, f, yp: np.maximum(ss(e / yp, 1.12, 1.4), ss(f / yp, 1.8, 2.8)), top(y, edge), far, yp)    # a sharp edge close by, or a much brighter area near
    eb, er = px(lambda r, g, b, yp: ((b - g) / yp, (r - g) / yp), r, g, b, yp, n=2)      # colour excess relative to the local brightness
    def sides(y, t, dark): q = ss(y / np.maximum(t, 1e-3), 0.5, 0.75); return q * (1 - dark), (1 - q) * (1 - dark)
    wb, wd = px(sides, y, top(y, wide), dark, n=2)      # the two sides, away from the edge
    nb, nd = box(wb), box(wd)
    def own(e):                                         # their colour excess: mean of the bright side, dominant one of the dark side
        def parts(known, e, wb, wd): e = known * np.maximum(e, 0); d = wd * e; return wb * e, d * e, d
        be, de, d = px(parts, known, e, wb, wd, n=3)
        return px(lambda be, nb, de, d, nd: np.maximum(be / (nb + 1e-3), de / (d + 0.04 * nd + 1e-3)), box(be), nb, box(de), box(d), nd)
    ob, om = own(eb), own(er)
    red = top(blown, near)                              # beside a blown area red clips last, so fringes there lean to pink
    at = small(top(px(lambda f, d: ss(f, 0.1, 0.25) * d, far, dark), 1)); out = np.empty_like(a)
    def take(i, j):
        s = np.s_[i:j]; m = strength * at[s] * ss(eb[s] - ob[s], 0.02, 0.09) * ss(er[s], -0.3, -0.08) * ss(eb[s] - er[s] + 0.35 * red[s], -0.15, -0.03)
        Y = 0.2126 * R[s] + 0.7152 * G[s] + 0.0722 * B[s]; out[s] = a[s]
        out[s][..., 0] -= m * np.maximum(R[s] - G[s] - om[s] * Y, 0); out[s][..., 2] -= m * np.maximum(B[s] - G[s] - ob[s] * Y, 0)
    par.rows(take, H); return out


FILTERS = {'yellow': (.2, 0), 'orange': (.5, 0), 'red': (.9, 0), 'green': (0, .4)}


def filter_mix(red=0.0, green=0.0):
    """The B&W lens filter: red -1..1 (blue filter .. red filter), green -1..1 (magenta .. green) -> the shares of the
    white-balanced R, G, B, which add up to 1, so greys keep their brightness (as bwMix in web/convert.js)."""
    from neural_dn import LUM
    e = np.array([2.3, -2.3, -6] if red > 0 else [4, 2, -4]); f = np.array([-2, 1, -2] if green > 0 else [-1, 2.5, -1.5])
    m = np.asarray(LUM, float) * 2 ** (e * red + f * green); return m / m.sum()


def convert(src, dst, mode='bayer', wb='daylight', dcp=None, half=False, model='DSC-F828 3ch', proj='adobe', meta=None,
            lens=None, denoise=0.0, progress=None, rotate=0, defringe=False, distortion=None, ca=None, stage=None, upscale=False, chroma=None, blotch=0.0, bwfilter=(0, 0), sharpen=0.0):
    # denoise: amount for the brightness noise; chroma: for the colour noise (None = the same); blotch: colour noise in large lumps (scripts/blotch.py)
    # upscale: True = 2x with LiteRAWFormer; '4ch' = the 4-channel decoder (scripts/decoder.py), which denoises by itself, by the same two amounts
    # bwfilter: (red, green), -1..1 each, only for mode 'bw' (filter_mix)
    # sharpen: 0..1, the last step on the picture (scripts/sharpen.py)
    # mode 'bw': one channel, the brightness (neural_dn.LUM) of the white-balanced picture, always from the 4-channel decoder (1x = its 2x, shrunk)
    # stage(fraction, what): called as the work moves on, for a progress bar
    stage = stage or (lambda f, what: None); stage(0.05, 'reading the raw')
    # lens is the legacy master switch; distortion and ca are independent. None means on.
    if lens is not None:
        distortion = lens if distortion is None else distortion
        ca = lens if ca is None else ca
    distortion, ca = (True if distortion is None else bool(distortion)), (True if ca is None else bool(ca))
    import wbcal
    date = exif_date(src)
    f_mm = None
    if distortion or ca:
        import lens as L
        try: f_mm = L.focal(src)[0]
        except Exception: distortion = ca = False      # no focal length in the EXIF
    bw = mode == 'bw'; dec = upscale == '4ch'; via = False
    if bw:
        import decoder; dcp = None
        if decoder.missing() or half or (proj or 'adobe') != 'adobe' or (upscale and not dec): raise ValueError('B&W needs the 4-channel decoder, the full size and the adobe projection')
    if (sharpen > 0 or bw) and not upscale and not half and (proj or 'adobe') == 'adobe':      # 1x: made at 2x, sharpened, shrunk (sharpen.shrink)
        import decoder; via = dec = not decoder.missing()
    if dec and (half or (proj or 'adobe') != 'adobe'): raise ValueError('the 4-channel decoder needs the full size and the adobe projection')
    chroma = denoise if chroma is None else chroma; dn = max(denoise, chroma) > 0 and not dec
    if dec: raw = mosaic(src)
    img, clip = load4(src, half, f_mm if ca else None, raw if dec else None)   # lateral CA: per sensor colour, before they are mixed
    if isinstance(wb, str) and wb == 'asshot': wb = wbcal.exif_wb(src) or 'daylight'   # camera setting (Auto -> Daylight)
    n = wbcal.neutral(img, wb)                         # scene neutral -> AsShotNeutral only (WB is not baked in)
    lin = dcp == 'linear'; dcp = None if lin else dcp   # 'linear': Calibrated with a straight tone curve
    cal = wbcal.calibration(proj, look=bool(dcp))       # a look's tables expect Adobe's colour: matrices fitted to it
    P = cal['P']; model = model + cal['suffix']; n_ref = cal['n_ref']
    M, T = wbcal.scene_fm(cal, n)
    wbi = None; H = img.shape[0]
    if (proj or '').startswith('edn-'):
        import emerald_dn
        wbi = img / n; wbi = emerald_dn.denoise(wbi, n, emerald_dn.fm_full(proj[4:]), emerald_dn.RADIUS / (2 if half else 1))
    asn = wbcal.as_shot(cal, n); stage(0.4, 'mixing the colours')
    out = np.empty(img.shape[:2] + (3,))                # stored 3ch: P (raw / n_ref)
    def mix_into(o):
        def mix(a, b): o[a:b] = np.einsum('ij,hwj->hwi', P, (img[a:b] / n if wbi is None else wbi[a:b]) * (n / n_ref))
        par.rows(mix, img.shape[0])
    mix_into(out)
    if dn:                                              # neural denoise (RawNIND), on the white-balanced 3ch image
        import neural_dn
        out = neural_dn.denoise(out / asn, M, denoise, progress or (lambda k, m: stage(0.4 + (0.2 if defringe else 0.4) * k / m, f'denoising {k} of {m}')), chroma) * asn
    if defringe:                                        # experimental: magenta edge fringes, on the white-balanced image
        at = 0.6 if dn else 0.4; tell = lambda f: stage(at + (0.8 - at) * f, 'removing purple fringing'); tell(0)
        out = asn * defringe3(out / asn, half, step=tell)
    if blotch > 0 and not dec:
        import blotch as B
        out = asn * B.reduce(out / asn, n, cal, blotch, iso_of(src), step=.5 if half else 1, white=float((P @ (n / n_ref)).max()), slow=slow_of(src))
    import sharpen as S
    def crisp(o, size):                                 # knows the ISO, the size and what Denoise left
        if sharpen <= 0: return o
        stage(0.92 if size == 2 else 0.78, 'sharpening'); return S.sharpen(o, sharpen / 2 if via else sharpen, iso_of(src), slow_of(src), denoise, size, P @ (n / n_ref))
    lost = dropped_variance(img[::4, ::4] / n if wbi is None else wbi[::4, ::4], P, 1)
    if dec:                                             # from the mosaic; what the fringing step changed is carried over
        import decoder as D
        was = np.empty_like(out) if defringe else None
        if defringe: mix_into(was)
        big = D.decode(raw[0], img, raw[2], n, cal, denoise, chroma, progress=lambda k, m: stage(0.45 + 0.45 * k / m, f'decoding {k} of {m}'), blotch=blotch, iso=iso_of(src), slow=slow_of(src))
        if defringe: big += D.double((out - was)[:big.shape[0] // 2, :big.shape[1] // 2].astype(np.float32))
        big = crisp(big, 2)
        if defringe: np.maximum(big, 0, out=big)
        if via: big = S.shrink(big)
        out = big; H = out.shape[0]
    elif upscale:                                       # 2x (LiteRAWFormer), last: on the clean picture
        import upscale as U
        at = 0.45 if dn or defringe else 0.4; out = U.upscale(out, lambda k, m: stage(at + (0.95 - at) * k / m, f'upscaling {k} of {m}')); out = crisp(out, 2); H = out.shape[0]
    else: out = crisp(out, 1)
    stage(0.95 if upscale or dec else 0.8, 'writing the file')
    peak = 1.0                                          # P is scaled so raw clip = white level in all 3 channels
    be = NATIVE_EV - np.log2((P @ (n / n_ref)).max())  # same brightness as Camera Raw on the native SRF
    neg = sum(par.rows(lambda a, b: np.count_nonzero(out[a:b] < 0), H)) / out.size
    h, w = (s // 2 * 2 for s in out.shape[:2]) if mode == 'bayer' else out.shape[:2]
    q = np.empty((h, w, 3) if mode == 'linear' else (h, w), '<u2')
    if bw: mix = filter_mix(*bwfilter); wh = P @ (n / n_ref); grey = mix / wh; top = float(grey @ (P @ (1 / n_ref)))      # top: every sensor colour clipped = white
    def code(a, b):
        if bw: q[a:b] = np.round(np.clip(out[a:b] @ grey / top, 0, 1) * 65535); return
        if mode != 'bayer': q[a:b] = np.round(np.clip(out[a:b] / peak, 0, 1) * 65535); return
        for dy, dx, c in ((0, 0, 1), (0, 1, 0), (1, 0, 2), (1, 1, 1)):    # as the sensor: G (E) R / B G
            q[a + dy:b:2, dx::2] = np.round((np.clip(out[a + dy:b:2, dx:w:2, c] / peak, 0, 1) * 65535).astype(np.float32))
    par.rows(code, h)
    tags = wbcal.tags(cal) + [(50728, 5, srat(asn)),
            (50730, 10, srat([be], 1000)), (50827, 2, (os.path.basename(src) + "\0").encode())] + adobe_tags(denoise, chroma, sharpen)
    if bw: tags = [(50730, 10, srat([NATIVE_EV + np.log2(top)], 1000)), (50827, 2, (os.path.basename(src) + "\0").encode())] + adobe_tags(denoise, denoise, sharpen)      # a monochrome camera: no colour tags
    lens_info = None
    if distortion:                                      # DNG opcode, applied by the raw converter
        tags.append((51022, 7, L.opcode_list3(f_mm, 1 if bw else 3)))
    if distortion or ca:
        lens_info = {'focal_mm': f_mm, 'zoom': round(float(1 / L.warp_coeffs(f_mm)[1]), 4) if distortion else 1, 'distortion': distortion, 'ca': ca}
    import json
    info = {'f828_rgbe': VERSION, 'mode': mode, 'proj': proj or 'adobe', 'wb': wb if isinstance(wb, str) else 'grey', 'wb_K': T,
            'neutral_RGBE': [round(float(v), 5) for v in n], 'dcp': os.path.basename(dcp) if dcp else None,
            'half': bool(half), 'denoise': round(float(denoise), 2), **({'chroma': round(float(chroma), 2)} if chroma != denoise else {}), **({'blotch': round(float(blotch), 2)} if blotch else {}), **({'sharpen': round(float(sharpen), 2)} if sharpen else {}), **({'filter': [round(float(v), 2) for v in bwfilter]} if bw and any(bwfilter) else {}), 'defringe': bool(defringe), 'rotate': int(rotate) % 360,
            'source': os.path.basename(src), 'date': date, **(meta or {})}
    if upscale: info['upscale'] = 2
    if dec: info.update(upscaler=D.NAME)
    if lens_info: info['lens'] = lens_info
    tags.append((270, 2, ('F828 RGBE ' + json.dumps(info, ensure_ascii=True) + '\0').encode()))
    if bw: model = 'DSC-F828 BW'
    elif not dcp: tags += [(50936, 2, b'F828 Calibrated linear\0' if lin else b'F828 Calibrated\0'), (50941, 4, [0])]  # own matrices, named
    if lin: tags += [(50940, 11, [0.0, 0.0, 1.0, 1.0])]                                # ProfileToneCurve: identity (scene-linear)
    if dcp: tags += profile_tags(dcp, os.path.splitext(os.path.basename(dcp))[0] + " (3ch)")
    st = max(1, out.shape[1] // 256); small = np.clip(out[::st, ::st] / asn, 0, None); thumb = thumbnail(np.repeat((small @ mix)[..., None], 3, 2) if bw else small, M)             # as Camera Raw renders it at As Shot
    write_dng(dst, q, mode == 'bayer', tags, model, thumb=thumb, orientation=ORIENT[int(rotate) % 360], date=date)
    return dict(neutral=n, P=P, M=M, wb_K=T, as_shot=asn, peak=peak, neg_frac=neg, clip_frac=clip.mean(), shape=q.shape, lost_frac=lost,
                model='Sony ' + model)


if __name__ == '__main__':
    a = argparse.ArgumentParser(); a.add_argument('src'); a.add_argument('dst')
    a.add_argument('--mode', default='bayer', choices=['linear', 'bayer', 'bw'], help='bw: one-channel black and white'); a.add_argument('--wb', default='asshot', help='asshot | daylight | cloudy | shade | tungsten | fluorescent | flash | k5200 | x,y,w,h')
    a.add_argument('--dcp'); a.add_argument('--half', action='store_true')
    a.add_argument('--no-distortion', action='store_true', help='skip the lens-distortion DNG opcode (lateral CA stays on)')
    a.add_argument('--no-ca', action='store_true', help='skip the lateral-CA correction of the pixels (distortion stays on)')
    a.add_argument('--no-lens', action='store_true', help=argparse.SUPPRESS)   # legacy: skip both parts
    a.add_argument('--defringe', action='store_true', help='purple-fringing reduction in the pixels (off by default)')
    a.add_argument('--lens', action='store_true', help=argparse.SUPPRESS)   # accepted for scripts; default is now on
    a.add_argument('--rotate', type=int, default=0, choices=[0, 90, 180, 270], help='clockwise; written as the DNG Orientation tag')
    a.add_argument('--denoise', type=float, help='neural denoise amount 0..1 (RawNIND model; default 0 = off, with --decoder 0.25)')
    a.add_argument('--chroma', type=float, help='its own amount for the colour noise (default: as --denoise, with --decoder 1)')
    a.add_argument('--blotch', type=float, default=0.0, help='colour blotches, strongest in the shadows, 0..1 (default 0)')
    a.add_argument('--sharpen', type=float, help='0..1, tuned to the size, the ISO and the denoise (default 0, with --decoder or bw 0.5)')
    a.add_argument('--filter', default='', help='lens filter for bw: yellow | orange | red | green, or red,green from -1 to 1 (blue and magenta below 0)')
    a.add_argument('--upscale', action='store_true', help='2x the size (LiteRAWFormer model), after denoise')
    a.add_argument('--decoder', action='store_true', help='2x with the 4-channel decoder (scripts/decoder.py) instead; it denoises too')
    a.add_argument('--proj', default='adobe', help='adobe | <light> | rgb-<light> | edn-<light>; light = ' + ' | '.join(OPT_LIGHTS))
    o = a.parse_args()
    if (o.upscale or o.decoder) and o.half: a.error('--upscale and --decoder work on the full size, not with --half')
    if o.denoise is None:
        import decoder
        o.denoise = float(decoder.luma_at(iso_of(o.src))) if o.decoder and o.mode != 'bw' else 0.0
    if o.chroma is None and (o.decoder or o.mode == 'bw'): o.chroma = 1.0
    if o.sharpen is None: o.sharpen = 0.5 if o.decoder or o.mode == 'bw' else 0.0
    np.set_printoptions(precision=4, suppress=True)
    both = not o.no_lens
    r = convert(o.src, o.dst, o.mode, o.wb, o.dcp, o.half, proj=o.proj,
                distortion=both and not o.no_distortion, ca=both and not o.no_ca,
                denoise=o.denoise, rotate=o.rotate, defringe=o.defringe, upscale='4ch' if o.decoder else o.upscale, chroma=o.chroma, blotch=o.blotch, bwfilter=FILTERS.get(o.filter) or ([float(v) for v in o.filter.split(',')] if o.filter else (0, 0)), sharpen=o.sharpen)
    for k, v in r.items(): print(k, v)
