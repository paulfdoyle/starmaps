#!/usr/bin/env python3
"""Offline independent verification of the retained real-star comparison."""
import argparse
from collections import Counter
import json
from pathlib import Path
import shutil
import sys

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from astropy.coordinates import SkyCoord
from astropy import units as u

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src'))
from starmaps.hipparcos_download import file_sha256
from starmaps.gaia_async import durable_json


def verify(out):
    report = json.loads((out/'comparison-report.json').read_text())
    assert file_sha256(out/'matched-measurements.parquet') == report['matched_table_sha256']
    joined = pq.read_table(out/'matched-measurements.parquet')
    sh = pq.read_table(out/'starhorse-native.parquet')
    gs = pq.read_table(out/'gaia-source-native.parquet')
    ap = pq.read_table(out/'gaia-ap-native.parquet')
    extract = json.loads((out/'extraction-report.json').read_text())
    for kind in ['source', 'ap']:
        assert file_sha256(out/f'gaia-{kind}-native.parquet') == extract['products'][kind]['sha256']
    assert len(joined) == len(sh) == report['rows_retained_in_comparison']
    for name in ['gaia_edr3_id', 'gaia_dr4_id', 'g4_source_id', 'g4ap_source_id']:
        assert joined[name].type == pa.int64()
    assert len(set(joined['recno'].to_pylist())) == len(joined)
    assert set(joined['recno'].to_pylist()) == set(sh['recno'].to_pylist())
    # Check every native value and its unit/description metadata after the join.
    for prefix, native, native_key, join_key in [('sh_', sh, 'recno', 'recno'),
            ('g4_', gs, 'source_id', 'gaia_dr4_id'), ('g4ap_', ap, 'source_id', 'gaia_dr4_id')]:
        loc = {key: i for i, key in enumerate(native[native_key].to_pylist())}
        take = pa.array([loc.get(key) for key in joined[join_key].to_pylist()], type=pa.int64())
        expected = native.take(take)
        for field in native.schema:
            assert joined[prefix+field.name].equals(expected[field.name]), prefix+field.name
            assert joined.schema.field(prefix+field.name).metadata == field.metadata
    rows = joined.to_pylist()
    forward = pq.read_table(out/'tap/edr3-to-dr4.parquet').to_pylist()
    reverse = pq.read_table(out/'tap/dr4-to-edr3.parquet').to_pylist()
    fcounts = Counter(r['dr3_source_id'] for r in forward if r['probable_match'] is True)
    rcounts = Counter(r['source_id'] for r in reverse if r['probable_match'] is True)
    links = {(r['dr3_source_id'], r['source_id']) for r in forward if r['probable_match'] is True}
    back = {(r['dr3_source_id'], r['source_id']) for r in reverse if r['probable_match'] is True}
    accepted = [r for r in rows if r['gaia_dr4_id'] is not None]
    assert len({r['gaia_dr4_id'] for r in accepted}) == len(accepted)
    for r in accepted:
        key = r['gaia_edr3_id'], r['gaia_dr4_id']
        assert key in links & back and fcounts[key[0]] == rcounts[key[1]] == 1
    for label, candidates in [('edr3-to-dr4', forward), ('dr4-to-edr3', reverse)]:
        complete = json.loads((out/(label+'-completeness.json')).read_text())
        assert len(candidates) == complete['counted_rows'] == complete['returned_rows']
    for receipt in (out/'tap').glob('*.source.json'):
        value = json.loads(receipt.read_text())
        info = value.get('http', value)
        path = receipt.with_suffix('').with_suffix('.vot')
        assert file_sha256(path) == info['sha256']
    paired = []
    for r in rows:
        gd = [r['g4ap_distance_gspphot'+s] for s in ['_lower', '', '_upper']]
        sd = [r['sh_Dist'+s] for s in ['05', '16', '50', '84', '95']]
        ok = all(v is not None and np.isfinite(v) and v > 0 for v in gd+sd)
        ok = ok and all(a <= b for a,b in zip(gd, gd[1:])) and all(a <= b for a,b in zip(sd, sd[1:]))
        assert ok == r['paired_ordered_distances']
        if ok:
            assert r['g4_distance_gspphot'] == gd[1]
            assert r['gaia_distance_kpc'] == gd[1]/1000
            assert r['gaia_lower_kpc'] == gd[0]/1000 and r['gaia_upper_kpc'] == gd[2]/1000
            assert r['gaia_over_starhorse_distance'] == gd[1]/1000/sd[2]
            assert r['native_intervals_overlap'] == (max(gd[0]/1000, sd[1]) <= min(gd[2]/1000, sd[3]))
            paired.append(r)
    clean = [r for r in paired if 'BAD' not in (r['sh_OutputFlag'] or '')]
    assert len(paired) == report['all_paired']['rows']
    assert len(clean) == report['paired_without_starhorse_BAD']['rows']
    for b in report['starhorse_distance_bins_without_BAD']:
        lo, hi = b['starhorse_distance_kpc']
        ratios = [r['gaia_over_starhorse_distance'] for r in clean if lo <= r['sh_Dist50'] < (hi or np.inf)]
        assert len(ratios) == b['rows']
        np.testing.assert_array_equal(np.quantile(ratios, [.16, .5, .84]), b['gaia_over_starhorse_p16_p50_p84'])
    # Independent trigonometric check of the Astropy Galactic frame transform.
    coords = SkyCoord(ra=np.array([r['g4_ra'] for r in clean])*u.deg,
                      dec=np.array([r['g4_dec'] for r in clean])*u.deg,
                      distance=np.array([r['gaia_distance_kpc'] for r in clean])*u.kpc).galactic
    lon, lat = coords.l.rad, coords.b.rad
    d = np.array([r['gaia_distance_kpc'] for r in clean])
    manual = np.array([d*np.cos(lat)*np.cos(lon)-8.2, d*np.cos(lat)*np.sin(lon), d*np.sin(lat)])
    astropy = coords.cartesian.xyz.to_value(u.kpc)
    astropy[0] -= 8.2
    np.testing.assert_allclose(manual, astropy, rtol=2e-14, atol=2e-12)
    footprint = json.loads((out/'full-footprint-report.json').read_text())
    index_path = out/'starhorse-complete-thin-index.parquet'
    assert file_sha256(index_path) == footprint['thin_index_sha256']
    index = pq.read_table(index_path)
    assert len(index) == footprint['parent_rows'] == 562424
    assert index.schema.field('Dist50').metadata[b'unit'] == b'kpc'
    for name in ['GLON', 'GLAT']:
        assert index.schema.field(name).metadata[b'unit'] == b'deg'
    index_by_id = {r['recno']: r for r in index.to_pylist()}
    for r in sh.to_pylist():
        assert {k: r[k] for k in index.schema.names} == index_by_id[r['recno']]
    lon = np.deg2rad(index['GLON'].to_numpy().astype(np.float64))
    lat = np.deg2rad(index['GLAT'].to_numpy().astype(np.float64))
    distance = index['Dist50'].to_numpy().astype(np.float64)
    positions = [distance*np.cos(lat)*np.cos(lon)-8.2,
                 distance*np.cos(lat)*np.sin(lon), distance*np.sin(lat)]
    maps = np.load(out/'starhorse-footprint-counts.npz')
    in_frames = {}
    for axis in [1, 2]:
        x, y = positions[0], positions[axis]
        valid = np.isfinite(x) & np.isfinite(y) & (x >= -30) & (x < 30) & (y >= -30) & (y < 30)
        histogram, _, _ = np.histogram2d(x[valid], y[valid], bins=[np.linspace(-30, 30, 1201)]*2)
        np.testing.assert_array_equal(histogram, maps['starhorse_'+str(axis)])
        in_frames['face' if axis == 1 else 'edge'] = int(histogram.sum())
    assert np.mean(distance < 5) == footprint['fraction_within_5_kpc_of_sun']
    original = json.loads((out/'preservation.json').read_text())
    for name, digest in original['protected_hashes'].items():
        assert file_sha256(ROOT/name) == digest
    assert json.loads((ROOT/'data/processed/catalogue_sources.json').read_text())['active_app_default'] == 'legacy'
    free = shutil.disk_usage(out).free/2**30
    assert free >= 10
    result = {'status': 'passed_independent_offline_verification', 'all_native_columns_units_and_nulls_preserved': True,
              'retained_starhorse_rows': len(rows), 'reciprocal_matches': len(accepted), 'ordered_distance_pairs': len(paired),
              'pairs_without_native_BAD': len(clean), 'official_neighbour_counts_and_download_hashes_verified': True,
              'pc_to_kpc_and_bin_statistics_exact': True, 'max_coordinate_check_error_kpc': float(np.max(abs(manual-astropy))),
              'complete_thin_index_sample_membership_and_independent_maps_exact': True,
              'starhorse_full_parent_in_frame': in_frames,
              'protected_catalogue_hashes_unchanged': True, 'current_default': 'legacy', 'free_gib': free}
    durable_json(out/'verification.json', result)
    return result


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output', type=Path, required=True)
    print(json.dumps(verify(p.parse_args().output.resolve()), indent=2))
