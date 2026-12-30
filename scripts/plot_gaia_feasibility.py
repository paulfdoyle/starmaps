#!/usr/bin/env python3
"""Readable overview from saved full-archive count maps; no catalogue rescan."""
import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.colors import LogNorm
import numpy as np


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('audit', type=Path)
    args = parser.parse_args()
    report = json.loads((args.audit/'report.json').read_text())
    assert report['status'] == 'complete'
    maps = np.load(args.audit/'count-maps.npz')
    fig, axes = plt.subplots(2, 2, figsize=(12, 8), constrained_layout=True,
                             gridspec_kw={'height_ratios': [3, 1]})
    for col, (selection, label) in enumerate([
            ('all_model', 'All qualifying native model distances'),
            ('formal_precision', 'Formal distance precision + parallax S/N cuts')]):
        n = report['metrics'][selection]['rows']
        for row, view in enumerate(['face', 'edge']):
            ax = axes[row, col]
            values = maps[selection+'__'+view]
            assert int(values.sum()) == report['metrics'][selection]['map_count_in_bounds'][view]
            bounds = (-30, 30, -30, 30) if row == 0 else (-30, 30, -10, 10)
            artist = ax.imshow(np.ma.masked_less_equal(values.T, 0), origin='lower',
                               extent=bounds, interpolation='nearest', aspect='equal',
                               cmap='magma', norm=LogNorm(vmin=1, vmax=max(2, values.max())))
            ax.set_facecolor('#060a0e')
            ax.scatter([-8.2], [0], color='#4fe7ed', marker='*', s=95, edgecolor='black', linewidth=.6, label='Sun')
            ax.scatter([0], [0], color='#43caff', marker='+', s=90, linewidth=1.5, label='Centre guide')
            ax.set_xlabel('Galactic x (kpc)', fontsize=10)
            ax.set_ylabel('Galactic '+('y' if row == 0 else 'z')+' (kpc)', fontsize=10)
            ax.tick_params(labelsize=9)
            ax.set_title(('Face-on' if row == 0 else 'Edge-on')+' · '+label+'\n'+
                         f'{n:,} total; {int(values.sum()):,} in frame', fontsize=10)
            bar = fig.colorbar(artist, ax=ax, shrink=.9, pad=.025)
            bar.set_label('actual sources / 100-pc pixel', fontsize=9)
            bar.ax.tick_params(labelsize=8)
            if row == col == 0:
                ax.legend(loc='upper left', fontsize=9)
    fig.suptitle(f"Full-archive test: {report['counts']['source_rows']:,} Gaia source rows inspected\n"
                 'Every qualifying record contributes once; no viewer point cap', fontsize=13)
    fig.supxlabel('Native GSP-Phot distances · no smoothing, synthetic stars or selection correction\n'
                  'Logarithmic counts; each colour scale is separate. Precision cuts do not certify distance accuracy.', fontsize=9)
    fig.savefig(args.audit/'overview.png', dpi=160)
    plt.close(fig)


if __name__ == '__main__':
    main()
