"""Convert every .SRF in a folder (recursively) to DNG.

    python examples/batch_convert.py /path/to/raws out/ [--linear] [--denoise 0.5]
"""
import argparse, glob, os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import f828_to_3ch as F

a = argparse.ArgumentParser(); a.add_argument('src'); a.add_argument('dst')
a.add_argument('--linear', action='store_true'); a.add_argument('--denoise', type=float, default=0.0)
o = a.parse_args(); os.makedirs(o.dst, exist_ok=True)
for p in sorted(glob.glob(os.path.join(glob.escape(o.src), '**', '*.[sS][rR][fF]'), recursive=True)):
    out = os.path.join(o.dst, os.path.splitext(os.path.basename(p))[0] + '.dng'); t = time.time()
    try:
        r = F.convert(p, out, 'linear' if o.linear else 'bayer', 'asshot', denoise=o.denoise)
        print(f"{os.path.basename(p)} -> {out}  {r['wb_K']} K  {time.time() - t:.1f}s")
    except Exception as e:
        print(f'{os.path.basename(p)}: skipped ({e})')
