#!/usr/bin/env python3
"""Plot sealed survey images beside samples exported by the native geometry test.

Run actual_hecate_and_sga_projection_matches_photos first. This diagnostic uses
native point offsets/colours, not a reconstruction or a screenshot of the UI.
Original images and catalogues are read-only.
"""
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'datasets/galaxy-images/photo-3d-comparison'


def main():
    report = json.loads((DATA / 'shape-fidelity.json').read_text())
    fig, axes = plt.subplots(2, 3, figsize=(13, 9), facecolor='#060a10')
    titles = ['Registered survey photograph', 'New model · photographic angle',
              'Orbit 45° · depth is estimated']
    for ax, title in zip(axes[0], titles):
        ax.set_title(title, color='white', fontsize=13, pad=15)
    for row, name in enumerate(('hecate', 'sga')):
        data = json.loads((DATA / f'{name}-shape-samples.json').read_text())
        receipt = json.loads((DATA / f'{name}-receipt.json').read_text())
        native = receipt['native_row']
        radius = float(native['R1']) if name == 'hecate' else native['D26'] / 2
        half = np.deg2rad(receipt['fov_deg']) / 2 / np.tan(np.deg2rad(radius / 60))
        offsets = np.array([p['offset'] for p in data['samples']])
        colours = np.array([p['rgb'] for p in data['samples']]) / 255
        view = offsets @ np.asarray(data['camera']).T
        orbit = view.copy()
        angle = np.deg2rad(45)
        orbit[:, 0] = view[:, 0] * np.cos(angle) + view[:, 2] * np.sin(angle)
        orbit[:, 2] = -view[:, 0] * np.sin(angle) + view[:, 2] * np.cos(angle)
        axes[row, 0].imshow(plt.imread(DATA / data['registered_image']),
                            extent=(-half, half, half, -half))
        for col, points in ((1, view), (2, orbit)):
            order = np.argsort(points[:, 2])
            axes[row, col].scatter(points[order, 0], points[order, 1],
                                  c=colours[order], s=.32, alpha=.9,
                                  marker='o', linewidths=0, rasterized=True)
        for ax in axes[row]:
            ax.set_facecolor('#060a10')
            ax.set_xlim(-half, half)
            ax.set_ylim(half, -half)
            ax.set_aspect('equal')
            ax.set_xticks([])
            ax.set_yticks([])
            for spine in ax.spines.values():
                spine.set_color('#334155')
        label = ('HECATE · 2MASXJ09383447+0853159' if name == 'hecate'
                 else 'SGA · PGC1059782 (SGA_ID 45609)')
        metrics = report['examples'][row]
        axes[row, 0].set_xlabel(label, color='#cbd5e1', fontsize=10)
        axes[row, 1].set_xlabel(
            f"Weighted light ratio: photo {metrics['projected_axis_ratio_photo']:.3f} · model {metrics['projected_axis_ratio_model']:.3f}",
            color='#cbd5e1', fontsize=10)
        axes[row, 2].set_xlabel('Unseen thickness is illustrative, not measured',
                                color='#fbbf24', fontsize=10)
    fig.suptitle('Image-constrained galaxy shapes', fontsize=20, color='white', y=.98)
    fig.text(.5, .025,
             'Native geometry diagnostic · 24,576 light samples per galaxy · same angular field in each row\n'
             'Source RGB and catalogues preserved. Models retain the existing sky-background/aperture mask; foreground stars may remain.',
             ha='center', color='#94a3b8', fontsize=10, linespacing=1.6)
    fig.subplots_adjust(left=.025, right=.985, top=.91, bottom=.11, wspace=.06, hspace=.23)
    output = DATA / 'shape-comparison.png'
    fig.savefig(output, dpi=180, facecolor=fig.get_facecolor())
    print(output)


if __name__ == '__main__':
    main()
