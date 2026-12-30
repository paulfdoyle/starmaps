#!/usr/bin/env python3
"""Matched-scale original/hybrid and distance-prior comparison figures.

Reads existing verified count rasters only. No source download, distance refit,
interpolation, smoothing or scientific catalogue edit is performed.
"""
import hashlib
import json
from pathlib import Path
import shutil

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.colors import LogNorm
from matplotlib.patches import Circle
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
ORIGINAL = ROOT/'data/processed/galaxy_preview_verification/full-unthinned-20261225T172657Z'
CURRENT = ROOT/'datasets/gaia-light-diagnostics/v1'
OUTPUT = ROOT/'datasets/gaia-light-diagnostics/comparison'
SUN = np.array([-8.2, 0.])


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    original_report = json.loads((ORIGINAL/'report.json').read_text())
    original_verification = json.loads((ORIGINAL/'verification.json').read_text())
    manifest = json.loads((CURRENT/'manifest.json').read_text())
    assert sha(ORIGINAL/'count-maps.npz') == original_verification['artifacts_sha256']['count-maps.npz']
    assert manifest['status'] == 'complete' and not manifest['test_subset']
    source_arrays = np.load(ORIGINAL/'count-maps.npz')
    original_parent = original_report['counts']['valid_3d_rows']
    assert original_parent == 975641818
    arrays = {}
    parents = {'original': original_parent}
    records = {}
    inputs = {'original_count_maps_sha256': sha(ORIGINAL/'count-maps.npz'),
              'diagnostic_manifest_sha256': sha(CURRENT/'manifest.json'), 'rasters': {}}
    for axis in ['face', 'edge']:
        # Original arrays are [x,y/z] at 50 pc, diagnostic arrays [y/z,x]
        # at 150 pc. Exact integer 3x3 rebinning puts both on the same grid.
        raw = source_arrays['detail_'+axis]
        assert raw.shape == (1200, 1200)
        assert int(raw.sum()) == original_report['views']['detail_'+axis]['records_in_frame']
        arrays['original_'+axis] = raw.T.reshape(400, 3, 400, 3).sum(axis=(1, 3))
        assert arrays['original_'+axis].sum() == raw.sum()
        for method in ['hybrid', 'supported', 'best_near', 'best_broad']:
            frame = next(f for f in manifest['frames'] if f['id'] == method+'_'+axis)
            path = CURRENT/frame['file']
            assert sha(path) == frame['sha256']
            full = np.fromfile(path, dtype='<f8').reshape(800, 800)
            assert abs(float(full.sum())-frame['rows_in_frame']) < .01
            arrays[method+'_'+axis] = full[200:600, 200:600]
            assert arrays[method+'_'+axis].shape == (400, 400)
            parents[method] = frame['population_rows']
            inputs['rasters'][frame['id']] = frame['sha256']
    relative = {key: values/parents[key.rsplit('_', 1)[0]]*1e6 for key, values in arrays.items()}
    vmax = float(10**np.ceil(np.log10(max(v.max() for v in relative.values()))))
    norm = LogNorm(vmin=.001, vmax=vmax)
    cmap = plt.get_cmap('magma').copy()
    cmap.set_under('#070b12')
    cmap.set_bad('#070b12')
    plt.rcParams.update({'font.size': 11, 'axes.titlesize': 14, 'figure.titlesize': 18,
                         'savefig.facecolor': 'white'})
    original_fraction = original_report['metrics']['fraction_within_5_kpc_of_sun']*100
    fractions = {'original': original_fraction}
    fractions.update({key: value['within_5_kpc']/value['rows']*100
                      for key, value in manifest['metrics'].items()})
    for key, image in arrays.items():
        method, axis = key.rsplit('_', 1)
        iy, ix = np.unravel_index(image.argmax(), image.shape)
        peak = np.array([-30+(ix+.5)*.15, -30+(iy+.5)*.15])
        records[key] = {'parent_source_equivalents': parents[method],
                        'source_equivalents_in_60_kpc_crop': float(image.sum()),
                        'within_5_kpc_of_sun_percent_3d': fractions[method],
                        'projected_peak_gc_kpc': peak.tolist(),
                        'projected_peak_distance_from_sun_kpc': float(np.linalg.norm(peak-SUN))}

    def panel(ax, key, title, mark_five=True):
        method, axis = key.rsplit('_', 1)
        artist = ax.imshow(np.ma.masked_less_equal(relative[key], 0), origin='lower',
            extent=(-30, 30, -30, 30), interpolation='nearest', aspect='equal',
            cmap=cmap, norm=norm)
        ax.set_facecolor('#070b12')
        ax.scatter([-8.2], [0], color='#5ef6fa', marker='+', s=95, linewidth=1.6, zorder=5)
        ax.scatter([0], [0], color='#87ef7c', marker='+', s=95, linewidth=1.6, zorder=5)
        ax.annotate('Sun', (-8.2, 0), xytext=(-10, -20), textcoords='offset points',
                    color='#5ef6fa', fontsize=11, weight='bold')
        ax.annotate('GC', (0, 0), xytext=(6, -20), textcoords='offset points',
                    color='#87ef7c', fontsize=11, weight='bold')
        if mark_five:
            ax.add_patch(Circle(SUN, 5, fill=False, edgecolor='#5ef6fa',
                                linestyle=(0, (3, 4)), linewidth=.9, alpha=.9))
        ax.set(xlim=(-30, 30), ylim=(-30, 30), xlabel='Galactic x (kpc)',
               ylabel=('Galactic y' if axis == 'face' else 'Galactic z')+' (kpc)',
               xticks=np.arange(-30, 31, 10), yticks=np.arange(-30, 31, 10))
        ax.set_title(title, pad=12)
        return artist

    for axis in ['face', 'edge']:
        fig, axes = plt.subplots(1, 2, figsize=(16, 8.6), layout='constrained')
        for ax, method, label in zip(axes, ['original', 'hybrid'],
                ['Original Gaia reconstruction', 'Best-guess hybrid reconstruction']):
            panel(ax, method+'_'+axis,
                f"{label}\n{parents[method]/1e6:,.1f} million sources | {fractions[method]:.2f}% within 5 kpc (3D)")
        if axis == 'face':
            peak = records['hybrid_face']['projected_peak_gc_kpc']
            axes[1].annotate('Peak still by the Sun', xy=peak, xytext=(-27, -17),
                color='#b6faff', fontsize=12,
                arrowprops={'arrowstyle': '->', 'color': '#b6faff', 'lw': 1.2})
        axes[1].annotate('Prior-sensitive pile-up near 2L\nnot an observed Galactic ring',
            xy=(-8.2, 10), xytext=(0, 22), color='#b6faff', fontsize=10,
            arrowprops={'arrowstyle': '->', 'color': '#b6faff'})
        bar = fig.colorbar(plt.cm.ScalarMappable(norm=norm, cmap=cmap), ax=axes,
                           shrink=.76, pad=.025)
        bar.set_label('Source-equivalents per million parent sources / 150 pc pixel\n(shared logarithmic colour scale)')
        fig.suptitle(('Face-on' if axis == 'face' else 'Edge-on')+
            ': the hybrid spreads sources out, but the Sun-centred concentration remains', fontsize=17)
        fig.supxlabel('Same central 60 kpc field and exact 150 pc bins; dashed circle = projected 5 kpc around the Sun.\n'
            'Original = full eligible Gaia/model-distance population before viewer thinning. Hybrid = expanded all-source population.\n'
            'Different membership and distance estimators: the 78% → 42% change is not an isolated measurement of bias removal. Colour is record density, not light.',
            fontsize=10)
        fig.savefig(OUTPUT/f'original-vs-hybrid-{axis}.png', dpi=160)
        plt.close(fig)

    fig, axes = plt.subplots(2, 3, figsize=(19, 13.3), layout='constrained')
    choices = [('supported', 'Parallax-led control',
                'S/N ≥5, clear flag, RUWE ≤1.4; incomplete nearby subset'),
               ('best_near', 'Same 2 billion sources | short prior', 'EDSD L=1.35 kpc; weak-data mode near 2.7 kpc'),
               ('best_broad', 'Same 2 billion sources | broad prior', 'EDSD L=5 kpc; weak-data mode near 10 kpc')]
    for col, (method, title, detail) in enumerate(choices):
        for row, axis in enumerate(['face', 'edge']):
            panel(axes[row, col], method+'_'+axis,
                (f'{title}\n{detail}\n{fractions[method]:.2f}% within 5 kpc (3D)' if row == 0 else
                 'Edge-on: '+title), mark_five=False)
            if method in ['best_near', 'best_broad']:
                radius = 2.7 if method == 'best_near' else 10.
                axes[row, col].annotate('2L prior-mode scale', xy=(-8.2, radius),
                    xytext=(-25, 21), color='#b6faff', fontsize=10,
                    arrowprops={'arrowstyle': '->', 'color': '#b6faff'})
    bar = fig.colorbar(plt.cm.ScalarMappable(norm=norm, cmap=cmap), ax=axes,
                       shrink=.74, pad=.015)
    bar.set_label('Source-equivalents per million parent sources / 150 pc pixel\n(same logarithmic colour scale as the original/hybrid comparison)')
    fig.suptitle('What follows the measurements, and what follows the distance prior?', fontsize=20)
    fig.supxlabel('Left: formally stronger parallax evidence; its nearby concentration is also a survey/quality-selection effect.\n'
        'Middle and right: identical source identities and the same inference rule, changing only the EDSD distance-prior scale.\n'
        'The moving shell/halo is assumption-sensitive. Fine outer grids/shells include finite prior-only quadrature artifacts; they are not observed arms.\n'
        'All panels: central 60 kpc, no smoothing. Even the original Gaia 3D reconstruction uses inferred distances.', fontsize=11)
    fig.savefig(OUTPUT/'distance-assumptions.png', dpi=160)
    plt.close(fig)

    fig, axes = plt.subplots(1, 2, figsize=(16, 8.4), layout='constrained')
    for ax, method, length in zip(axes, ['best_near', 'best_broad'], [1.35, 5.]):
        panel(ax, method+'_face',
              f'Assumed distance-prior scale L={length:g} kpc\n'
              f'{fractions[method]:.2f}% placed within 5 kpc of Sun (3D)', mark_five=False)
        ax.annotate(f'2L = {2*length:g} kpc', xy=(-8.2, 2*length), xytext=(-25, 22),
                    color='#b6faff', fontsize=12,
                    arrowprops={'arrowstyle': '->', 'color': '#b6faff'})
    fig.colorbar(plt.cm.ScalarMappable(norm=norm, cmap=cmap), ax=axes, shrink=.77, pad=.025,
                 label='Source-equivalents per million parent sources / 150 pc pixel\n(shared logarithmic colour scale)')
    fig.suptitle('Same 2 billion source identities: change only the distance prior', fontsize=18)
    fig.supxlabel('Parallax-only sensitivity test, not the hybrid: same inference rule, native fallback and source membership.\n'
                  'The shell moves with the assumption. Fine grids/arcs include prior-only quadrature artifacts; they are not observed Galactic structure.\n'
                  'Same central 60 kpc and exact 150 pc bins; no smoothing.', fontsize=11)
    fig.savefig(OUTPUT/'prior-scale-only.png', dpi=160)
    plt.close(fig)

    screenshot = Path('/var/folders/7w/0tdh1b392996833sn2qq6j_h0000gp/T/TemporaryItems/NSIRD_screencaptureui_Ae2Mae/Screenshot 2026-12-27 at 00.19.20.png')
    if screenshot.exists():
        shutil.copy2(screenshot, OUTPUT/'original-point-view-reference.png')
    report = {'status': 'verified', 'generator': 'scripts/compare_gaia_diagnostics.py',
              'inputs': inputs, 'grid': {'extent_kpc': [-30, 30, -30, 30],
              'pixel_width_pc': 150, 'original_rebin': 'Exact integer sum of 3x3 50 pc pixels; transpose [x,y] to [y,x]',
              'diagnostic_crop': 'Rows/columns 200:600 of 800x800 full ±60 kpc maps'},
              'colour': {'quantity': 'source-equivalents / million full-parent sources / pixel',
                         'vmin': .001, 'vmax': vmax, 'scale': 'logarithmic', 'shared': True},
              'metrics': records, 'prior_sensitive_fraction_all_sources': manifest['counts']['prior_sensitive_gt25percent']/manifest['native_source_rows'],
              'limits': ['Different original/hybrid source membership, not a paired-sample bias correction.',
                         'The original reconstruction already uses model-dependent GSP-Phot distances.',
                         'Prior-only angular/radial quadrature introduces visible grid/shell artifacts.',
                         'Neither reconstruction is a complete or selection-corrected physical census.'],
              'outputs': {p.name: sha(p) for p in sorted(OUTPUT.glob('*.png'))}}
    (OUTPUT/'comparison.json').write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps({'status': 'verified', 'output': str(OUTPUT), 'peaks': {
        k: records[k] for k in ['original_face', 'hybrid_face']}, 'shared_colour_max': vmax}, indent=2))


if __name__ == '__main__':
    main()
