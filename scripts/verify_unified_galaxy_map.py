#!/usr/bin/env python3
"""Build an isolated 200,000-object, overlapping-source fixture; no GUI/app install.

.venv/bin/python scripts/verify_unified_galaxy_map.py
Then run the headless Rust probe against the printed cache path. The fixture is
explicitly synthetic and is never the application's default catalogue cache.
"""
import argparse
import json
from pathlib import Path
import time

import numpy as np
import pyarrow as pa
import pyarrow.ipc as ipc

import build_unified_galaxy_map as builder


def build(root, count=200_000):
    root.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(20261227)
    xyz = rng.normal(0, 60, (count, 3))
    xyz[:count//3] = rng.normal([18, 12, 4], [2, 4, 1], (count//3, 3))
    xyz[0] = [.56, .11, .51]
    distance = np.linalg.norm(xyz, axis=1)
    ra = np.degrees(np.arctan2(xyz[:, 1], xyz[:, 0])) % 360
    dec = np.degrees(np.arcsin(xyz[:, 2]/distance))
    collections = []
    n_h, n_n = count//5, count//2
    for source, n in [('hecate', n_h), ('ned', n_n), ('glade', count), ('sga', n_h)]:
        schema = pa.schema([('native_id', pa.string()), ('native_name', pa.string()), ('native_aliases', pa.string()),
            ('ra_deg', pa.float64()), ('dec_deg', pa.float64()), ('distance_mpc', pa.float64()),
            ('error_mpc', pa.float64()), ('flags', pa.uint16()), ('method', pa.uint8()),
            ('native_method', pa.string()), ('kind', pa.uint8()), ('native_type', pa.string())])
        path = root / f'{source}.arrow'
        with ipc.new_file(str(path), schema, options=ipc.IpcWriteOptions(compression='zstd')) as writer:
            for start in range(0, n, 32768):
                rows = []
                for i in range(start, min(start+32768, n)):
                    native = str(i+1) if source in ['hecate', 'sga'] else f'NED fixture {i}' if source == 'ned' else str(i)
                    name = f'NED fixture {i}' if source == 'glade' and i < n_n else ''
                    alias = f'PGC {i+1}|NED fixture {i}' if source in ['hecate', 'sga'] else f'PGC {i+1}' if source == 'glade' and i < n_h else ''
                    rows.append(dict(native_id=native, native_name=name, native_aliases=alias,
                        ra_deg=float(ra[i]), dec_deg=float(dec[i]), distance_mpc=None if source == 'sga' else float(distance[i]),
                        error_mpc=float(distance[i]*.05), flags=1 if source == 'sga' else 3,
                        method=0 if source in ['hecate', 'sga'] else 2 if source == 'ned' or i%3 else 3,
                        native_method='N' if source == 'hecate' else 'Redshift', kind=0, native_type='G'))
                writer.write_table(pa.Table.from_pylist(rows, schema=schema))
        collections.append(dict(source=source, records=n, galaxy_records=n,
            parts=[dict(path=str(path.resolve()), sha256=builder.digest(path), bytes=path.stat().st_size, rows=n)]))
    index = root / 'sources.json'
    index.write_text(json.dumps(dict(collections=collections)))
    atlas = root / 'named-fixture.json'
    atlas.write_text(json.dumps(dict(galaxies=[dict(pgc=1, display_name='Synthetic nearby test galaxy',
        ra_deg=float(ra[0]), dec_deg=float(dec[0]), semi_major_arcmin=80., semi_minor_arcmin=25., details=dict(aliases=['fixture']))])))
    started = time.monotonic()
    m = builder.publish(index, root/'cache', hecate=root/'absent-native-csv', atlas=atlas)
    assert m['totals'][7] == count, m['totals']
    assert m['nearest_counts'][7] == 1000
    report = dict(scope='Synthetic overlapping-source 200k population; not astronomical observations or native frame FPS',
        source_records=sum(s['records'] for s in collections), linked_objects=count,
        preparation_seconds=time.monotonic()-started, manifest=m, cache=str((root/'cache').resolve()))
    (root/'preparation-report.json').write_text(json.dumps(report, indent=2))
    print(json.dumps({k:v for k,v in report.items() if k != 'manifest'}, indent=2))
    return report


def reference(cache, report_path):
    pointer = json.loads((cache/'index.json').read_text())
    points = np.memmap(Path(pointer['path'])/'leaves.bin', dtype=builder.RECORD, mode='r')
    count = 0
    for start in range(0, len(points), 500_000):
        rows = points[start:start+500_000]
        xyz = rows['xyz'].astype(float)
        xyz -= np.array([-0.054875657712591654, -0.8734370519556157, -0.48383507361671546]) * .0082
        count += int((((xyz*xyz).sum(axis=1) <= 200**2) & ((rows['masks'] & (1 << 7)) != 0)).sum())
    report = json.loads(report_path.read_text())
    assert pointer['generation'] == report['generation']
    assert count == report['local_200_mpc_count'], (count, report['local_200_mpc_count'])
    report['independent_streamed_reference_200_mpc'] = count
    report_path.write_text(json.dumps(report, indent=2)+'\n')
    print(f'Independent 200 Mpc count matches the spatial query: {count:,}')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output', type=Path, default=builder.ROOT/'datasets/performance/unified-galaxies')
    p.add_argument('--with-arrival', action='store_true', help='Also publish a separate valid 200,001-object arrival generation')
    p.add_argument('--reference-cache', type=Path, help='Instead check a probe report against a streamed scan of an existing cache')
    p.add_argument('--query-report', type=Path, default=builder.ROOT/'datasets/performance/unified-galaxies/actual-query-report.json')
    args = p.parse_args()
    if args.reference_cache:
        reference(args.reference_cache, args.query_report)
    else:
        build(args.output)
        if args.with_arrival:
            build(args.output/'arrival', 200_001)
