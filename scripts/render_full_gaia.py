#!/usr/bin/env python3
"""Render every eligible native Gaia model position, without viewer thinning.

Pins the native evidence of one complete Rust importer generation. Revalidates
every input and independently matches its eligibility/hold accounting. Every
selected record contributes once to each full-extent integer projection.
Only count maps, plots and provenance are written; native data stay read-only.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import shutil
import time

import numpy as np
import pyarrow.compute as pc
from astropy.coordinates import SkyCoord
from astropy import units as u

from audit_gaia_galaxy_feasibility import (
    array, bin_points, digest, guard, matched_indices, now, read_group, save,
)

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ['source_id', 'ra', 'dec', 'ref_epoch', 'distance_gspphot', 'classprob_dsc_combmod_star']
AP = ['source_id', 'distance_gspphot', 'distance_gspphot_lower', 'distance_gspphot_upper']
RADII_PC = np.array([0, 2000, 4000, 6000, 8000, 10000, 12000, 16000, 20000,
                     30000, 50000, 100000, 200000, np.inf])
PROTECTED = ['data/processed/catalogue_sources.json',
             'data/processed/updated_merged_star_exo_data.json',
             'data/raw/heasarc_bsc5p.tdat.gz']
COUNTERS = ['source_rows', 'ap_rows', 'joined_rows', 'ap_only_rows',
            'not_star_candidate', 'held_no_ap', 'held_no_distance',
            'held_direction', 'held_interval', 'valid_3d_rows']


def eligible_rows(src, ap):
    """Independent vector form of archive::region's ordered base criteria."""
    ids = array(src, 'source_id')
    # Rust promotes native f32 measurements to f64 before thresholding. Preserve
    # that boundary, including the representable float immediately below 0.9.
    probability = array(src, 'classprob_dsc_combmod_star').astype(np.float64, copy=False)
    star = np.isfinite(probability) & (probability >= .9)
    totals = Counter(source_rows=len(src), not_star_candidate=int((~star).sum()))
    if ap is None:
        totals['held_no_ap'] = int(star.sum())
        return np.array([], dtype=np.int64), totals
    si, ai = matched_indices(ids, array(ap, 'source_id'))
    totals.update(ap_rows=len(ap), joined_rows=len(si), ap_only_rows=len(ap)-len(si))
    sm = star[si]
    totals['held_no_ap'] = int(star.sum()-sm.sum())
    si, ai = si[sm], ai[sm]
    source_distance = array(src, 'distance_gspphot')[si]
    distance = array(ap, 'distance_gspphot')[ai]
    snull = pc.is_null(src['distance_gspphot']).to_numpy()[si]
    anull = pc.is_null(ap['distance_gspphot']).to_numpy()[ai]
    assert np.array_equal(snull, anull), 'Native source/AP null disagreement'
    assert np.all(snull | (source_distance == distance) |
                  (np.isnan(source_distance) & np.isnan(distance))), 'Native distance disagreement'
    positive = np.isfinite(distance) & (distance > 0)
    ra, dec = [array(src, n)[si] for n in ['ra', 'dec']]
    direction = np.isfinite(ra) & (ra >= 0) & (ra < 360) & np.isfinite(dec) & (dec >= -90) & (dec <= 90)
    lo, hi = [array(ap, n)[ai] for n in ['distance_gspphot_lower', 'distance_gspphot_upper']]
    interval = np.isfinite(lo) & np.isfinite(hi) & (lo > 0) & (lo <= distance) & (distance <= hi)
    totals['held_no_distance'] = int((~positive).sum())
    totals['held_direction'] = int((positive & ~direction).sum())
    totals['held_interval'] = int((positive & direction & ~interval).sum())
    selected = si[positive & direction & interval]
    assert np.all(array(src, 'ref_epoch')[selected] == 2017.5)
    totals['valid_3d_rows'] = len(selected)
    return selected, totals


