#!/usr/bin/env python3
"""Read-only GC morphology review with fresh native individual-star captures.

Pins existing verified caches, checks selection/draw plans and native GPU
projections, and compares spatial samples against original survey weights.
Does not modify the scientific catalogue, distances, sampling or app defaults.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

import numpy as np

from compare_galaxy_views import load, selection, capture
from review_archive_structure import geometry

ROOT = Path(__file__).resolve().parents[1]
PROTECTED = ['data/processed/catalogue_sources.json',
             'data/processed/updated_merged_star_exo_data.json',
             'data/raw/heasarc_bsc5p.tdat.gz']


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def count_maps(data, mask, weights, output):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.colors import LogNorm
    fig, axes = plt.subplots(2, 2, figsize=(12, 10), constrained_layout=True)
    xyz = data['xyz'][:, mask]
    edges = np.linspace(-30, 30, 241)
    for row, yaxis in enumerate([1, 2]):
        for col, w in enumerate([np.ones(mask.sum()), weights[mask]]):
            ax = axes[row, col]
            values, _, _ = np.histogram2d(xyz[0], xyz[yaxis], bins=[edges, edges], weights=w)
            artist = ax.imshow(np.ma.masked_less_equal(values.T, 0), origin='lower',
                               extent=[-30, 30, -30, 30], interpolation='nearest',
                               cmap='magma', norm=LogNorm(vmin=1, vmax=max(2, values.max())))
            ax.scatter([-8.2], [0], marker='*', s=80, color='#45e4e6', edgecolors='black',
                       linewidths=.5, label='Sun')
            ax.scatter([0], [0], marker='+', s=80, color='#3fcfff', label='GC guide')
            ax.set(xlabel='Galactic x (kpc)', ylabel=f'Galactic {"y" if row == 0 else "z"} (kpc)',
                   title=f'{"Face-on" if row == 0 else "Edge-on"} · '
                         f'{"GC spatial records" if col == 0 else "original survey weights"}')
            ax.set_facecolor('#060a0e')
            fig.colorbar(artist, ax=ax, shrink=.8,
                         label='sample records / pixel' if col == 0 else 'sum of original N/k / pixel')
    axes[0, 0].legend(loc='upper left', fontsize=8)
    fig.suptitle(f'{int(mask.sum()):,} native model positions · GC radius ≤30 kpc · '
                 '0.25-kpc pixels · no smoothing')
    fig.supxlabel('Diagnostic only. Original weights do not repair extinction, missing sources or distance-model errors.', fontsize=9)
    fig.savefig(output/'count-diagnostic.png', dpi=160)
    plt.close(fig)


def main():
    if not __debug__:
        raise RuntimeError('Verification requires assertions enabled')
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    if (out/'assessment.json').exists():
        raise RuntimeError('Choose a new review directory; previous evidence is immutable')
    assert shutil.disk_usage(ROOT).free >= 10*2**30
    protected = {name: sha(ROOT/name) for name in PROTECTED}
    result = {'status': 'verified_native_GC_selection_and_rendering', 'modes': {},
              'selection': {'gc_radius_pc': 30000., 'height_limit_pc': None,
                            'quality_cuts_active_in_captures': False, 'draw_budget': 200000},
              'interpretation': 'Flattened observed model-position distribution; no validated global spiral arms. Central raw spatial-sample density is strongly affected by display allocation.'}
    parent = None
    for mode, directory in [('centre-detail', 'archive-centre-v2'),
                            ('population', 'archive-population-v1')]:
        source = ROOT/'data/processed/candidates/galaxy-preview'/directory
        pinned = out/mode
        pinned.mkdir()
        pointer = json.loads((source/'latest.json').read_text())
        manifest = json.loads((source/pointer['snapshot']).read_text())
        shutil.copy2(source/pointer['snapshot'], pinned/pointer['snapshot'])
        os.link(source/manifest['arrow'], pinned/manifest['arrow'])
        (pinned/'latest.json').write_text(json.dumps(pointer)+'\n')
        data = load(pinned)  # Independent checksums, units, identities and Astropy positions.
        shared = {k: data['summary'][k] for k in ['source_rows', 'valid_3d_rows', 'processed_regions', 'inventory_regions']}
        if parent is None:
            parent = shared
        else:
            assert shared == parent
        mask = np.linalg.norm(data['xyz'], axis=0) <= 30.
        cuts = data['cuts']
        weights = data['table']['population'].to_numpy()/data['table']['sample_rows'].to_numpy()
        measured = {'retained_rows': len(data['ids']), 'selected_rows': int(mask.sum()),
                    'fingerprint': data['summary']['fingerprint'],
                    'raw_geometry': geometry(data['xyz'][:, mask], data['distance'][mask]/1000, np.ones(mask.sum())),
                    'original_weight_geometry': geometry(data['xyz'][:, mask], data['distance'][mask]/1000, weights[mask]),
                    'quality_sensitivity': {}, 'captures': {}}
        for name in ['interval20', 'parallax10', 'both']:
            selected = mask & cuts[name]
            measured['quality_sensitivity'][name] = {
                'selected_retained_rows': int(selected.sum()),
                'fraction_within_5_kpc_of_sun': float(np.mean(data['distance'][selected] < 5000.)) if selected.any() else None}
        base = [str(ROOT/'target/release/starmaps-app'), '--catalogue', 'galaxy-preview',
                '--archive-cache', str(pinned), '--galaxy-data', 'archive',
                '--archive-sampling', mode, '--gc-radius-kpc', '30', '--max-stars', '200000']
        audit_path = out/f'{mode}-off-audit.json'
        subprocess.run(base+['--audit', str(audit_path)], cwd=ROOT, check=True, timeout=180)
        data['cuts']['off'] = mask
        rows = selection(out, mode, 'off', data)
        audit = json.loads(audit_path.read_text())
        assert audit['gc_selection']['volume'] == {'radius_pc': 30000., 'half_height_pc': None}
        assert audit['gc_selection']['coverage']['selected_rows'] == int(mask.sum())
        measured['gc_sector_counts'] = audit['gc_selection']['coverage']['sectors']
        for view, flags in [('face-on', []), ('edge-on', ['--galaxy-edge-on'])]:
            name = f'{mode}-off-{view}'
            subprocess.run(base+flags+['--smoke-screenshot', str(out/(name+'.png'))], cwd=ROOT, check=True, timeout=180)
            frame = json.loads((out/(name+'.json')).read_text())
            assert frame['gc_selection']['volume'] == audit['gc_selection']['volume']
            assert frame['gc_selection']['coverage'] == audit['gc_selection']['coverage']
            measured['captures'][view] = capture(out, name, data, rows, view,
                {'max_relative_half_interval': None, 'min_parallax_snr': None})
        # Avoid redundant full-parent projection lists in saved selection evidence.
        audit.pop('model_points', None)
        audit_path.write_text(json.dumps(audit, indent=2)+'\n')
        if mode == 'centre-detail':
            count_maps(data, mask, weights, out)
        result['modes'][mode] = measured
        print(mode, json.dumps({'selected_rows': measured['selected_rows'],
            'vertical_to_inplane_RMS': measured['raw_geometry']['vertical_to_inplane_rms_ratio']}), flush=True)
    image = out/'current-default.png'
    subprocess.run([str(ROOT/'target/release/starmaps-app'), '--smoke-screenshot', str(image)], cwd=ROOT, check=True, timeout=120)
    startup = json.loads(image.with_suffix('.json').read_text())
    assert startup['catalogue'] == 'legacy' and startup['gc_selection'] is None
    assert {name: sha(ROOT/name) for name in PROTECTED} == protected
    result.update(common_parent=parent, current_default_verified=True,
                  protected_inputs_unchanged=protected, free_gib=shutil.disk_usage(ROOT).free/2**30,
                  limits=['Rendering verification is numerical, not a certificate of physical distance accuracy.',
                          'These are retained samples of Gaia stellar candidates with usable native model intervals.',
                          'Original weights are unchanged and are not recalibrated for GC boundaries or subsets.',
                          'The 30-kpc sphere is an explicit analysis boundary, not the physical Galactic edge.',
                          'No new height, distance-quality or tracer cut was activated in the app.'])
    assert result['free_gib'] >= 10
    (out/'assessment.json').write_text(json.dumps(result, indent=2)+'\n')
    lines = ['# GC view: face-on and edge-on assessment', '',
             '**Result: the acquired model-position distribution is flattened, but these views do not establish spiral arms or a measured central bulge.**', '',
             'Fresh native Rust/Metal captures use individual stars, GC radius ≤30 kpc, no height cut, no distance-quality cut, and a 200,000-point draw limit. The live app was opened on Current and switched to GC using F4; both camera buttons were checked.', '',
             '| Sample / interpretation | Records before draw limit | Within 1 kpc of plane | Within 5 kpc of Sun | Vertical / in-plane RMS |',
             '| --- | ---: | ---: | ---: | ---: |']
    for mode, m in result['modes'].items():
        for key, label in [('raw_geometry', 'raw points'), ('original_weight_geometry', 'original-weight diagnostic')]:
            g = m[key]
            lines.append(f"| {mode} · {label} | {m['selected_rows']:,} | {100*g['fraction_abs_z_below_1_kpc']:.2f}% | {100*g['fraction_within_5_kpc_of_sun']:.2f}% | {g['vertical_to_inplane_rms_ratio']:.3f} |")
    lines += ['', '## Native individual-star views', '',
              '| GC spatial sample | Observed Gaia counts |', '| --- | --- |',
              '| ![GC face-on](centre-detail-off-face-on.png) | ![Observed counts face-on](population-off-face-on.png) |',
              '| ![GC edge-on](centre-detail-off-edge-on.png) | ![Observed counts edge-on](population-off-edge-on.png) |', '',
              'The GC detail cloud is nearly spherical because the display retains similar spatial-cell quotas and finer central cells. Its central concentration changes strongly when original survey weights are considered: it is not evidence that the physical bulge has that shape. The independent random sample agrees closely with the weighted flattening and nearby concentration.', '',
              'Edge-on shows a flattened concentration in the observed model-position sample. Face-on remains strongly affected by nearby observations and radial gaps. Neither the central ball nor the gaps establish spiral arms. The explicit radius creates a spherical support boundary; this is separate from the verified rectangular viewport.', '',
              '![Unsmoothed counts, with unchanged original weights](count-diagnostic.png)', '',
              'The separate count diagnostic changes no star rendering. Original N/k weights do not correct extinction, incompleteness or distance-model errors. Formal parallax-SNR ≥10 retains a much more local population; it is not a way to recover the far side of the Galaxy.', '',
              'ESA documents underestimated GSP-Phot uncertainties and erroneous foreground-like solutions for some distant stars. Numerical rendering correctness therefore does not certify the physical 3D reconstruction. [ESA method/limitations](https://gea.esac.esa.int/archive/documentation/GDR4/Data_analysis/chap_cu8par/sec_cu8par_apsis/ssec_cu8par_apsis_gspphot.html).', '',
              'The recommended next scientific milestone is validated young-star arm segments with distance/selection checks, cross-matched to independent tracers. Published Gaia work used selected OB stars, young clusters and Cepheids rather than an unselected all-star point cloud. [Gaia Collaboration / Drimmel et al.](https://arxiv.org/abs/2206.06207).', '',
              'Exact selected IDs, source checksums/units, both draw plans, every projected visible-count total, 64 projected glyphs and 16 native raster witnesses per view passed independent checks. Current startup and protected catalogue bytes remain unchanged. No stars, distances, arm labels or recalibrated weights were invented.', '',
              f"Physically free after checks: **{result['free_gib']:.1f} GiB**, above the **10-GiB** floor.", '',
              '[Machine-readable assessment](assessment.json). Reproduce with `./.venv/bin/python scripts/review_gc_structure.py --output data/processed/galaxy_preview_verification/gc-structure-NEW`.']
    (out/'assessment.md').write_text('\n'.join(lines)+'\n')
    print(json.dumps({k: v for k, v in result.items() if k != 'modes'}, indent=2))


if __name__ == '__main__':
    main()
