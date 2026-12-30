#!/usr/bin/env python3
"""Check GC selection against Astropy, then capture the real Rust GPU viewer.

Reads and pins existing verified caches; makes no network requests and never
edits source data. Outputs live below data/processed by default.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

import numpy as np
import pyarrow.ipc as ipc
from astropy.coordinates import SkyCoord
from astropy import units as u

ROOT = Path(__file__).resolve().parents[1]
PROTECTED = [
    'data/processed/catalogue_sources.json',
    'data/processed/updated_merged_star_exo_data.json',
    'data/raw/heasarc_bsc5p.tdat.gz',
]


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main():
    if not __debug__:
        raise RuntimeError('Verification requires Python assertions enabled')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    protected = {name: sha(ROOT/name) for name in PROTECTED}
    binary = ROOT/'target/release/starmaps-app'
    results = {}
    caches = {}

    for mode, directory in [('centre-detail', 'archive-centre-v2'),
                            ('population', 'archive-population-v1')]:
        cache = ROOT/'data/processed/candidates/galaxy-preview'/directory
        pinned = output/mode
        pinned.mkdir()
        pointer = json.loads((cache/'latest.json').read_text())
        snapshot = cache/pointer['snapshot']
        manifest = json.loads(snapshot.read_text())
        shutil.copy2(snapshot, pinned/snapshot.name)
        os.link(cache/manifest['arrow'], pinned/manifest['arrow'])
        (pinned/'latest.json').write_text(json.dumps(pointer))
        assert sha(pinned/snapshot.name) == pointer['sha256']
        assert sha(pinned/manifest['arrow']) == manifest['arrow_sha256']
        table = ipc.open_file(pinned/manifest['arrow']).read_all()
        for field, unit in [('ra_deg', 'deg'), ('dec_deg', 'deg'),
                            ('distance_pc', 'pc'), ('lower_pc', 'pc'),
                            ('upper_pc', 'pc'), ('parallax_mas', 'mas')]:
            assert table.schema.field(field).metadata[b'unit'] == unit.encode()
        ids = table['source_id'].to_numpy()
        assert len(np.unique(ids)) == len(ids)
        sky = SkyCoord(ra=table['ra_deg'].to_numpy()*u.deg,
                       dec=table['dec_deg'].to_numpy()*u.deg,
                       distance=table['distance_pc'].to_numpy()*u.pc)
        icrs = sky.cartesian.xyz.to_value(u.pc)
        gc = sky.galactic.cartesian.xyz.to_value(u.pc)
        gc[0] -= 8200.
        radius = np.linalg.norm(gc, axis=0)
        sectors = np.floor(np.mod(np.arctan2(gc[1], gc[0]), 2*np.pi)/(2*np.pi)*12).astype(int)
        radial = np.searchsorted([2000., 5000., 10000., 20000., 30000., 50000.], radius, side='right')
        base = [str(binary), '--catalogue', 'galaxy-preview', '--galaxy-data', 'archive',
                '--archive-cache', str(pinned), '--archive-sampling', mode]
        caches[mode] = (base, table, icrs, gc, radius)

        def audit(name, flags, mask, budget=1_000_000):
            path = output/(mode+'-'+name+'.json')
            subprocess.run(base+flags+['--max-stars', str(budget), '--audit', str(path)],
                           cwd=ROOT, check=True, timeout=180)
            report = json.loads(path.read_text())
            rows = report['requested_scene']
            expected = set(map(str, ids[mask]))
            assert rows['eligible'] == len(expected)
            assert len(rows['ids']) == len(set(rows['ids'])) == min(budget, len(expected))
            assert set(rows['ids']) <= expected
            if budget >= len(expected):
                assert set(rows['ids']) == expected
            coverage = report['gc_selection']['coverage']
            assert coverage['selected_rows'] == len(expected)
            assert coverage['sectors'] == np.bincount(sectors[mask], minlength=12).tolist()
            assert coverage['radial_rows'] == np.bincount(radial[mask], minlength=7).tolist()
            assert report['gc_selection']['occupied_sectors_are_not_completeness']
            results[mode+'-'+name] = {'selected_before_budget': len(expected),
                                      'drawn': rows['rows'], 'sectors': coverage['sectors']}
            # Keep reviewable memberships without redundant full-parent projections.
            report.pop('model_points', None)
            path.write_text(json.dumps(report, indent=2)+'\n')
            return rows['ids']

        full = radius <= 30000.
        audit('gc30', [], full)
        central = radius <= 1000.
        all_central = audit('gc1', ['--gc-radius-kpc', '1'], central)
        limited = audit('gc1-budget97', ['--gc-radius-kpc', '1'], central, budget=97)
        zoomed = audit('gc1-zoom', ['--gc-radius-kpc', '1', '--view-scale', '500'], central, budget=97)
        assert limited == all_central[:97] == zoomed
        assert np.all(table['distance_pc'].to_numpy()[central] > 7000.)
        audit('gc30-height', ['--gc-half-height-kpc', '.3'], full & (abs(gc[2]) <= 300.))
        if mode == 'population':
            distance = table['distance_pc'].to_numpy()
            lo, hi, parallax, error = [table[n].to_numpy() for n in
                                       ['lower_pc', 'upper_pc', 'parallax_mas', 'parallax_error_mas']]
            with np.errstate(divide='ignore', invalid='ignore'):
                quality = ((hi-lo)/(2*distance) <= .2) & np.isfinite(parallax) & np.isfinite(error) & (error > 0) & (parallax/error >= 10)
            audit('gc30-quality', ['--max-distance-half-width', '.2', '--min-parallax-snr', '10'], full & quality)
        print(f'{mode}: exact GC memberships, sector counts, height, budget and zoom verified', flush=True)

    base, table, icrs, gc, radius = caches['centre-detail']
    lookup = {str(v): i for i, v in enumerate(table['source_id'].to_numpy())}
    selected = radius <= 30000.
    captures = {}
    for name, flags in [('face-on', []), ('edge-on', ['--galaxy-edge-on']),
                        ('structure', ['--structure-analysis']),
                        ('structure-height', ['--structure-analysis', '--gc-half-height-kpc', '.3'])]:
        image = output/(name+'.png')
        selected = (radius <= 30000.) & ((abs(gc[2]) <= 300.) if name == 'structure-height' else True)
        budget = 137 if name.startswith('structure') else 200000
        subprocess.run(base+flags+['--max-stars', str(budget), '--smoke-screenshot', str(image)],
                       cwd=ROOT, check=True, timeout=180)
        frame = json.loads(image.with_suffix('.json').read_text())
        assert frame['catalogue'] == 'galaxy-preview' and not frame['include_nearby_core']
        assert frame['gc_selection']['coverage']['selected_rows'] == int(selected.sum())
        assert frame['clip_shape'] == 'rectangle' and not frame['density_overlay']['enabled']
        pivot = np.array(frame['orbit_target_icrs_pc'])
        reference = SkyCoord(l=0*u.deg, b=0*u.deg, distance=8200*u.pc,
                             frame='galactic').icrs.cartesian.xyz.to_value(u.pc)
        np.testing.assert_allclose(pivot, reference, atol=1e-6)
        left, top, width, height = frame['plot_rect']
        errors = []
        for glyph in frame['glyph_checks']:
            index = lookup[glyph['id']]
            assert selected[index]
            x, y, z = np.array(frame['camera_rows']) @ (icrs[:, index]-pivot)
            scale = min(width, height)*1.32/(3*frame['view_scale_pc']+z)
            expected = [left+width/2+x*scale, top+height/2+y*scale]
            errors.append(float(np.max(abs(np.array(expected)-glyph['logical_xy']))))
        assert len(errors) == 64 and max(errors) < .003
        if name.startswith('structure'):
            maps = frame['structure_analysis']
            assert maps['input_rows'] == int(selected.sum()) > frame['scene_records']
            weights = table['population'].to_numpy()/table['sample_rows'].to_numpy()
            for key, second in [('face', 1), ('edge', 2)]:
                inside = selected & (abs(gc[0]) < 30000.) & (abs(gc[second]) < 30000.)
                assert maps[key+'_sample_sum'] == int(inside.sum())
                np.testing.assert_allclose(maps[key+'_weighted_sum'], weights[inside].sum(), rtol=1e-10)
        captures[name] = {'checked_glyphs': len(errors), 'max_projection_error_px': max(errors),
                          'selected_before_budget': frame['eligible'], 'drawn': frame['scene_records']}

    image = output/'current-default.png'
    subprocess.run([str(binary), '--smoke-screenshot', str(image)], cwd=ROOT, check=True, timeout=120)
    default = json.loads(image.with_suffix('.json').read_text())
    assert default['catalogue'] == 'legacy' and default['gc_selection'] is None
    assert {name: sha(ROOT/name) for name in PROTECTED} == protected
    free = shutil.disk_usage(ROOT).free
    assert free >= 10*2**30
    report = {'status': 'verified', 'selection_cases': results, 'native_gpu': captures,
              'current_remains_default': True, 'protected_inputs_unchanged': protected,
              'free_gib': free/2**30,
              'limits': 'Selection completeness is within retained verified caches, not a census of the physical Galaxy. Original model uncertainties and sampling weights remain unchanged.'}
    (output/'verification.json').write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
