#!/usr/bin/env python3
"""Bounded, stratified diagnostic lookups; never a population completeness claim."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

import numpy as np
import pyarrow.compute as pc
import pyarrow.parquet as pq

from starmaps.catalog_download import utc_now
from starmaps.gaia_download import TAP_URL, read_result
from starmaps.hipparcos_download import file_sha256
from starmaps.tap_client import TapClient

SELECTION = '''g.source_id, g.phot_g_mean_mag, g.parallax, g.parallax_error,
g.parallax_over_error, g.astrometry_origin, g.unreliable_astrometry,
g.winning_source_id_astro, g.astrometric_params, g.ruwe, g.astrometric_gof_al,
g.astrometric_sigma5d_max, g.visibility_periods_used, g.blended, g.ecl_lat,
g.ra_error, g.dec_error, g.ra_dec_corr, g.ra_parallax_corr, g.dec_parallax_corr,
g.tentative_parallax_bias, a.duplicated_source, a.quality_flag, a.astro_pipeline'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError('Diagnostic directory already exists')
    provenance = json.loads((args.cache / 'cache.json').read_text())
    if file_sha256(args.cache / 'measurements.parquet') != provenance['parquet_sha256']:
        raise ValueError('Analysis cache checksum mismatch')
    table = pq.read_table(args.cache / 'measurements.parquet', filters=[('sample', '=', 'nearby')])
    ids = table['source_id'].to_numpy()
    origins = np.array(table['astrometry_origin'].to_pylist())
    flags = np.array(['missing' if x is None else str(x).lower() for x in table['unreliable_astrometry'].to_pylist()])
    mags = table['phot_g_mean_mag'].to_numpy()
    rng = np.random.default_rng(20261223)
    chosen, strata = [], []
    # Equal-sized groups deliberately overrepresent small populations.
    for origin in np.unique(origins):
        for flag in ('true', 'false', 'missing'):
            for bright in (True, False):
                indices = np.flatnonzero((origins == origin) & (flags == flag) & ((mags < 18) == bright))
                if not len(indices):
                    continue
                selected = rng.choice(indices, min(32, len(indices)), replace=False)
                chosen.extend(map(int, ids[selected]))
                strata.append(dict(origin=str(origin), flag=flag, g_lt_18=bright,
                                   population_rows=len(indices), selected_ids=list(map(str, ids[selected]))))
    chosen = sorted(set(chosen))
    args.output.mkdir(parents=True)
    report = {'scope': 'Stratified mechanism checks only; unweighted rates are not population estimates',
              'seed': 20261223, 'strata': strata, 'rows_requested': len(chosen), 'created_utc': utc_now(),
              'source_manifest_sha256': provenance['source_manifest_sha256'],
              'producer_sha256': file_sha256(__file__), 'batches': []}
    (args.output / 'sampling.json').write_text(json.dumps(report, indent=2) + '\n')
    lookup = {int(value): index for index, value in enumerate(ids)}

    def fetch(item):
        number, selected = item
        query = (f'SELECT {SELECTION} FROM gaiadr4.gaia_source AS g LEFT OUTER JOIN '
                 'gaiadr4.all_source_astrometry AS a ON g.source_id = a.source_id '
                 'WHERE g.source_id IN (' + ','.join(map(str, selected)) + ')')
        path = args.output / f'diagnostics-{number:03d}.vot'
        http = TapClient(TAP_URL, timeout=120, retries=3).sync(query, path, maxrec=len(selected) + 1, max_bytes=8*1024**2)
        native, fields = read_result(path)
        if native['source_id'].dtype.kind not in 'iu' or len(native) != len(selected) or set(map(int, native['source_id'])) != set(selected):
            raise ValueError('Diagnostic membership mismatch')
        for row in native:
            old = lookup[int(row['source_id'])]
            for name in set(table.column_names).intersection(native.colnames):
                left, right = table[name][old].as_py(), row[name]
                if np.ma.is_masked(right):
                    right = None
                if left != right:
                    raise ValueError(f'Live/snapshot disagreement for {name}')
        native.meta.update(query=query, fields=fields, source_http=http, purpose=report['scope'])
        typed = path.with_suffix('.ecsv')
        native.write(typed, format='ascii.ecsv')
        print(f'Diagnostic batch {number}: {len(native)} rows', flush=True)
        return {'file': path.name, 'typed': typed.name, 'query': query, 'http': http,
                'typed_sha256': file_sha256(typed), 'fields': fields}

    batches = list(enumerate(chosen[i:i+128] for i in range(0, len(chosen), 128)))
    with ThreadPoolExecutor(max_workers=2) as pool:
        for result in pool.map(fetch, batches):
            report['batches'].append(result)
            (args.output / 'sampling.json').write_text(json.dumps(report, indent=2) + '\n')
    report['status'] = 'verified_requested_diagnostic_ids_and_snapshot_values'
    (args.output / 'sampling.json').write_text(json.dumps(report, indent=2) + '\n')


if __name__ == '__main__':
    main()
