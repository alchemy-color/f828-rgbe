"""Figures for "How the emerald channel is used" (docs/TECHNICAL.md, README):

  results/emerald_sensor.png    the four estimated sensitivities R, G, B, E
  results/emerald_mix.png       each DNG channel of the default (Adobe) mix, split into what R, G, B and E add
  results/emerald_share.png     how much of each DNG channel comes from each sensor channel
  results/emerald_detail.png    where the detail is sampled: the RGBE sensor, green + emerald, and the RGB Bayer pattern of the DNG

Uses results/ssf_f828.json (estimated curves) and the converter's own projection (calib.json from export_web.py), white-balanced at the reference
neutral as the DNG stores it: DNG = P . (raw / n_ref).

    python scripts/emerald_figs.py
"""
import json, os, sys
import numpy as np
import matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); sys.path.insert(0, HERE)

COL = {'R': '#d6453d', 'G': '#3f9a48', 'B': '#3b6fd1', 'E': '#14a3a3'}
NAME = {'R': 'red', 'G': 'green', 'B': 'blue', 'E': 'emerald'}
plt.rcParams.update({'font.size': 10, 'axes.spines.top': False, 'axes.spines.right': False, 'axes.edgecolor': '#888',
                     'axes.labelcolor': '#333', 'xtick.color': '#555', 'ytick.color': '#555', 'figure.dpi': 150})


def data():
    d = json.load(open(os.path.join(ROOT, 'results', 'ssf_f828.json')))
    wl, S = np.array(d['wl'], float), np.array(d['S4'], float)           # 4 x N, order R, G, B, E
    cal = next(c for c in (os.path.join(ROOT, 'web', 'calib.json'), os.path.join(ROOT, 'docs', 'calib.json')) if os.path.exists(c))
    pr = json.load(open(cal))['projections']['adobe']                       # the converter's P and reference neutral (5500 K)
    P, n = np.array(pr['P']), np.array(pr['n_ref'])
    C = P[:, :, None] * (S / n[:, None])[None]                             # 3 out x 4 in x N: what each input adds
    s = C.sum(1).max(); return wl, S / S.max(), C / s, P


def pattern(ax, cell, title, note, n=6, bright='RGBE'):
    from matplotlib.patches import FancyBboxPatch
    for y in range(n):
        for x in range(n):
            c = cell[y % 2 * 2 + x % 2]; on = c in bright
            ax.add_patch(FancyBboxPatch((x + .08, n - 1 - y + .08), .84, .84, boxstyle='round,pad=0,rounding_size=.16', lw=0, fc=COL[c] if on else '#e4e4e6'))
            if y < 2 and x < 2: ax.text(x + .5, n - .5 - y, c, ha='center', va='center', color='white' if on else '#aaa', fontsize=11, weight='bold')
    ax.set_xlim(0, n); ax.set_ylim(0, n); ax.set_aspect('equal'); ax.axis('off'); ax.set_title(title, fontsize=11, weight='bold'); ax.text(n / 2, -.35, note, ha='center', va='top', fontsize=9, color='#555')


def main():
    wl, S, C, P = data(); out = os.path.join(ROOT, 'results'); ch = 'RGBE'

    fig, axs = plt.subplots(1, 3, figsize=(9, 3.5))
    pattern(axs[0], 'ERBG', 'The sensor (.SRF)', 'four colours, one per pixel')
    pattern(axs[1], 'ERBG', 'What carries fine detail', 'green + emerald: every other pixel,\nin a checkerboard', bright='GE')
    pattern(axs[2], 'GRBG', 'The DNG', 'ordinary RGB Bayer; its greens sit where\nthe sensor had green and emerald')
    fig.subplots_adjust(left=.02, right=.98, top=.9, bottom=.16, wspace=.18)
    for x in (.345, .655): fig.text(x, .53, '→', ha='center', va='center', fontsize=20, color='#888')
    fig.savefig(os.path.join(out, 'emerald_detail.png')); plt.close(fig)

    fig, ax = plt.subplots(figsize=(6.4, 3.0))
    for i, c in enumerate(ch): ax.plot(wl, S[i], color=COL[c], lw=2.2, label=NAME[c])
    ax.set_xlabel('wavelength (nm)'); ax.set_ylabel('relative sensitivity'); ax.set_xlim(380, 730); ax.set_ylim(0, 1.05)
    ax.legend(frameon=False, ncol=1, loc='upper right'); ax.set_title('The F828 sensor: four colours (estimated)', loc='left', fontsize=11)
    fig.tight_layout(); fig.savefig(os.path.join(out, 'emerald_sensor.png')); plt.close(fig)

    fig, axs = plt.subplots(1, 3, figsize=(10, 3.1), sharey=True)
    for k, (ax, o) in enumerate(zip(axs, 'RGB')):
        for j, c in enumerate(ch):
            ax.plot(wl, C[k, j], color=COL[c], lw=2.2 if c == 'E' else 1.2, ls='-' if c == 'E' else (0, (4, 2)),
                    alpha=1 if c == 'E' else 0.7, label=f'from {NAME[c]}')
        ax.plot(wl, C[k].sum(0), color='#222', lw=2, label='DNG channel')
        ax.axhline(0, color='#aaa', lw=0.8); ax.set_xlim(380, 730); ax.set_title(f'DNG {NAME[o]}', loc='left', fontsize=11)
        ax.set_xlabel('wavelength (nm)')
    axs[0].set_ylabel('contribution'); axs[2].legend(frameon=False, fontsize=8.5, loc='upper right')
    fig.suptitle('Each DNG channel is a mix of all four sensor channels (default conversion)', x=0.01, ha='left', fontsize=11)
    fig.tight_layout(); fig.savefig(os.path.join(out, 'emerald_mix.png')); plt.close(fig)

    A = np.abs(C).sum(2); sh = A / A.sum(1, keepdims=True)                  # share of each input, by area under |curve|
    fig, ax = plt.subplots(figsize=(6.4, 2.3)); y = np.arange(3)[::-1]; left = np.zeros(3)
    for j, c in enumerate(ch):
        ax.barh(y, sh[:, j], left=left, color=COL[c], height=0.62, label=NAME[c])
        for k in range(3):
            if sh[k, j] > 0.06:
                neg = P[k, j] < 0
                ax.text(left[k] + sh[k, j] / 2, y[k], f'{"−" if neg else ""}{sh[k, j] * 100:.0f} %', ha='center', va='center',
                        color='white', fontsize=9, fontweight='bold')
        left += sh[:, j]
    ax.set_yticks(y, [f'DNG {NAME[o]}' for o in 'RGB']); ax.set_xlim(0, 1); ax.set_xticks([])
    ax.spines['bottom'].set_visible(False); ax.legend(frameon=False, ncol=4, loc='lower center', bbox_to_anchor=(0.5, 1.0))
    fig.tight_layout(); fig.savefig(os.path.join(out, 'emerald_share.png')); plt.close(fig)
    print('shares (R,G,B,E) per DNG channel:', np.round(sh * np.sign(P), 3).tolist())


if __name__ == '__main__':
    main()
