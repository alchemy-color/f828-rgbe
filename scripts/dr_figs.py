"""Dynamic-range figure from the D50 Passport bracket (results/dr_bracket.json, written by the bracket analysis):
left, luminance SNR against brightness relative to raw clip, with the SRF and DNG clip points; right, the resulting
DR at SNR 1 / 4 / 10 for both. -> <out>/dr.png"""
import json, os, sys
import numpy as np
import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRF, DNG, INK, INK2, GRID, PT = '#f47230', '#257de0', '#191919', '#666666', '#e6e6e6', '#9c9c9c'
DNG_GAIN = 0.6                                   # EV more highlight before the DNG clips (bracket)


def main(out):
    d = json.load(open(os.path.join(ROOT, 'results', 'dr_bracket.json')))
    Y, sd, a, b, Yc = np.array(d['Y']), np.array(d['sd']), d['a'], d['b'], d['Yclip']
    snr_at = lambda y: y / np.sqrt(a * y + b)
    y_of = lambda s: (s * s * a + np.sqrt(s ** 4 * a * a + 4 * s * s * b)) / 2
    plt.rcParams.update({'font.family': 'Helvetica', 'font.size': 11, 'axes.edgecolor': PT, 'axes.labelcolor': INK2,
                         'xtick.color': INK2, 'ytick.color': INK2})
    fig, (L, R) = plt.subplots(1, 2, figsize=(11, 4.4), gridspec_kw={'width_ratios': [1.55, 1]})
    # left: SNR curve
    ev = np.linspace(-10.5, 0, 300)
    L.scatter(np.log2(Y / Yc), Y / sd, s=14, color=PT, alpha=.55, lw=0, label='Chart patches (10 exposures)', zorder=2)
    L.plot(ev, snr_at(Yc * 2 ** ev), color=INK, lw=2, label='Noise model (shot + read noise)', zorder=3)
    L.plot([0, DNG_GAIN], [snr_at(Yc)] * 2, color=DNG, lw=2, zorder=3)
    L.set_yscale('log'); L.set_xlim(-10.5, 1.3); L.set_ylim(0.6, 200)
    L.set_yticks([1, 4, 10, 20, 50, 100]); L.set_yticklabels(['1', '4', '10', '20', '50', '100'])
    for s in (1, 4, 10):
        L.axhline(s, color=GRID, lw=1, zorder=1)
        L.plot([np.log2(y_of(s) / Yc)], [s], 'o', ms=7, color=INK, mec='white', mew=2, zorder=4)
    L.axvline(0, color=SRF, lw=2, zorder=1); L.axvline(DNG_GAIN, color=DNG, lw=2, zorder=1)
    L.text(-0.12, 140, 'SRF clips\n(green)', color=INK, ha='right', va='center', fontsize=10)
    L.text(DNG_GAIN + 0.1, 140, 'DNG\nclips', color=INK, ha='left', va='center', fontsize=10)
    L.set_xlabel('Brightness, EV relative to raw green clip'); L.set_ylabel('Luminance signal-to-noise ratio')
    L.set_title('Noise against brightness, ISO 64', color=INK, loc='left', fontsize=12)
    L.legend(loc='upper left', frameon=False, fontsize=9, labelcolor=INK2)
    L.grid(axis='x', color=GRID, lw=1); L.set_axisbelow(True)
    for sp in ('top', 'right'): L.spines[sp].set_visible(False)
    # right: DR bars
    th = [1, 4, 10]; dr = [np.log2(Yc / y_of(s)) for s in th]; yy = np.arange(len(th))[::-1] * 1.0; h = 0.34
    R.barh(yy + h / 2 + 0.02, [v + DNG_GAIN for v in dr], h, color=DNG, label='DNG')
    R.barh(yy - h / 2 - 0.02, dr, h, color=SRF, label='SRF')
    for y0, v in zip(yy, dr):
        R.text(v + DNG_GAIN + 0.12, y0 + h / 2 + 0.02, f'{v + DNG_GAIN:.1f} EV', va='center', color=INK, fontsize=10)
        R.text(v + 0.12, y0 - h / 2 - 0.02, f'{v:.1f} EV', va='center', color=INK, fontsize=10)
    R.set_yticks(yy); R.set_yticklabels(['SNR 1\n(noise floor)', 'SNR 4\n(usable shadows)', 'SNR 10\n(clean)'], color=INK2)
    R.set_xlim(0, 11.5); R.set_xlabel('Dynamic range, EV'); R.tick_params(axis='y', length=0)
    R.set_title('Dynamic range by shadow cleanliness', color=INK, loc='left', fontsize=12)
    R.legend(loc='lower right', frameon=False, fontsize=10, labelcolor=INK2)
    R.grid(axis='x', color=GRID, lw=1); R.set_axisbelow(True)
    for sp in ('top', 'right', 'left'): R.spines[sp].set_visible(False)
    fig.text(0.01, 0.01, 'Sony DSC-F828, D50 Passport bracket 1/13–0.6 s. SNR per value of the half-size image (one per 2×2 colour block). '
             'Raw engineering DR (clip ÷ read noise): 10.2 EV.', fontsize=8.5, color=INK2)
    fig.tight_layout(rect=(0, 0.04, 1, 1)); fig.savefig(os.path.join(out, 'dr.png'), dpi=150, facecolor='white')


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'public', 'docs', 'img'))
