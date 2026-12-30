#!/usr/bin/env python3
"""Verify every Rust-cache record against normalized measurements and Astropy."""

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))


def verify(normalized, imported):
    import astropy.units as u
    from astropy.coordinates import SkyCoord, Distance
    import numpy as np
    import pyarrow.ipc as ipc
    import pyarrow.parquet as pq
    from starmaps.catalog_download import DEFAULT_CURRENT_CATALOG
    from starmaps.hipparcos_download import file_sha256

    manifest_path = normalized / 'manifest.json'
    manifest = json.loads(manifest_path.read_text())
    if manifest.get('schema_version') == 2:
        from starmaps.gaia_import_verification import verify_gaia
        return verify_gaia(normalized, imported)
    rust = json.loads((imported / 'verification.json').read_text())
    if rust['source_manifest_sha256'] != file_sha256(manifest_path):
        raise ValueError('Rust cache references a different normalized manifest')
    if file_sha256(imported / 'stars.arrow') != rust['cache_sha256']:
        raise ValueError('Rust cache checksum mismatch')
    tables = {}
    for name, info in manifest['tables'].items():
        if Path(info['file']).name != info['file'] or file_sha256(normalized / info['file']) != info['sha256']:
            raise ValueError(f'Normalized checksum/path mismatch: {name}')
        tables[name] = pq.read_table(normalized / info['file'])
    with ipc.open_file(imported / 'stars.arrow') as reader:
        cache = reader.read_all()
    if cache.schema.metadata.get(b'frame') != b'ICRS' or cache.schema.metadata.get(b'reference_epoch_jyear') != b'1991.25':
        raise ValueError('Rust cache frame/epoch mismatch')
    raw = tables['source_measurements'].to_pydict()
    order = np.argsort(np.asarray(raw['HIP'], dtype=np.uint64))
    def native(name):
        return [raw[name][int(i)] for i in order]
    def require_equal(actual, expected, label):
        if actual != expected:
            raise ValueError(f'Cross-language mismatch: {label}')
    require_equal(cache['source_key'].to_pylist(), native('source_key'), 'source keys')
    require_equal(cache['source_numeric_id'].to_pylist(), native('HIP'), 'exact numeric IDs')
    require_equal(cache['v_mag'].to_pylist(), native('Vmag'), 'V magnitude values and null masks')
    scope_by_key = {row['source_key']: row['scope'] for row in tables['photometry'].to_pylist() if row['band'] == 'JohnsonV'}
    require_equal(cache['v_scope'].to_pylist(), [scope_by_key[key] for key in native('source_key')], 'combined/component scope')
    ra, dec = native('RAdeg'), native('DEdeg')
    direction_known = np.array([a is not None and b is not None for a, b in zip(ra, dec)])
    expected_direction = np.full((len(order), 3), np.nan)
    expected_direction[direction_known] = SkyCoord(
        ra=np.asarray(ra, dtype=float)[direction_known] * u.deg,
        dec=np.asarray(dec, dtype=float)[direction_known] * u.deg, frame='icrs').cartesian.xyz.value.T
    directions = np.column_stack([cache[f'direction_{axis}'].to_numpy() for axis in 'xyz'])
    if not np.array_equal(np.isnan(directions), np.isnan(expected_direction)):
        raise ValueError('Rust direction null masks differ from native coordinate availability')
    direction_error = float(np.nanmax(np.abs(directions - expected_direction)))
    if direction_error > 2e-14:
        raise ValueError(f'Rust/Astropy direction mismatch: {direction_error}')
    distances = {row['source_key']: row['distance_pc'] for row in tables['distances'].to_pylist()}
    expected_distance = np.asarray([distances[key] for key in native('source_key')], dtype=float)
    distance = cache['distance_pc'].to_numpy()
    np.testing.assert_allclose(distance, expected_distance, rtol=2e-14, atol=1e-12, equal_nan=True)
    expected_positions = expected_direction * expected_distance[:, None]
    positions = np.column_stack([cache[f'position_{axis}_pc'].to_numpy() for axis in 'xyz'])
    np.testing.assert_allclose(positions, expected_positions, rtol=2e-13, atol=2e-10, equal_nan=True)
    expected_absolute = np.full(len(order), np.nan)
    apparent = np.asarray(native('Vmag'), dtype=float)
    good = np.isfinite(expected_distance) & np.isfinite(apparent)
    expected_absolute[good] = apparent[good] - Distance(expected_distance[good], unit=u.pc).distmod.value
    np.testing.assert_allclose(cache['absolute_v_mag'].to_numpy(), expected_absolute, rtol=2e-13, atol=2e-12, equal_nan=True)
    sky = direction_known & np.isfinite(apparent)
    external = sky & np.isfinite(expected_distance)
    require_equal(cache['sky_eligible'].to_pylist(), sky.tolist(), 'sky eligibility')
    require_equal(cache['external_eligible'].to_pylist(), external.tolist(), 'external eligibility')
    require_equal(len(order), 118218, 'complete source record count')
    current_checksum = file_sha256(DEFAULT_CURRENT_CATALOG)
    if current_checksum != manifest['current_catalogue_sha256']:
        raise ValueError('Current app catalogue checksum changed since normalization')
    return {'status': 'verified_cross_language_candidate_only', 'rows_compared': len(order),
        'sky_eligible_rows': int(sky.sum()), 'external_eligible_rows': int(external.sum()),
        'source_v_le_6_5_rows_with_directions': int((sky & (apparent <= 6.5)).sum()),
        'max_direction_component_error': direction_error,
        'max_position_component_error_pc': float(np.nanmax(np.abs(positions - expected_positions))),
        'all_ids_magnitudes_nulls_scopes_and_eligibility': 'passed',
        'source_manifest_sha256': file_sha256(manifest_path), 'rust_cache_sha256': rust['cache_sha256'],
        'current_catalogue_sha256': current_checksum, 'runtime_catalog_changed': False,
        'limitations': ['Native J1991.25 directions, not an epoch-propagated current sky.',
                        'Distance policy is SNR-screened inverse parallax, not scientific posterior validation.',
                        'Importer/cache only; existing app remains on its original catalogue.']}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--normalized', type=Path, required=True)
    parser.add_argument('--imported', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.output.exists():
            raise FileExistsError('Verification output already exists')
        result = verify(args.normalized, args.imported)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open('x') as stream:
            json.dump(result, stream, indent=2)
            stream.write('\n')
    except (ImportError, ValueError, OSError, KeyError, AssertionError) as error:
        print(f'Rust verification failed: {error}', file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
