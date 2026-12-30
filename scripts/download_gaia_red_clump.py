#!/usr/bin/env python3
"""Unattended complete Khanna2025 RC acquisition, with verified chunk resumption."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import fcntl
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import time
from urllib.parse import urlencode

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import requests
from astropy.coordinates import SkyCoord
from astropy import units as u
from astropy.io.votable import parse
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from starmaps.galactic_acquisition import guard, literal, array_native, PROTECTED
from starmaps.gaia_async import durable_json
from starmaps.hipparcos_download import file_sha256
from starmaps.starhorse_download import read_asu, native_equal

WORK = ROOT / 'datasets/gaia-red-clump'
STORE = Path('/Volumes/STARMAP/starmaps-data/catalogues/galactic-catalogues/gaia-red-clump-khanna2025')
BASE = 'https://vizier.cfa.harvard.edu'
CAT = 'J/A+A/701/A270/catalog'
CATALOGUE_ID = 'khanna2025-gaia-dr3-rc-cds20260803'
ROWS = 8729562
FIELDS = ['recno', 'GaiaDR3', 'GLON', 'GLAT', 'Gmag', 'W1mag', 'RA_ICRS', 'DE_ICRS', 'ALLWISE', 'distw1', 'e_distw1']


def now():
    return datetime.now(timezone.utc).isoformat()


def ready():
    if (WORK / 'STOP').exists() or (WORK / 'scientific-review-blocker.json').exists():
        raise OSError('STOP/scientific blocker present; preserve checkpoints')
    guard(WORK, 4 * 2**20)
    guard(STORE, 128 * 2**20)


def make_plan():
    ready()
    if (WORK / 'plan.json').exists():
        raise ValueError('Pinned plan already exists')
    raw = WORK / 'raw'
    document = json.loads((raw / 'cds-catalogue.json').read_text())['hits']['hits'][0]['_source']
    if document['archive_date_update'] != '03-Aug-2026':
        raise ValueError('Review changed CDS snapshot revision')
    original = [c['name'] for t in document['tables'] if t['name'] == 'catalog.dat' for c in t['columns']]
    if [dict(RAdeg='RA_ICRS', DEdeg='DE_ICRS').get(n, n) for n in original] != FIELDS[1:]:
        raise ValueError('Changed native published column inventory')
    html = BeautifulSoup((raw / 'inventory.html').read_text(), 'html.parser').get_text(' ', strip=True)
    if f'({ROWS} rows)' not in html:
        raise ValueError('Live source row inventory changed')
    native = parse(raw / 'catalog-probe.vot').get_first_table()
    schema = [{'name': f.name, 'datatype': f.datatype, 'arraysize': f.arraysize,
               'unit': str(f.unit) if f.unit is not None else None, 'description': f.description,
               'precision': f.precision, 'width': f.width, 'ucd': f.ucd,
               'ref': f.ref, 'xtype': f.xtype} for f in native.fields]
    if [f['name'] for f in schema] != FIELDS:
        raise ValueError('Missing source export columns')
    widths = {'int': 4, 'long': 8, 'float': 4, 'double': 8}
    row_bytes = sum(widths[f['datatype']] for f in schema) + math.ceil(len(schema) / 8)
    jobs = []
    for start in range(1, ROWS + 1, 500000):
        end = min(start + 499999, ROWS)
        params = {'-source': CAT, '-out.all': '1', '-out.max': str(end - start + 2),
                  '-out.form': 'bin2_64', 'recno': f'{start}..{end}'}
        jobs.append({'key': f'rc-{start:07d}-{end:07d}', 'start': start, 'end': end,
                     'rows': end - start + 1, 'params': params,
                     'byte_cap': math.ceil(row_bytes * (end - start + 2) * 1.6) + 128 * 1024})
    # Spread early completed native intervals across the source-ID-ordered sky.
    # This changes transport order only; every row remains planned exactly once.
    jobs.sort(key=lambda j: int(f'{(j["start"] - 1) // 500000:05b}'[::-1], 2))
    plan = {'format': 'starmaps.gaia-red-clump-plan.v1', 'created_utc': now(),
            'catalogue_id': CATALOGUE_ID, 'source_catalogue': CAT, 'expected_rows': ROWS,
            'schema': schema, 'jobs': jobs, 'store': str(STORE),
            'source_metadata_sha256': file_sha256(raw / 'cds-catalogue.json'),
            'native_upper_bytes': sum(j['byte_cap'] for j in jobs),
            'conservative_peak_bytes': 4 * 2**30, 'writer_reserve_bytes': 20 * 2**30,
            'route': 'Static CDS FTP-linked HTTP directory returned404. Documented complete BINARY2 exports in18 indexed-record intervals, at most2 concurrently; native null flags/types preserved. Dynamic responses resume at verified interval boundaries, never append unversioned byte ranges.',
            'selection': 'All8729562 rows of the published RC analysis sample; no extra GC/Sun/brightness/quality cut or spatial thinning.',
            'uncertainty_note': 'e_distw1 is the published uncertainty estimate in kpc and a minimum estimate of true error (CDS ReadMe Note1); not posterior bounds or accuracy certification.',
            'uncertainty_source': 'https://cdsarc.cds.unistra.fr/viz-bin/ReadMe/J/A%2BA/701/A270?format=html&tex=true',
            'distance_method': 'Published AllWISE W1 red-clump photometric distance; not inverse parallax.',
            'identity': 'Exact native Gaia DR3 int64 IDs; ALLWISE is preserved as the native catalogue integer and not promoted to an invented external crossmatch.',
            'no_mock_or_fitted_arm_data': True, 'current_default': 'legacy', 'gaia_view_unchanged': True}
    guard(STORE, plan['conservative_peak_bytes'])
    durable_json(WORK / 'plan.json', plan)
    return plan


def validate_rows(table, start, end):
    rec = table['recno']
    if np.ma.getmaskarray(rec).any() or not np.array_equal(np.sort(np.asarray(rec)), np.arange(start, end + 1)):
        raise ValueError('Incomplete/duplicated native record interval')
    ids = table['GaiaDR3']
    if ids.dtype.kind not in 'iu' or ids.dtype.itemsize != 8 or np.ma.getmaskarray(ids).any() or np.any(ids <= 0):
        raise ValueError('Exact positive Gaia DR3 int64 identities required')
    if len(np.unique(np.asarray(ids))) != len(ids):
        raise ValueError('Duplicate native Gaia DR3 identities within a chunk')


def fetch(job):
    path = STORE / (job['key'] + '.vot')
    receipt_path = path.with_suffix('.vot.http.json')
    if path.exists() and receipt_path.exists():
        receipt = json.loads(receipt_path.read_text())
        if receipt['params'] != job['params'] or file_sha256(path) != receipt['sha256']:
            raise ValueError('Changed unconverted native checkpoint')
        return path, receipt
    partial = path.with_suffix('.vot.part')
    url = BASE + '/viz-bin/votable?' + urlencode(job['params'])
    progress = WORK / 'transfers' / (job['key'] + '.json')
    for attempt in range(3):
        ready()
        started = time.monotonic()
        durable_json(progress, {'phase': 'requesting', 'updated_utc': now(), 'bytes': 0})
        try:
            with requests.get(url, headers={'Accept-Encoding': 'identity'}, stream=True, timeout=(15, 90)) as response:
                response.raise_for_status()
                if response.status_code != 200 or response.headers.get('Content-Encoding', 'identity') != 'identity':
                    raise ValueError('Complete identity-encoded export required')
                length = response.headers.get('Content-Length')
                if length and int(length) > job['byte_cap']:
                    raise ValueError('Native export exceeds pinned byte cap')
                total = 0
                last = started
                with partial.open('wb') as stream:
                    for block in response.iter_content(2**20):
                        ready()
                        total += len(block)
                        if total > job['byte_cap']:
                            raise ValueError('Oversized native export')
                        stream.write(block)
                        if time.monotonic() - last >= 3:
                            durable_json(progress, {'phase': 'downloading', 'updated_utc': now(), 'bytes': total,
                                'bytes_per_second': total / max(.001, time.monotonic() - started)})
                            last = time.monotonic()
                    stream.flush()
                    os.fsync(stream.fileno())
                if length and int(length) != total:
                    raise OSError('Truncated response')
                receipt = {'params': job['params'], 'url': url, 'final_url': response.url, 'bytes': total,
                    'retrieved_utc': now(), 'elapsed_seconds': time.monotonic() - started,
                    'sha256': file_sha256(partial), 'headers': {k: response.headers[k] for k in
                        ['Date', 'Content-Type', 'Content-Length', 'ETag', 'Last-Modified'] if k in response.headers}}
            partial.replace(path)
            durable_json(receipt_path, receipt)
            durable_json(progress, {'phase': 'download_complete', 'updated_utc': now(), 'bytes': total})
            return path, receipt
        except requests.RequestException as error:
            durable_json(progress, {'phase': 'transport_backoff', 'updated_utc': now(), 'error': str(error),
                'attempt': attempt + 1, 'retry_seconds': 15 * (attempt + 1) if attempt < 2 else None})
            if attempt == 2:
                raise
            time.sleep(15 * (attempt + 1))


def convert(job, plan):
    ready()
    proof = WORK / 'verified' / (job['key'] + '.json')
    if proof.exists():
        result = json.loads(proof.read_text())
        if Path(result['path']).stat().st_size != result['parquet_bytes']:
            raise ValueError('Sealed native product changed')
        return result
    path, receipt = fetch(job)
    with path.open('rb') as stream:
        if b'<BINARY2' not in stream.read(128 * 1024):
            raise ValueError('Explicit native BINARY2 null flags required')
    table, metadata = read_asu(path, catalogue=CAT, ivoid='ivo://cds.vizier/j/a+a/701/a270')
    if table.colnames != FIELDS or len(table) != job['rows']:
        raise ValueError('Incomplete native fields/rows')
    validate_rows(table, job['start'], job['end'])
    for source, pinned in zip(metadata, plan['schema']):
        if any(source[k] != pinned[k] for k in ['name', 'datatype', 'arraysize', 'unit']):
            raise ValueError('Changed native unit/type/width')
    target = STORE / (job['key'] + '.parquet')
    temporary = target.with_suffix('.parquet.part')
    writer = None
    angular_max = 0.
    try:
        for offset in range(0, len(table), 32768):
            ready()
            chunk = table[offset:offset + 32768]
            arrays = [array_native(chunk[n]) for n in FIELDS]
            if writer is None:
                schema = pa.schema([pa.field(n, a.type, metadata={
                    'native_field_json': json.dumps(f, sort_keys=True), 'native_unit_json': json.dumps(f['unit'])})
                    for n, a, f in zip(FIELDS, arrays, plan['schema'])], metadata={
                    'catalogue_id': CATALOGUE_ID, 'publication_doi': '10.1051/0004-6361/202452798',
                    'source_receipt_json': json.dumps(receipt, sort_keys=True),
                    'source_metadata_json': json.dumps(table.meta, sort_keys=True),
                    'distance_method': plan['distance_method'], 'uncertainty': plan['uncertainty_note'],
                    'source_aliases': 'CDS native RAdeg/DEdeg exported as RA_ICRS/DE_ICRS, verified against live inventory.',
                    'coordinate_epoch': 'Native ICRS2016.0; no proper-motion propagation.',
                    'identity': plan['identity'], 'no_synthetic_or_mock_stars': 'true'})
                writer = pq.ParquetWriter(temporary, schema, compression='zstd')
            writer.write_table(pa.Table.from_arrays(arrays, schema=schema))
            direction = SkyCoord(ra=np.asarray(chunk['RA_ICRS']) * u.deg, dec=np.asarray(chunk['DE_ICRS']) * u.deg, frame='icrs').galactic
            native = SkyCoord(l=np.asarray(chunk['GLON']) * u.deg, b=np.asarray(chunk['GLAT']) * u.deg, frame='galactic')
            error = np.asarray(direction.separation(native).arcsec)
            if not np.all(np.isfinite(error)) or error.max(initial=0.) > 1.:
                raise ValueError('Native equatorial/Galactic directions disagree')
            angular_max = max(angular_max, float(error.max(initial=0.)))
    finally:
        if writer:
            writer.close()
    restored = pq.ParquetFile(temporary)
    if restored.metadata.num_rows != len(table):
        raise ValueError('Native row count changed on conversion')
    for i, batch in enumerate(restored.iter_batches(batch_size=32768)):
        original = table[i * 32768:(i + 1) * 32768]
        reference = pa.Table.from_arrays([array_native(original[n]) for n in FIELDS], schema=schema)
        if not native_equal(reference, pa.Table.from_batches([batch])):
            raise ValueError('Native values/types/masks/units/metadata changed on read-back')
    temporary.replace(target)
    result = {'key': job['key'], 'rows': len(table), 'record_interval': [job['start'], job['end']],
              'path': str(target), 'parquet_bytes': target.stat().st_size, 'sha256': file_sha256(target),
              'native_receipt': receipt, 'max_direction_error_arcsec': angular_max, 'verified_utc': now()}
    durable_json(proof, result)
    return result


def run():
    ready()
    STORE.mkdir(parents=True, exist_ok=True)
    (WORK / 'verified').mkdir(exist_ok=True)
    (WORK / 'transfers').mkdir(exist_ok=True)
    with (WORK / '.runner.lock').open('a+') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if (WORK / 'manifest.json').exists():
            return
        plan = json.loads((WORK / 'plan.json').read_text())
        if file_sha256(WORK / 'raw/cds-catalogue.json') != plan['source_metadata_sha256']:
            raise ValueError('Pinned catalogue metadata changed')
        for path, digest in PROTECTED.items():
            if file_sha256(ROOT / path) != digest:
                raise ValueError('Protected Current catalogue changed')
        products = []
        durable_json(WORK / 'status.json', {'phase': 'acquiring_and_verifying', 'pid': os.getpid(),
            'updated_utc': now(), 'verified_chunks': 0, 'planned_chunks': len(plan['jobs']),
            'verified_rows': 0, 'expected_rows': ROWS, 'current_default': 'legacy'})
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = {pool.submit(convert, job, plan): job for job in plan['jobs']}
            for future in as_completed(futures):
                try:
                    products.append(future.result())
                except ValueError as error:
                    durable_json(WORK / 'scientific-review-blocker.json', {'error': str(error), 'updated_utc': now()})
                    for pending in futures:
                        pending.cancel()
                    raise
                durable_json(WORK / 'status.json', {'phase': 'acquiring_and_verifying', 'pid': os.getpid(),
                    'updated_utc': now(), 'verified_chunks': len(products), 'planned_chunks': len(plan['jobs']),
                    'verified_rows': sum(p['rows'] for p in products), 'expected_rows': ROWS,
                    'native_bytes_sealed': sum(p['native_receipt']['bytes'] for p in products), 'current_default': 'legacy'})
        products.sort(key=lambda p: p['record_interval'][0])
        if sum(p['rows'] for p in products) != ROWS:
            raise ValueError('Incomplete catalogue')
        target = WORK / 'catalogues.building.duckdb'
        ready()
        if target.exists():
            target.unlink()
        with duckdb.connect(str(target)) as db:
            db.execute("SET memory_limit='2GB'")
            db.execute('CREATE VIEW native_measurements AS SELECT * FROM read_parquet([' + ','.join(literal(p['path']) for p in products) + '])')
            total, unique = db.execute('SELECT count(*),count(DISTINCT GaiaDR3) FROM native_measurements').fetchone()
            if total != ROWS or total != unique:
                raise ValueError('Missing or duplicated catalogue-wide Gaia DR3 identities')
            db.execute(f"CREATE VIEW catalogue_objects AS SELECT {literal(CATALOGUE_ID)} catalogue_id,GaiaDR3 native_gaia_dr3_source_id FROM native_measurements")
            db.execute("""CREATE VIEW distance_measurements AS SELECT GaiaDR3 native_gaia_dr3_source_id,
                distw1 native_distance_kpc,e_distw1 native_minimum_uncertainty_kpc,
                isfinite(distw1) AND distw1>0 positive_distance,
                isfinite(e_distw1) AND e_distw1>0 positive_reported_minimum_error,
                'AllWISE W1 RC photometric' method FROM native_measurements""")
            good = db.execute('SELECT count(*) FROM distance_measurements WHERE positive_distance AND positive_reported_minimum_error').fetchone()[0]
            ranges = db.execute('SELECT min(distw1),max(distw1),min(e_distw1),max(e_distw1) FROM native_measurements').fetchone()
            db.execute('CHECKPOINT')
        target.replace(WORK / 'catalogues.duckdb')
        manifest = {'status': 'verified_native_measurements', 'verified_utc': now(), 'catalogue_id': CATALOGUE_ID,
            'products': products, 'native_rows': ROWS, 'distinct_native_gaia_dr3_sources': unique,
            'positive_distance_and_minimum_error_rows': good, 'distance_error_range_kpc': ranges,
            'native_bytes': sum(p['native_receipt']['bytes'] for p in products),
            'all_native_values_types_masks_units_metadata_exact': True,
            'native_record_intervals_and_global_ID_uniqueness_verified': True,
            'distance_uncertainty_is_minimum_estimate_not_posterior': True,
            'no_Gaia_DR4_crossmatch_or_rendering_change': True, 'current_default': 'legacy',
            'limits': 'Published RC analysis sample overlaps Gaia; not extra independent stars or a census. Native photometric distances retain selection, extinction, classification and calibration uncertainty. No mock stars, fitted arms, weights or synthetic fill are imported.'}
        durable_json(WORK / 'manifest.json', manifest)
        durable_json(WORK / 'status.json', {'phase': 'complete', 'updated_utc': now(), 'verified_rows': ROWS,
            'native_bytes': manifest['native_bytes'], 'current_default': 'legacy'})


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['plan', 'start', 'run', 'status', 'stop'])
    action = parser.parse_args().action
    try:
        if action == 'plan':
            plan = make_plan()
            print(json.dumps({k: v for k, v in plan.items() if k not in ['jobs', 'schema']}, indent=2))
        elif action == 'run':
            run()
        elif action == 'start':
            ready()
            with (WORK / '.runner.lock').open('a+') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if (WORK / 'manifest.json').exists():
                print('{"phase":"complete"}')
            else:
                with (WORK / 'runner.log').open('a') as log:
                    p = subprocess.Popen([sys.executable, '-u', __file__, 'run'], cwd=ROOT, stdin=subprocess.DEVNULL,
                        stdout=log, stderr=log, start_new_session=True, env=dict(os.environ, OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1'))
                print(json.dumps({'worker_pid': p.pid}))
        elif action == 'stop':
            (WORK / 'STOP').write_text('User requested stop.\n')
        else:
            result = json.loads((WORK / 'status.json').read_text()) if (WORK / 'status.json').exists() else {'phase': 'not_started'}
            result['transfers'] = {p.stem: json.loads(p.read_text()) for p in (WORK / 'transfers').glob('*.json')}
            with (WORK / '.runner.lock').open('a+') as lock:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    result['runner_running'] = False
                except BlockingIOError:
                    result['runner_running'] = True
            print(json.dumps(result, indent=2))
    except ValueError as error:
        durable_json(WORK / 'scientific-review-blocker.json', {'error': str(error), 'updated_utc': now()})
        raise