def plot(output):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.colors import LogNorm
    report = json.loads((output/'report.json').read_text())
    assert report['status'] == 'complete'
    maps = np.load(output/'count-maps.npz')
    for level, filename in [('full', 'all-eligible-face-edge.png'),
                            ('detail', 'central-face-edge.png')]:
        fig, axes = plt.subplots(1, 2, figsize=(15, 7.5), constrained_layout=True)
        for axis, view in zip(axes, ['face', 'edge']):
            key = level+'_'+view
            config = report['views'][key]
            values = maps[key]
            assert int(values.sum()) == config['records_in_frame']
            artist = axis.imshow(np.ma.masked_less_equal(values.T, 0), origin='lower',
                extent=config['extent_kpc'], interpolation='nearest', aspect='equal',
                cmap='magma', norm=LogNorm(vmin=1, vmax=max(2, values.max())))
            axis.set_facecolor('#060a0e')
            axis.scatter([-8.2], [0], color='#4fe7ed', marker='*', s=85,
                         edgecolor='black', linewidth=.6, label='Sun')
            axis.scatter([0], [0], color='#43caff', marker='+', s=80,
                         linewidth=1.5, label='GC guide')
            axis.set(xlabel='Galactic x (kpc)', ylabel='Galactic '+('y' if view == 'face' else 'z')+' (kpc)',
                     title=('Face-on' if view == 'face' else 'Edge-on')+' · '+
                           f"{config['records_in_frame']:,} records in frame\n"
                           f"{config['records_outside_frame']:,} outside this frame")
            bar = fig.colorbar(artist, ax=axis, shrink=.8, pad=.025)
            bar.set_label(f"Actual records / {config['pixel_width_pc']:g}-pc pixel (log scale)")
            if view == 'face':
                axis.legend(loc='upper left', fontsize=9)
        fig.suptitle(f"{report['counts']['valid_3d_rows']:,} eligible Gaia model positions · every record, no thinning", fontsize=14)
        fig.supxlabel('Native GSP-Phot distances · no weights, smoothing, fitted arms or selection correction\n'
                      'Colours show counts; model-distance and observation biases remain. Each panel has its own logarithmic scale.', fontsize=9)
        fig.savefig(output/filename, dpi=180)
        plt.close(fig)


