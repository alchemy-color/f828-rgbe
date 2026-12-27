"""Full-size demosaic of the F828's four colours (web/convert.js has the same).

Emerald and green sit on a checkerboard and see almost the same light, so together they carry the detail: the emerald's
slowly varying offset to green is taken off, the holes are filled along the direction with the least change, and the
other colours follow as differences to that full-resolution green. Reading each colour's quarter of the pixels on its
own (bilinear, before version 6) kept only about half of the finest detail."""
import numpy as np
import par

M = 8                                                   # rows of margin a strip needs, even


def _green(m, gy, gx, out):
    """m: balanced mosaic (H, W); green at (gy, gx) of each 2x2 cell, emerald at the opposite corner."""
    H, W = m.shape; w7 = np.array([1, 3, 4, 4, 4, 3, 1], np.float32) / 10
    def strip(a, b):
        ya, yb = max(0, a - M), min(H, b + M); v = np.pad(m[ya:yb], ((M if ya == 0 else 0, M if yb == H else 0), (M, M)), 'reflect')
        top = a - ya + (M if ya == 0 else 0); y0 = (a - top) % 2      # row 0 of v is image row a - top
        h, w = v.shape; ey, ex = (1 - gy + y0) % 2, 1 - gx; q = v.copy()
        cy, cx = np.arange(ey, h, 2), np.arange(ex, w, 2); cy, cx = cy[(cy >= 3) & (cy < h - 3)], cx[(cx >= 3) & (cx < w - 3)]
        r, c = slice(cy[0], cy[-1] + 1, 2), slice(cx[0], cx[-1] + 1, 2); d = np.zeros((len(cy), len(cx)), np.float32)    # emerald minus green, over 7x7 pixels
        for steps, sign in (((-2, 0, 2), 1), ((-3, -1, 1, 3), -1)):    # emerald's sites, then green's
            for j in steps: d += sign * w7[j + 3] * sum(w7[i + 3] * v[r.start + i:r.stop + i:2, c.start + j:c.stop + j:2] for i in steps)
        q[r, c] -= d
        def way(ax):                                    # along one axis: how much changes, and green's estimate from it
            s = lambda k: np.roll(v, k, ax); lap = 2 * v - s(2) - s(-2); p, n = np.roll(q, 1, ax), np.roll(q, -1, ax)
            g = np.abs(n - p) + np.abs(lap); g = np.roll(g, 1, 0) + g + np.roll(g, -1, 0); g = np.roll(g, 1, 1) + g + np.roll(g, -1, 1)
            return 1 / (g / 9 + 1e-3) ** 2, 0.5 * (p + n) + 0.25 * lap, np.minimum(p, n), np.maximum(p, n)
        (wv, ev, l0, h0), (wh, eh, l1, h1) = way(0), way(1); g = (wv * ev + wh * eh) / (wv + wh)
        lo, hi = np.minimum(l0, l1), np.maximum(h0, h1); s = 0.5 * (hi - lo); g = np.clip(g, lo - s, hi + s)
        for y, x in ((ey, 1 - ex), (1 - ey, ex)): q[y::2, x::2] = g[y::2, x::2]
        out[a:b] = q[top:top + b - a, M:M + W]
    par.rows(strip, H)


def _cubic(g, y, x):
    """Catmull-Rom sample of g."""
    H, W = g.shape; iy, ix = np.floor(y).astype(np.int32), np.floor(x).astype(np.int32); fy, fx = y - iy, x - ix
    k = lambda t: (((-0.5 * t + 1) * t - 0.5) * t, (1.5 * t - 2.5) * t * t + 1, ((-1.5 * t + 2) * t + 0.5) * t, (0.5 * t - 0.5) * t * t)
    ky, kx = k(fy), k(fx); flat = g.ravel(); xs = [np.clip(ix + j, 0, W - 1) for j in (-1, 0, 1, 2)]; out = 0
    for i in range(4):
        o = np.clip(iy + i - 1, 0, H - 1) * W; out = out + ky[i] * sum(kx[j] * flat[o + xs[j]] for j in range(4))
    return out


def full(norm, col, coef=None):
    """norm: (H, W), black 0, clip 1; col: colour index of each pixel of the first 2x2 cell; coef: lateral CA (lens.ca_coef).
    -> (H, W, 4) float32. The colours are balanced by the photo's own means, so the result does not depend on the white balance."""
    from scipy.ndimage import map_coordinates
    H, W = norm.shape; h, w = H // 2 * 2, W // 2 * 2; at = {int(col[y, x]): (y, x) for y in (0, 1) for x in (0, 1)}
    mean = [float(np.mean(norm[at[c][0]:h:2, at[c][1]:w:2], dtype=np.float64)) for c in range(4)]
    gain = [min(8.0, max(0.125, mean[1] / max(mean[c], 1e-6))) for c in range(4)]
    tile = np.empty((2, W), np.float32)
    for c, (y, x) in at.items(): tile[y, x::2] = gain[c]
    m = np.empty((H, W), np.float32)
    def bal(a, b): m[a:b:2] = norm[a:b:2] * tile[0]; m[a + 1:b:2] = norm[a + 1:b:2] * tile[1]
    par.rows(bal, H)
    G = np.empty((H, W), np.float32); _green(m, *at[1], G)
    cy, cx = (h - 1) / 2, (w - 1) / 2; Y, X = np.arange(H, dtype=np.float32)[:, None] - cy, np.arange(W, dtype=np.float32)[None] - cx
    Y, X = Y.astype(np.float32), X.astype(np.float32); r0 = np.float32(1 / (cy * cy + cx * cx)); diff = {}
    for c in (0, 2, 3):
        dy, dx = at[c]; k = coef[c] if coef is not None else (0, 0, 0); D = diff[c] = np.empty((h // 2, w // 2), np.float32)
        def sub(a, b):                                  # this colour minus green, where the lens put green's image of the same spot
            s = np.s_[2 * a + dy:2 * b:2, dx:w:2]; y, x = Y[2 * a + dy:2 * b:2], X[:, dx:w:2]
            if not any(k): D[a:b] = m[s] - G[s]; return
            r2 = (y * y + x * x) * r0; i = 1 / (1 + k[0] + r2 * (k[1] + r2 * k[2])); D[a:b] = m[s] - _cubic(G, (cy + y * i).astype(np.float32), (cx + x * i).astype(np.float32))
        par.rows(sub, h // 2, 1)
    out = np.empty((H, W, 4), np.float32)
    def put(a, b):
        y = Y[a:b]; r2 = (y * y + X * X) * r0; out[a:b, :, 1] = np.minimum(G[a:b], gain[1])
        for c in (0, 2, 3):
            dy, dx = at[c]; k = coef[c] if coef is not None else (0, 0, 0); i = 1 + k[0] + r2 * (k[1] + r2 * k[2])
            d = map_coordinates(diff[c], [(cy + y * i - dy) / 2, (cx + X * i - dx) / 2], order=1, mode='nearest', prefilter=False)
            out[a:b, :, c] = np.minimum((G[a:b] + d) / gain[c], 1)
    par.rows(put, H); return out
