#!/usr/bin/env python3
"""Retrieve missing diagnostics for a frozen, precise nearby candidate ID set."""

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
from astropy.table import Table
import astropy.units as u

from starmaps.catalog_download import assert_table_roundtrip, utc_now
from starmaps.gaia_download import TAP_URL, read_result
from starmaps.hipparcos_download import file_sha256
from starmaps.tap_client import TapClient

EXTRA_FIELDS = ['ra_error', 'dec_error', 'ra_dec_corr', 'ra_parallax_corr',
                'dec_parallax_corr', 'astrometric_gof_al', 'tentative_parallax_bias',
                'visibility_periods_used', 'astrometric_sigma5d_max', 'blended']
BASE_FIELDS = ['source_id', 'ra', 'dec', 'ref_epoch', 'parallax', 'parallax_error',
               'parallax_over_error', 'unreliable_astrometry', 'astrometry_origin',
               'astrometric_params', 'ruwe', 'winning_source_id_astro', 'phot_g_mean_mag']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    provenance = json.loads((args.cache / 'cache.json').read_text())
    if file_sha256(args.cache / 'measurements.parquet') != provenance['parquet_sha256']:
        raise ValueError('Analysis cache checksum mismatch')
    table = pq.read_table(args.cache / 'measurements.parquet', filters=[('sample', '=', 'nearby')])
    arr = lambda name: table[name].to_numpy()
    mask = (pc.fill_null(pc.invert(table['unreliable_astrometry']), False).to_numpy()
            & pc.equal(table['astrometry_origin'], 'all_source_astrometry').to_numpy()
            & (arr('astrometric_params') == 95) & (arr('parallax_over_error') >= 100)
            & (arr('ruwe') > 0) & (arr('ruwe') <= 1.4)
            & pc.fill_null(pc.equal(table['source_id'], table['winning_source_id_astro']), False).to_numpy())
    ids = arr('source_id')
    selected = set(map(int, ids[mask]))
    lookup = {int(value): index for index, value in enumerate(ids)}
    snapshot = Path(provenance['snapshot'])
    if file_sha256(snapshot / 'manifest.json') != provenance['source_manifest_sha256']:
        raise ValueError('Source manifest changed')
    parts = json.loads((snapshot / 'queries-and-jobs.json').read_text())['partitions']
    groups = []
    for part in parts:
        if part['sample'] != 'nearby':
            continue
        lo, hi = part['bounds']
        inside = (ids >= lo) & (np.ones(len(ids), dtype=bool) if hi == 2**63 else ids < hi)
        requested = sorted(map(int, ids[inside & mask]))
        if requested:
            groups.append((part['id'], requested))
    if sum(len(group) for _, group in groups) != len(selected):
        raise ValueError('Candidate grouping is incomplete or overlapping')
    args.output.mkdir(parents=True, exist_ok=True)
    manifest_path = args.output / 'manifest.json'
    if manifest_path.exists():
        raise FileExistsError('Supplement manifest already exists')
    report = {'scope': 'Complete diagnostic supplement for frozen pre-screened IDs only; no activation',
              'selection': 'nearby snapshot; AGIS, params=95, flag=false, native SNR>=100, 0<RUWE<=1.4, winning_id=self',
              'created_utc': utc_now(), 'source_manifest_sha256': provenance['source_manifest_sha256'],
              'requested_rows': len(selected), 'producer_sha256': file_sha256(__file__), 'parts': []}

    def fetch(item):
        name, requested = item
        query = ('SELECT ' + ', '.join(BASE_FIELDS + EXTRA_FIELDS) + ' FROM gaiadr4.gaia_source '
                 f'WHERE source_id >= {requested[0]} AND source_id <= {requested[-1]} '
                 "AND parallax >= 10 AND parallax_over_error >= 100 AND unreliable_astrometry = 'false' "
                 "AND astrometry_origin = 'all_source_astrometry' AND astrometric_params = 95 "
                 'AND ruwe > 0 AND ruwe <= 1.4 AND winning_source_id_astro = source_id')
        raw = args.output / (name + '.vot')
        receipt = args.output / (name + '.json')
        if receipt.exists():
            http = json.loads(receipt.read_text())['http']
            if file_sha256(raw) != http['sha256']:
                raise ValueError('Existing diagnostic result checksum mismatch')
        else:
            if raw.exists():
                raise ValueError('Unreceipted result exists; inspect before reuse')
            http = TapClient(TAP_URL, timeout=120, retries=3).sync(query, raw,
                maxrec=len(requested) + 1, max_bytes=16*1024**2)
            receipt.write_text(json.dumps({'query': query, 'http': http}, indent=2) + '\n')
        native, fields = read_result(raw)
        if native['source_id'].dtype.kind not in 'iu' or len(native) != len(requested) or set(map(int, native['source_id'])) != set(requested):
            raise ValueError('Diagnostic supplement membership mismatch')
        for field in ('ra_error', 'dec_error', 'tentative_parallax_bias', 'astrometric_sigma5d_max'):
            if native[field].unit != u.mas:
                raise ValueError('Wrong supplement unit for ' + field)
        for row in native:
            old = lookup[int(row['source_id'])]
            for field in BASE_FIELDS:
                if table[field][old].as_py() != row[field]:
                    raise ValueError('Live and snapshot measurements disagree: ' + field)
        native.meta.update(query=query, fields=fields, source_http=http, purpose=report['scope'])
        typed = raw.with_suffix('.ecsv')
        native.write(typed, format='ascii.ecsv', overwrite=True)
        assert_table_roundtrip(native, Table.read(typed, format='ascii.ecsv'))
        print(f'Supplement verified: {name}, {len(native)} rows', flush=True)
        return {'raw': raw.name, 'typed': typed.name, 'rows': len(native), 'query': query,
                'http': http, 'typed_sha256': file_sha256(typed)}

    with ThreadPoolExecutor(max_workers=2) as pool:
        report['parts'] = list(pool.map(fetch, groups))
    if sum(part['rows'] for part in report['parts']) != len(selected):
        raise ValueError('Incomplete supplement')
    report['status'] = 'verified_frozen_candidate_diagnostics'
    manifest_path.write_text(json.dumps(report, indent=2) + '\n')
    print(f'Verified complete supplement: {len(selected)} source IDs', flush=True)


if __name__ == '__main__':
    main()
