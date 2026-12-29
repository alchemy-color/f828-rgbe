"""Do the packaged apps make the same pictures? python packaging/compare.py <reference folder> <folder> ...: the self-tests' DNGs, 16-bit."""
import json, os, sys
import numpy as np, tifffile

LIMIT = {'plain': 1, 'denoise': 60, '2x': 60, 'bw': 60}      # largest allowed typical (99.9 %) difference of 65535; the networks round differently on each chip


def pixels(p):
    with tifffile.TiffFile(p) as t: return max((x for q in t.pages for x in [q, *(q.pages or [])]), key=lambda x: x.imagewidth * x.imagelength).asarray().astype(np.int32)


bad = False
for d in sys.argv[2:]:
    r = json.load(open(os.path.join(d, 'report.json'), encoding='utf-8')); print(f"\n{d}: ran on {r['ran on']}, {r['total']} s")
    for k, lim in LIMIT.items():
        a, b = (pixels(os.path.join(x, k + '.dng')) for x in (sys.argv[1], d))
        if a.shape != b.shape: print(f'  {k}: size {b.shape}, not {a.shape}'); bad = True; continue
        e = np.abs(a - b); v = float(np.percentile(e[::3, ::3], 99.9)); bad |= v > lim
        print(f"  {k:8s} {r[k]['sec']:6.1f} s   difference: 99.9 % within {v:.0f}, mean {e.mean():.3f}, largest {e.max()}{'   TOO FAR' if v > lim else ''}")
sys.exit(bad)
