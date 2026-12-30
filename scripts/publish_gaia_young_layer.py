#!/usr/bin/env python3
"""Publish a lossless, verified native-row union for the Rust young-tracer layer."""
import argparse
import json
from pathlib import Path
import shutil
import sys

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src'))
from starmaps.gaia_async import durable_json
from starmaps.gaia_young import WORK
from starmaps.hipparcos_download import file_sha256


def publish(work, output, verification):
    output.mkdir(parents=True, exist_ok=True)
    assert shutil.disk_usage(output).free >= 20*2**30, '20 GiB working reserve'
    assert sum(p.stat().st_size for p in output.rglob('*') if p.is_file()) < 2**30
    source = work/'sample-v1/manifest.json'
    manifest = json.loads(source.read_text())
    proof = json.loads(verification.read_text())
    assert manifest['status'] == 'verified'
    assert proof['status'] == 'verified_native_values_exact_membership_units_coordinates_and_subset_counts'
    assert proof['sample_manifest_sha256'] == file_sha256(source)
    assert proof['all_hot_base_enrichment_native_values_match'] and proof['parent_missing'] == proof['parent_extra'] == 0
    selection = work/'sample-v1/selection.json'
    assert file_sha256(selection) == manifest['selection_sha256']
    parts = []
    counts = dict.fromkeys(manifest['profiles'], 0)
    all_ids = set()
    for item in manifest['files']:
        path = Path(item['path'])
        assert file_sha256(path) == item['sha256']
        table = pq.read_table(path)
        assert len(table) == item['rows']
        ids = table['source_id'].to_numpy()
        assert ids.dtype == np.int64 and not all_ids.intersection(map(int, ids))
        all_ids.update(map(int, ids))
        union = np.zeros(len(table), dtype=bool)
        for profile in counts:
            selected = table[profile].to_numpy()
            assert selected.dtype == bool
            counts[profile] += int(selected.sum())
            union |= selected
        if union.any():
            parts.append(table.filter(pa.array(union)))
    assert len(all_ids) == manifest['rows'] and counts == manifest['profiles'] == proof['profiles']
    result = pa.concat_tables(parts).combine_chunks()
    result = result.take(pc.sort_indices(result, sort_keys=[('source_id', 'ascending')]))
    assert len(np.unique(result['source_id'].to_numpy())) == len(result)
    # Keep every selected native/derived column, type and field metadata.
    result = result.replace_schema_metadata({**(result.schema.metadata or {}),
        b'layer': b'Gaia DR4 nearby young-tracer candidates',
        b'selection_manifest_sha256': file_sha256(source).encode(),
        b'scope': b'Complete union of declared candidate profiles; not volume complete or confirmed individual ages'})
    temp = output/'stars.parquet.part'
    retained = sum(p.stat().st_size for p in output.rglob('*') if p.is_file())
    assert retained+result.nbytes*2 < 2**30, '1 GiB publication workspace cap'
    assert shutil.disk_usage(output).free-result.nbytes*2 >= 20*2**30
    pq.write_table(result, temp, compression='zstd')
    assert result.equals(pq.read_table(temp), check_metadata=True)
    temp.replace(output/'stars.parquet')
    durable_json(output/'selection.json', json.loads(selection.read_text()))
    durable_json(output/'native-verification.json', proof)
    published = {'format': 'starmaps.gaia-young-layer.v1', 'status': 'verified', 'catalogue': 'gaia-dr4',
        'epoch': 'J2017.5 TCB', 'frame': 'ICRS', 'distance_unit': 'pc', 'source_id_type': 'int64',
        'distance_method': 'native GSP-Phot posterior median and 16th/84th percentiles',
        'full_ap_hot_rows': proof['full_ap_hot_rows'], 'enriched_parent_rows': manifest['rows'],
        'parent_sky_only_rows': manifest['sky_only_or_missing_model_distance_rows'],
        'rows': len(result), 'profiles': counts, 'columns_preserved': len(result.column_names),
        'file': 'stars.parquet', 'bytes': (output/'stars.parquet').stat().st_size,
        'sha256': file_sha256(output/'stars.parquet'),
        'selection_file': 'selection.json', 'selection_sha256': file_sha256(output/'selection.json'),
        'parent_manifest': str(source.resolve()), 'parent_manifest_sha256': file_sha256(source),
        'native_verification': str((output/'native-verification.json').resolve()),
        'native_verification_sha256': file_sha256(output/'native-verification.json'),
        'retention': f'All {len(result.column_names)} selected columns retained; unselected and sky-only parent rows remain in the native DB.',
        'interpretation': 'Reproducible candidate selection, not confirmed youth, arm membership or a survey completeness correction.'}
    durable_json(output/'manifest.json', published)
    assert shutil.disk_usage(output).free >= 10*2**30
    print(json.dumps(published, indent=2))
    return published


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--work', type=Path, default=WORK)
    p.add_argument('--output', type=Path, default=ROOT/'data/processed/candidates/gaia-young-layer/v1')
    p.add_argument('--verification', type=Path, default=ROOT/'data/processed/gaia-young-verification/layer-20261225/report.json')
    a = p.parse_args()
    publish(a.work.resolve(), a.output.resolve(), a.verification.resolve())