def verify_output(output):
    """Independent integer-map and cross-resolution checks, without a rescan."""
    report = json.loads((output/'report.json').read_text())
    inputs = json.loads((output/'inputs.json').read_text())
    expected = inputs['expected_summary']
    assert report['status'] == 'complete'
    assert digest(output/'inputs.json') == report['input_manifest_sha256']
    assert digest(output/'importer-generation.json') == inputs['importer_generation_sha256']
    assert report['native_files_rehashed'] == len(inputs['files'])
    assert report['counts'] == {key: expected[key] for key in COUNTERS}
    maps = np.load(output/'count-maps.npz')
    population = report['counts']['valid_3d_rows']
    for key, config in report['views'].items():
        values = maps[key]
        assert values.shape == tuple(config['shape']) and values.dtype == np.int64
        assert np.all(values >= 0)
        assert int(values.sum()) == config['records_in_frame']
        assert config['records_in_frame']+config['records_outside_frame'] == population
        if key.startswith('full'):
            assert int(values.sum()) == population and config['records_outside_frame'] == 0
    # Fine 50-pc central maps must aggregate to the identical central pixels of
    # the independently accumulated 200-pc full maps, with no change of subset.
    for view in ['face', 'edge']:
        full, fine = [report['views'][level+'_'+view] for level in ['full', 'detail']]
        factor = int(round(full['pixel_width_pc']/fine['pixel_width_pc']))
        nx, ny = maps['detail_'+view].shape
        assert nx % factor == ny % factor == 0
        coarse = maps['detail_'+view].reshape(nx//factor, factor, ny//factor, factor).sum(axis=(1, 3))
        left = int(round((fine['extent_kpc'][0]-full['extent_kpc'][0])*1000/full['pixel_width_pc']))
        bottom = int(round((fine['extent_kpc'][2]-full['extent_kpc'][2])*1000/full['pixel_width_pc']))
        np.testing.assert_array_equal(coarse, maps['full_'+view][left:left+nx//factor, bottom:bottom+ny//factor])
    for name, checksum in report['protected_inputs_unchanged'].items():
        assert digest(ROOT/name) == checksum
    assert json.loads((ROOT/'data/processed/catalogue_sources.json').read_text())['active_app_default'] == 'legacy'
    assert shutil.disk_usage(output).free >= 10*2**30
    artifacts = ['count-maps.npz', 'all-eligible-face-edge.png', 'central-face-edge.png', 'report.json']
    result = {'status': 'verified', 'eligible_sources': population,
              'every_source_counted_once_in_each_full_frame': True,
              'central_fine_maps_rebin_exactly_to_full_maps': True,
              'current_default_and_original_inputs_unchanged': True,
              'free_gib': shutil.disk_usage(output).free/2**30,
              'artifacts_sha256': {name: digest(output/name) for name in artifacts}}
    save(output/'verification.json', result)
    print(json.dumps(result, indent=2), flush=True)


def main():
    if not __debug__:
        raise RuntimeError('Run without Python -O; verification assertions are required')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, default=ROOT/'data/processed/candidates/galaxy-preview/archive-centre-v2')
    parser.add_argument('--archive', type=Path, default=ROOT/'data/raw/candidates/gaia-archive-v1')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--plot-only', action='store_true')
    parser.add_argument('--verify-only', action='store_true')
    args = parser.parse_args()
    if args.verify_only:
        verify_output(args.output)
        return
    if args.plot_only:
        guard(args.output)
        plot(args.output)
        return
    args.output.mkdir(parents=True, exist_ok=False)
    guard(args.output)  # 20 GiB working reserve, stricter than the user's floor.
    started = time.monotonic()
    protected = {p: digest(ROOT/p) for p in PROTECTED}
    pointer = json.loads((args.cache/'latest.json').read_text())
    snapshot = args.cache/pointer['snapshot']
    assert digest(snapshot) == pointer['sha256']
    shutil.copy2(snapshot, args.output/'importer-generation.json')
    state = json.loads(snapshot.read_text())['state']
    summary = state['summary']
    assert summary.get('quality_filter') is None, 'This render requires the unfiltered base parent'
    assert not summary['incomplete_footprint']
    assert len(state['processed']) == summary['inventory_regions'] == len(state['evidence'])
    assert set(state['processed']) == set(state['evidence'])
    lookup = {}
    for path in args.archive.glob('worker-*/retained/*.parquet'):
        assert path.name not in lookup, 'Ambiguous native file name'
        lookup[path.name] = path
    groups = {}
    pinned = []
    for region, proofs in sorted(state['evidence'].items()):
        products = {'source': [], 'ap': []}
        for original in proofs:
            info = dict(original)
            assert info['status'] == 'verified' and info['all_native_rows_retained']
            kind = info['entry']['product']
            assert kind in products and info['entry']['region'] == region
            assert info['entry']['url'].startswith('https://cdn.gea.esac.esa.int/Gaia/gdr4/')
            info['path'] = str(lookup[info['file']].resolve())
            products[kind].append(info)
            pinned.append(info)
        groups[region] = products
    for kind in ['source', 'ap']:
        spans = sorted((p['id_min'], p['id_max']) for p in pinned if p['entry']['product'] == kind)
        assert all(a[1] < b[0] for a, b in zip(spans, spans[1:])), 'Overlapping native identities'
        assert sum(p['rows'] for p in pinned if p['entry']['product'] == kind) == summary[kind+'_rows']
    save(args.output/'inputs.json', {'pinned_utc': now(), 'expected_summary': summary,
        'importer_generation_sha256': pointer['sha256'], 'files': pinned,
        'input_bytes': sum(p['bytes'] for p in pinned)})
    # Full frames cover the *entire* verified parent's maximum GC radius.
    full_extent = max(10., np.ceil(summary['farthest_from_centre_pc']/10000.)*10.)
    views = {}
    for level, limit, pixel_pc in [('full', full_extent, 200.), ('detail', 30., 50.)]:
        n = int(round(2*limit*1000/pixel_pc))
        for view, axis in [('face', 1), ('edge', 2)]:
            views[level+'_'+view] = {'axis': axis, 'extent_kpc': [-limit, limit, -limit, limit],
                                    'shape': [n, n], 'pixel_width_pc': pixel_pc}
    maps = {key: np.zeros(v['shape'], dtype=np.int64) for key, v in views.items()}
    rotation = SkyCoord(x=[1, 0, 0]*u.pc, y=[0, 1, 0]*u.pc, z=[0, 0, 1]*u.pc,
        representation_type='cartesian', frame='icrs').galactic.cartesian.xyz.to_value(u.pc)
    totals = Counter()
    source_cells = np.zeros(192, dtype=np.int64)
    radial = np.zeros(len(RADII_PC)-1, dtype=np.int64)
    moments, moments2 = np.zeros(3), np.zeros(3)
    metrics = Counter()
    maximum_error = 0.
    bytes_done = 0
    records_by_region = []
    for index, (region, products) in enumerate(groups.items(), 1):
        guard(args.output)
        ap = read_group(products['ap'], AP) if products['ap'] else None
        if not products['source']:
            selected = np.array([], dtype=np.int64)
            counts = Counter(ap_rows=len(ap), ap_only_rows=len(ap)) if ap is not None else Counter()
        else:
            src = read_group(products['source'], SOURCE)
            ids = array(src, 'source_id')
            assert np.all(ids >= 0) and np.all(ids >> 55 < 192)
            source_cells += np.bincount(ids >> 55, minlength=192)
            selected, counts = eligible_rows(src, ap)
            ra, dec, distances = [array(src, n) for n in ['ra', 'dec', 'distance_gspphot']]
            checked_coordinate = False
            for start in range(0, len(selected), 262144):
                guard(args.output)
                rows = selected[start:start+262144]
                a, b = np.deg2rad(ra[rows]), np.deg2rad(dec[rows])
                d = distances[rows].astype(np.float64)/1000.
                unit = np.array([np.cos(b)*np.cos(a), np.cos(b)*np.sin(a), np.sin(b)])
                xyz = (rotation @ unit)*d
                xyz[0] -= 8.2
                assert np.all(np.isfinite(xyz))
                radius_pc = np.linalg.norm(xyz, axis=0)*1000
                radial += np.bincount(np.searchsorted(RADII_PC, radius_pc, side='right')-1, minlength=len(radial))
                moments += xyz.sum(axis=1)
                moments2 += (xyz*xyz).sum(axis=1)
                metrics['sun_within_5_kpc'] += int((d < 5).sum())
                metrics['abs_z_below_1_kpc'] += int((abs(xyz[2]) < 1).sum())
                metrics['gc_within_2_kpc'] += int((radius_pc < 2000).sum())
                for key, config in views.items():
                    maps[key] += bin_points(xyz[0], xyz[config['axis']], config['extent_kpc'], config['shape'])
                if not checked_coordinate:
                    chosen = np.linspace(0, len(rows)-1, min(8, len(rows)), dtype=int)
                    reference = SkyCoord(ra=ra[rows[chosen]]*u.deg, dec=dec[rows[chosen]]*u.deg,
                        distance=d[chosen]*u.kpc).galactic.cartesian.xyz.to_value(u.kpc)
                    reference[0] -= 8.2
                    error = float(np.max(abs(reference-xyz[:, chosen])))
                    assert error < 1e-10
                    maximum_error = max(maximum_error, error)
                    checked_coordinate = True
            del src
        totals.update(counts)
        records_by_region.append({'region': region, **dict(counts)})
        bytes_done += sum(p['bytes'] for p in products['source']+products['ap'])
        if index % 20 == 0 or index == len(groups):
            elapsed = time.monotonic()-started
            progress = {'utc': now(), 'regions_done': index, 'regions': len(groups),
                'source_rows_scanned': totals['source_rows'], 'eligible_rows_rendered': totals['valid_3d_rows'],
                'input_bytes_verified': bytes_done, 'elapsed_seconds': round(elapsed, 1),
                'eta_seconds': round(elapsed/index*(len(groups)-index), 1),
                'physical_free_gib': shutil.disk_usage(args.output).free/2**30}
            save(args.output/'progress.json', progress)
            print(json.dumps(progress), flush=True)
        del ap
    for key in COUNTERS:
        assert totals[key] == summary[key], (key, totals[key], summary[key])
    assert totals['source_rows'] == sum(totals[k] for k in ['not_star_candidate', 'held_no_ap',
        'held_no_distance', 'held_direction', 'held_interval', 'valid_3d_rows'])
    np.testing.assert_array_equal(source_cells, summary['sky_cells'])
    np.testing.assert_array_equal(radial, summary['galactocentric_band_parent_rows'])
    n = totals['valid_3d_rows']
    for key, config in views.items():
        config['records_in_frame'] = int(maps[key].sum())
        config['records_outside_frame'] = n-config['records_in_frame']
        if key.startswith('full'):
            assert config['records_in_frame'] == n, 'A full-extent frame lost records'
    assert {p: digest(ROOT/p) for p in PROTECTED} == protected
    assert json.loads((ROOT/'data/processed/catalogue_sources.json').read_text())['active_app_default'] == 'legacy'
    mean = moments/n
    variance = moments2/n-mean**2
    report = {'format': 'starmaps.full-unthinned-gaia-render.v1', 'status': 'complete',
        'completed_utc': now(), 'counts': {k: totals[k] for k in COUNTERS}, 'views': views,
        'metrics': {**dict(metrics), 'fraction_within_5_kpc_of_sun': metrics['sun_within_5_kpc']/n,
                    'fraction_abs_z_below_1_kpc': metrics['abs_z_below_1_kpc']/n,
                    'centroid_gc_kpc': mean.tolist(),
                    'vertical_to_inplane_rms_ratio': float(np.sqrt(variance[2]/variance[:2].mean()))},
        'regions': records_by_region, 'input_manifest_sha256': digest(args.output/'inputs.json'),
        'native_files_rehashed': len(pinned), 'matched_importer_counters': True,
        'matched_source_sky_counts_and_gc_radial_counts': True,
        'full_frame_record_accounting': 'Every eligible record contributes exactly once in each full frame; no spatial selection, draw limit or weights.',
        'max_independent_coordinate_error_kpc': maximum_error,
        'protected_inputs_unchanged': protected, 'current_default': 'legacy',
        'elapsed_seconds': time.monotonic()-started, 'free_gib': shutil.disk_usage(args.output).free/2**30,
        'method': 'Exact native Gaia source/AP ID join; stellar probability>=0.9, finite ICRS direction, identical positive model distance and positive ordered model percentiles, native epoch 2017.5. No additional quality, radius, height, rank or tracer cuts. Orthographic integer count maps; no smoothing or synthetic coordinates.',
        'limits': 'This is the observed Gaia/model-distance distribution, not an extinction-corrected physical Galaxy census. Native model errors and missing observations remain.'}
    guard(args.output)
    np.savez_compressed(args.output/'count-maps.npz', **maps)
    save(args.output/'report.json', report)
    plot(args.output)
    verify_output(args.output)
    print(json.dumps({'status': 'complete', 'counts': report['counts'], 'views': views,
                      'metrics': report['metrics'], 'elapsed_seconds': report['elapsed_seconds']}, indent=2), flush=True)


if __name__ == '__main__':
    main()
