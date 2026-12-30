#!/usr/bin/env python3
"""Independent selected-Parquet unit/coverage/geometry audit after snapshot verification."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src'))
import numpy as np
import pyarrow.parquet as pq
from astropy.coordinates import SkyCoord
from astropy import units as u
from starmaps.hipparcos_download import file_sha256


def audit(snapshot):
    snapshot = Path(snapshot).resolve()
    manifest = json.loads((snapshot/'manifest.json').read_text())
    assert manifest['format'] == 'starmaps.starhorse-apogee-snapshot'
    assert manifest['phase'] == 'verified_bounded_sample'
    assert manifest['grid']['frame'] == 'Galactic'
    assert manifest['grid']['longitude_bins'] == 24 and manifest['grid']['sin_latitude_bins'] == 8
    selection_path = snapshot/'selection.json'
    assert file_sha256(selection_path) == manifest['files']['selection.json']['sha256']
    selection = json.loads(selection_path.read_text())
    selected = {r['recno']: r for r in selection['records']}
    assert len(selected) == len(selection['records']) == manifest['completed_rows']
    seen = set(); apogee = set(); gaia = []; longitudes = []; latitudes = []; distances = []
    populations = {(r['cell'], r['shell']): r for r in selection['populated_strata']}
    counts = Counter(); flags = Counter(); ordered = 0; distant_examples = []
    for part in manifest['partitions']:
        path = snapshot/(part['name']+'.parquet'); receipt = manifest['files'][path.name]
        assert path.stat().st_size == receipt['bytes'] and file_sha256(path) == receipt['sha256']
        table = pq.read_table(path)
        assert table.schema.metadata[b'frame'] == b'Galactic'
        assert table.schema.field('GaiaEDR3').type.bit_width == 64
        for field in ['GLON', 'GLAT', 'Dist05', 'Dist16', 'Dist50', 'Dist84', 'Dist95']:
            assert table.schema.field(field).metadata[b'unit'] == (b'deg' if field in ('GLON', 'GLAT') else b'kpc')
        for r in table.to_pylist():
            key = r['recno']; assert key in selected and key not in seen; seen.add(key)
            index = selected[key]
            for name in ['APOGEE', 'GaiaEDR3', 'GLON', 'GLAT', 'Dist50']:
                assert r[name] == index[name]
            l, b, d = r['GLON'], r['GLAT'], r['Dist50']
            cell, shell = -1, 9
            if l is not None and b is not None and np.isfinite(l) and np.isfinite(b) and 0 <= l <= 360 and abs(b) <= 90:
                cell = min(7, int((np.sin(np.deg2rad(b))+1)*4))*24+int((l % 360)/15)
            if d is not None and np.isfinite(d) and d > 0:
                shell = sum(d >= edge for edge in [0, .3, 1, 3, 6, 10, 16, 25, 50])-1
            assert (cell, shell) == (index['cell'], index['shell'])
            population = populations[(cell, shell)]
            assert index['population_weight'] == population['population_rows']/population['sample_rows']
            assert index['inclusion_probability'] == population['sample_rows']/population['population_rows']
            counts[(cell, shell)] += 1
            bounds = [r['Dist'+q] for q in ['05', '16', '50', '84', '95']]
            ordered += int(all(v is not None and np.isfinite(v) and v > 0 for v in bounds)
                           and all(a <= b for a,b in zip(bounds, bounds[1:])))
            apogee.add(r['APOGEE']); gaia.append(r['GaiaEDR3'])
            flags['' if r['OutputFlag'] is None else r['OutputFlag']] += 1
            if d is not None and np.isfinite(d) and d > 100:
                distant_examples.append({'apogee_id': r['APOGEE'], 'gaia_edr3_id': str(r['GaiaEDR3']),
                    'distance_kpc': d, 'percentiles_05_16_50_84_95_kpc': bounds, 'output_flags': r['OutputFlag']})
            if cell >= 0 and shell < 9:
                longitudes.append(l); latitudes.append(b); distances.append(d)
    assert seen == selected.keys()
    assert set(counts) == populations.keys()
    assert sum(r['population_rows'] for r in populations.values()) == manifest['expected_parent_rows']
    for key, n in counts.items():
        assert n == min(manifest['quota_per_stratum'], populations[key]['population_rows'])
    sky = SkyCoord(l=np.array(longitudes)*u.deg, b=np.array(latitudes)*u.deg,
                   distance=np.array(distances)*u.kpc, frame='galactic')
    expected_pc = np.array(distances)*1000
    norm_pc = sky.icrs.cartesian.norm().to_value(u.pc)
    np.testing.assert_allclose(norm_pc, expected_pc, rtol=5e-15, atol=1e-10)
    angular_error = sky.icrs.galactic.separation(sky).deg
    assert max(angular_error, default=0) < 1e-10
    return {'status': 'verified_independent_native_units_membership_weights_and_geometry',
        'snapshot': str(snapshot), 'parent_rows': manifest['expected_parent_rows'], 'sample_rows': len(seen),
        'distinct_apogee_ids': len(apogee), 'positive_gaia_edr3_ids': sum(g is not None and g > 0 for g in gaia),
        'distinct_positive_gaia_edr3_ids': len({g for g in gaia if g is not None and g > 0}),
        'sky_cells': len({k[0] for k in populations if k[0] >= 0}),
        'distance_ranges': len({k[1] for k in populations if k[1] < 9}), 'populated_pairs': len(populations),
        'native_distance_median_range_kpc': [min(distances), max(distances)] if distances else None,
        'five_ordered_positive_finite_distance_percentiles': ordered,
        'held_interval_rows': len(seen)-ordered, 'native_output_flag_counts': dict(flags),
        'records_with_native_output_flags': sum(n for flag,n in flags.items() if flag.strip()),
        'records_with_native_BAD_output_flags': sum(n for flag,n in flags.items() if 'BAD' in flag),
        'model_medians_beyond_100_kpc': len(distant_examples),
        'largest_model_distance_examples': sorted(distant_examples, key=lambda r:r['distance_kpc'], reverse=True)[:5],
        'max_astropy_kpc_to_pc_norm_error_pc': float(max(abs(norm_pc-expected_pc), default=0)),
        'max_astropy_galactic_icrs_roundtrip_separation_deg': float(max(angular_error, default=0)),
        'parent_and_selected_cells_per_distance_range': [
            {'shell': band, 'parent_rows': sum(v['population_rows'] for (c,b),v in populations.items() if b == band),
             'sample_rows': sum(n for (c,b),n in counts.items() if b == band),
             'populated_cells': sum(b == band for c,b in populations)} for band in range(10)],
        'scope': 'Coordinate/unit fidelity of native model estimates; no physical-distance approval, DR4 crossmatch or viewer activation'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__); parser.add_argument('--snapshot', type=Path, required=True)
    result = audit(parser.parse_args().snapshot)
    output = ROOT/'data/processed/starhorse_apogee_verification'; output.mkdir(parents=True, exist_ok=True)
    (output/'native-audit.json').write_text(json.dumps(result, indent=2)+'\n')
    print(json.dumps(result, indent=2))
