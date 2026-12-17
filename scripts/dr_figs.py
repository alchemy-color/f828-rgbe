"""Dynamic-range figure from the two Passport brackets (results/dr_bracket.json: per light, the unclipped patch
luminances and their noise, the shot + read noise fit, the luminance at raw clip and how much later the DNG clips,
measured on the white patch). Left: SNR against brightness. Right: DR at SNR 1 / 4 / 10. -> <out>/dr.png"""
import json, os, sys
import numpy as np
import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRF, DNG_D, DNG_A, INK, INK2, GRID, PT = '#f47230', '#257de0', '#00b894', '#191919', '#666666', '#e6e6e6', '#9c9c9c'


def main(out):
    D = json.load(open(os.path.join(ROOT, 'results', 'dr_bracket.json')))
    plt.rcParams.update({'font.family': 'Helvetica', 'font.size': 11, 'axes.edgecolor': PT, 'axes.labelcolor': INK2,
                         'xtick.color': INK2, 'ytick.color': INK2})
    fig, (L, R) = plt.subplots(1, 2, figsize=(11.5, 4.6), gridspec_kw={'width_ratios': [1.5, 1]})
    # left: SNR curve, both brackets (points), the daylight fit (the tungsten one is within 0.1 EV)
    for k, mk in (('D50', 'o'), ('StdA', '^')):
        d = D[k]; Y, sd = np.array(d['Y']), np.array(d['sd'])
        L.scatter(np.log2(Y / d['Yclip']), Y / sd, s=16, marker=mk, color=PT, alpha=.5, lw=0, zorder=2, label='Chart patches, ' + d['label'].split(' (')[0].lower())
    d = D['D50']; a, b, Yc = d['a'], d['b'], d['Yclip']
    snr = lambda y: y / np.sqrt(a * y + b); y_of = lambda s: (s * s * a + np.sqrt(s ** 4 * a * a + 4 * s * s * b)) / 2
    ev = np.linspace(-10.5, 0, 300); L.plot(ev, snr(Yc * 2 ** ev), color=INK, lw=2, label='Noise model (shot + read noise)', zorder=3)
    for s in (1, 4, 10):
        L.axhline(s, color=GRID, lw=1, zorder=1); L.plot([np.log2(y_of(s) / Yc)], [s], 'o', ms=7, color=INK, mec='white', mew=2, zorder=4)
    L.axvline(0, color=SRF, lw=2, zorder=1); L.axvline(D['D50']['dng_gain'], color=DNG_D, lw=2, zorder=1); L.axvline(D['StdA']['dng_gain'], color=DNG_A, lw=2, zorder=1)
    L.text(-0.12, 150, 'SRF clips\n(green)', color=INK, ha='right', va='center', fontsize=10)
    L.text(D['D50']['dng_gain'] + 0.08, 150, 'DNG clips:\ndaylight', color=INK, ha='left', va='center', fontsize=10)
    L.text(D['StdA']['dng_gain'] + 0.08, 0.85, 'tungsten', color=INK, ha='left', va='center', fontsize=10, rotation=90)
    L.set_yscale('log'); L.set_xlim(-10.5, 2.3); L.set_ylim(0.6, 220)
    L.set_yticks([1, 4, 10, 20, 50, 100]); L.set_yticklabels(['1', '4', '10', '20', '50', '100'])
    L.set_xlabel('Brightness, EV relative to raw green clip'); L.set_ylabel('Luminance signal-to-noise ratio')
    L.set_title('Noise against brightness, ISO 64', color=INK, loc='left', fontsize=12)
    L.legend(loc='upper left', frameon=False, fontsize=9, labelcolor=INK2)
    L.grid(axis='x', color=GRID, lw=1); L.set_axisbelow(True)
    for sp in ('top', 'right'): L.spines[sp].set_visible(False)
    # right: DR bars, SRF / DNG daylight / DNG tungsten
    th = [1, 4, 10]; h = 0.26; yy = np.arange(len(th))[::-1] * 1.0
    series = [('DNG, daylight', DNG_D, D['D50']['dng_gain'], h), ('DNG, tungsten', DNG_A, D['StdA']['dng_gain'], 0), ('SRF', SRF, 0, -h)]
    for lab, col, g, off in series:
        v = [np.log2(Yc / y_of(s)) + g for s in th]
        R.barh(yy + off, v, h - 0.03, color=col, label=lab)
        for y0, x in zip(yy, v): R.text(x + 0.12, y0 + off, f'{x:.1f} EV', va='center', color=INK, fontsize=9.5)
    R.set_yticks(yy); R.set_yticklabels(['SNR 1\n(noise floor)', 'SNR 4\n(usable shadows)', 'SNR 10\n(clean)'], color=INK2)
    R.set_xlim(0, 14); R.set_xlabel('Dynamic range, EV'); R.tick_params(axis='y', length=0)
    R.set_title('Dynamic range by shadow cleanliness', color=INK, loc='left', fontsize=12)
    R.legend(loc='lower right', frameon=False, fontsize=9.5, labelcolor=INK2)
    R.grid(axis='x', color=GRID, lw=1); R.set_axisbelow(True)
    for sp in ('top', 'right', 'left'): R.spines[sp].set_visible(False)
    fig.text(0.01, 0.01, 'Sony DSC-F828, Passport brackets under a D50 LED and Std. A tungsten. SNR per value of the half-size image '
             '(one per 2×2 colour block). Raw engineering DR (clip ÷ read noise): 10.2 EV.', fontsize=8.5, color=INK2)
    fig.tight_layout(rect=(0, 0.04, 1, 1)); fig.savefig(os.path.join(out, 'dr.png'), dpi=150, facecolor='white')


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'public', 'docs', 'img'))
