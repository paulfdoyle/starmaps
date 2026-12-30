#!/usr/bin/env python3
"""Resumable native Zhang2023/Zhang-Green2024 catalogues and covariance archives."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import time

import duckdb
import h5py
import numpy as np
import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from starmaps.galactic_acquisition import guard, literal, validate_range, PROTECTED
from starmaps.gaia_async import durable_json
from starmaps.hipparcos_download import file_sha256
from starmaps.stellar_bulk import describe_hdf, convert_hdf

WORK = ROOT / 'datasets/stellar-bulk'
STORE = Path('/Volumes/STARMAP/starmaps-data/catalogues/galactic-catalogues/stellar-bulk')
FAMILIES = {
    'zhang2023': {'inventory': '7811871', 'resolved_record': 7811871, 'parameters': 'stellar_params_catalog_',
        'covariances': 'stellar_covariances_catalog_', 'auxiliary': 'extinction_curve.txt',
        'component_names': ['teff', 'feh', 'logg', 'E', 'parallax'],
        'component_units': ['kK', 'dex', 'dex', 'mag', 'mas']},
    'zhang-green2024': {'inventory': '10719756', 'resolved_record': 11394477, 'parameters': 'xpparams_v2_zenodo_',
        'covariances': 'xpparams_cov_v2_zenodo_', 'auxiliary': 'xi_Rv_ext_curve.h5',
        'component_names': ['teff', 'feh', 'logg', 'xi', 'E', 'parallax'],
        'component_units': ['kK', 'dex', 'dex', '1', 'mag', 'mas']}}


def now():
    return datetime.now(timezone.utc).isoformat()


def ready():
    if (WORK / 'STOP').exists() or (WORK / 'scientific-review-blocker.json').exists():
        raise OSError('STOP/scientific blocker present; preserve native checkpoints')
    guard(WORK, 4 * 2**20)
    guard(STORE, 128 * 2**20)


def make_plan():
    ready()
    if (WORK / 'plan.json').exists():
        raise ValueError('Pinned plan already exists')
    profiles = json.loads((WORK / 'sources/hdf-profiles.json').read_text())
    families = {}
    jobs = []
    for family, spec in FAMILIES.items():
        source = WORK / 'sources' / (spec['inventory'] + '.json')
        document = json.loads(source.read_text())
        if document['id'] != spec['resolved_record']:
            raise ValueError('Zenodo concept alias resolved to an unreviewed version')
        files = document['files']
        wanted = {spec[role] + f'{i:02}.h5' for role in ['parameters', 'covariances'] for i in range(10)} | {spec['auxiliary']}
        selected = {f['key']: f for f in files if f['key'] in wanted}
        if set(selected) != wanted:
            raise ValueError('Incomplete native stellar/covariance inventory')
        readme = WORK / 'sources' / (family + '-README.md')
        reference = next(f for f in files if f['key'] == 'README.md')
        if hashlib.md5(readme.read_bytes()).hexdigest() != reference['checksum'].split(':')[1]:
            raise ValueError('Publisher README differs from published checksum')
        families[family] = {**spec, 'doi': document['doi'], 'version': document['metadata'].get('version'),
            'catalogue_id': family + '-zenodo' + str(document['id']), 'metadata_sha256': file_sha256(source),
            'README_sha256': file_sha256(readme), 'README_text': readme.read_text(),
            'native_schema_profiles': {role: profiles[family + '-' + role]['metadata'] for role in ['parameters', 'covariances']}}
        for role in ['parameters', 'covariances', 'auxiliary']:
            names = [spec[role] + f'{i:02}.h5' for i in range(10)] if role != 'auxiliary' else [spec['auxiliary']]
            for name in names:
                f = selected[name]
                if not re.fullmatch(r'[A-Za-z0-9_.-]+', name) or not re.fullmatch(r'md5:[a-f0-9]{32}', f['checksum']):
                    raise ValueError('Unreviewed source filename/checksum')
                if not f['links']['self'].startswith(f'https://zenodo.org/api/records/{document["id"]}/files/'):
                    raise ValueError('Source file is not under the pinned Zenodo record')
                jobs.append({'key': family + '-' + name, 'family': family, 'role': role,
                    'shard': None if role == 'auxiliary' else int(name.rsplit('_', 1)[1][:2]),
                    'name': name, 'url': f['links']['self'], 'bytes': f['size'], 'checksum': f['checksum']})
    order = [0, 9, 4, 5, 2, 7, 1, 8, 3, 6]
    jobs.sort(key=lambda j: (['parameters', 'covariances', 'auxiliary'].index(j['role']),
                             order.index(j['shard']) if j['shard'] is not None else 0, j['family']))
    total = sum(j['bytes'] for j in jobs)
    # Native archives plus an uncompressed-sized Parquet allowance and another
    # native-sized sorting/recovery allowance. Actual guards run on each block.
    guard(STORE, total * 3)
    plan = {'format': 'starmaps.native-stellar-bulk-plan.v1', 'created_utc': now(), 'families': families,
        'jobs': jobs, 'native_bytes': total, 'conservative_peak_bytes': total * 3,
        'store': str(STORE), 'writer_reserve_bytes': 20 * 2**30,
        'scope': 'All10 native parameter and10 covariance shards per release, plus published extinction calibration files. Trained models, mock generators and the preliminary gridded dust map are excluded.',
        'selection': 'No spatial, GC/Sun, brightness or quality filtering of native catalogue rows.',
        'limits': 'Two overlapping Gaia DR3-based parameter releases, not440million extra physical stars. Native model parallaxes/errors/quality flags retained, no invented distances or posterior intervals. Covariance-only files have no source IDs and remain separate native row-order products without guessed stellar joins.',
        'source_discrepancies': ['The2024 README calls the fit-statistic column rchi2_opt but native HDF5 contains chi2_opt. Preserve the actual field and flag the definition for review; do not rename, divide or recompute quality flags.',
            'Native RA/Dec are float32, less precise than Gaia original astrometry. Preserve this source precision; no extra digits or observing epoch are invented.'],
        'current_default': 'legacy', 'gaia_rendering_unchanged': True}
    durable_json(WORK / 'plan.json', plan)
    return plan


def verify_checksum(path, expected, guard_fn=ready):
    md5, sha = hashlib.md5(), hashlib.sha256()
    with Path(path).open('rb') as stream:
        while block := stream.read(8 * 2**20):
            guard_fn()
            md5.update(block)
            sha.update(block)
    if 'md5:' + md5.hexdigest() != expected:
        raise ValueError('Native file differs from publisher MD5 checksum')
    return sha.hexdigest()


def download(job):
    target = STORE / job['family'] / job['name']
    receipt_path = target.with_name(target.name + '.http.json')
    partial = target.with_name(target.name + '.part')
    partial_meta = partial.with_name(partial.name + '.source.json')
    progress = WORK / 'transfers' / (job['key'] + '.json')
    if target.exists() and receipt_path.exists():
        receipt = json.loads(receipt_path.read_text())
        if target.stat().st_size != job['bytes'] or receipt['checksum'] != job['checksum']:
            raise ValueError('Native completed checkpoint differs from its pinned source')
        return target, receipt
    pinned = {k: job[k] for k in ['url', 'bytes', 'checksum']}
    if partial.exists():
        if not partial_meta.exists() or json.loads(partial_meta.read_text()) != pinned:
            raise ValueError('Partial native file has no matching immutable source identity')
    else:
        durable_json(partial_meta, pinned)
    for attempt in range(5):
        ready()
        offset = partial.stat().st_size if partial.exists() else 0
        if offset > job['bytes']:
            raise ValueError('Oversized native partial')
        if offset == job['bytes']:
            break
        started = time.monotonic()
        durable_json(progress, {'phase': 'requesting', 'updated_utc': now(), 'bytes': offset, 'expected_bytes': job['bytes']})
        try:
            with requests.get(job['url'], headers={'Range': f'bytes={offset}-', 'Accept-Encoding': 'identity'},
                              stream=True, timeout=(15, 60)) as response:
                response.raise_for_status()
                continuation = validate_range(response.status_code, response.headers.get('Content-Range'), offset, job['bytes'])
                if response.headers.get('Content-Encoding', 'identity') != 'identity':
                    raise ValueError('Native byte-range transfer must not be content encoded')
                if not continuation:
                    offset = 0  # Server ignored Range; overwrite rather than corrupting the archive.
                length = response.headers.get('Content-Length')
                if length and int(length) != job['bytes'] - offset:
                    raise ValueError('Pinned native response length differs')
                total = offset
                last = started
                with partial.open('ab' if offset else 'wb') as stream:
                    for block in response.iter_content(2**20):
                        ready()
                        total += len(block)
                        if total > job['bytes']:
                            raise ValueError('Oversized native archive response')
                        stream.write(block)
                        if time.monotonic() - last >= 5:
                            durable_json(progress, {'phase': 'downloading', 'updated_utc': now(),
                                'bytes': total, 'expected_bytes': job['bytes'], 'session_bytes_per_second': (total-offset)/max(.001,time.monotonic()-started),
                                'resumed_from': offset, 'family': job['family'], 'role': job['role']})
                            last = time.monotonic()
                    stream.flush()
                    os.fsync(stream.fileno())
                if total != job['bytes']:
                    raise OSError('Truncated native archive; partial retained for resumption')
                headers = {k: response.headers[k] for k in ['Date','Content-Type','Content-Length','Content-Range','ETag','Last-Modified'] if k in response.headers}
            break
        except requests.RequestException as error:
            durable_json(progress, {'phase': 'transport_backoff', 'updated_utc': now(), 'error': str(error), 'attempt': attempt+1})
            if attempt == 4:
                raise
            time.sleep(min(60, 10 * 2**attempt))
    else:
        raise OSError('Native download did not complete')
    durable_json(progress, {'phase': 'checking_publisher_checksum', 'updated_utc': now(), 'bytes': job['bytes']})
    digest = verify_checksum(partial, job['checksum'])
    partial.replace(target)
    receipt = {**pinned, 'sha256': digest, 'retrieved_utc': now(), 'headers': locals().get('headers', {}),
        'publisher_checksum_verified': True}
    durable_json(receipt_path, receipt)
    partial_meta.unlink(missing_ok=True)
    return target, receipt


def acquire(job, plan):
    ready()
    proof = WORK / 'verified' / (job['key'] + '.json')
    if proof.exists():
        result = json.loads(proof.read_text())
        if Path(result['native_path']).stat().st_size != job['bytes']:
            raise ValueError('Sealed native file changed')
        if result.get('parquet_path') and Path(result['parquet_path']).stat().st_size != result['parquet_bytes']:
            raise ValueError('Sealed queryable product changed')
        return result
    native, receipt = download(job)
    family = plan['families'][job['family']]
    result = {'key': job['key'], 'family': job['family'], 'role': job['role'], 'shard': job['shard'],
        'native_path': str(native), 'native_bytes': job['bytes'], 'native_receipt': receipt,
        'native_sha256': receipt['sha256'], 'catalogue_id': family['catalogue_id']}
    if job['role'] == 'auxiliary':
        if native.suffix == '.h5':
            metadata = describe_hdf(native)
            with h5py.File(native, 'r') as handle:
                for name in metadata['datasets']:
                    handle[name][()]  # Small reference calibration, not catalogue rows.
            result['native_hdf_metadata'] = metadata
        else:
            np.loadtxt(native)
        result['stellar_rows'] = 0
    else:
        metadata = describe_hdf(native)
        expected = family['native_schema_profiles'][job['role']]['datasets']
        actual = metadata['datasets']
        if set(actual) != set(expected) or any(actual[n]['dtype'] != expected[n]['dtype'] or actual[n]['shape'][1:] != expected[n]['shape'][1:] for n in actual):
            raise ValueError('Native HDF5 schema differs from reviewed source profile')
        result['native_hdf_metadata'] = metadata
        target = native.with_suffix('.parquet')
        durable_json(WORK / 'transfers' / (job['key'] + '.json'), {'phase': 'converting_and_readback_verifying', 'updated_utc': now(), 'bytes': job['bytes']})
        context = {'catalogue_id': family['catalogue_id'], 'doi': family['doi'], 'role': job['role'],
            'source_checksum': job['checksum'], 'native_source_sha256': receipt['sha256'],
            'component_names': family['component_names'], 'component_units_from_publisher_README': family['component_units'],
            'publisher_README_text': family['README_text'], 'README_sha256': family['README_sha256'],
            'source_discrepancies': plan['source_discrepancies'], 'no_epoch_propagation_or_distance_invention': True}
        verification = convert_hdf(native, target, metadata, context, ready)
        result.update(verification)
        result.update(parquet_path=str(target), parquet_bytes=target.stat().st_size, parquet_sha256=file_sha256(target))
        result['stellar_rows'] = verification['rows'] if job['role'] == 'parameters' else 0
    result['verified_utc'] = now()
    durable_json(proof, result)
    durable_json(WORK / 'transfers' / (job['key'] + '.json'), {'phase': 'verified', 'updated_utc': now(), 'bytes': job['bytes']})
    return result


def registry(products, plan, complete=False):
    with (WORK / '.registry.lock').open('a+') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        ready()
        target = WORK / 'catalogues.building.duckdb'
        if target.exists():
            target.unlink()
        rows_by_release = {}
        with duckdb.connect(str(target)) as db:
            db.execute("SET memory_limit='4GB'")
            temp = STORE / 'database-temporary'
            temp.mkdir(exist_ok=True)
            db.execute('SET temp_directory=' + literal(temp))
            db.execute('CREATE TABLE products(catalogue_id VARCHAR, family VARCHAR, role VARCHAR, shard INTEGER, native_path VARCHAR, parquet_path VARCHAR, native_bytes BIGINT, native_sha256 VARCHAR, verification_json VARCHAR)')
            for p in products:
                db.execute('INSERT INTO products VALUES (?,?,?,?,?,?,?,?,?)', [p['catalogue_id'], p['family'], p['role'], p['shard'], p['native_path'], p.get('parquet_path'), p['native_bytes'], p['native_sha256'], json.dumps(p, sort_keys=True)])
            objects = []
            for family, spec in plan['families'].items():
                parameters = [p for p in products if p['family'] == family and p['role'] == 'parameters']
                covariances = [p for p in products if p['family'] == family and p['role'] == 'covariances']
                for role, records in [('parameters', parameters), ('covariances', covariances)]:
                    if records:
                        db.execute(f'CREATE VIEW "native_{family}_{role}" AS SELECT * FROM read_parquet([' + ','.join(literal(p['parquet_path']) for p in records) + '])')
                if parameters:
                    count = sum(p['rows'] for p in parameters)
                    if complete:
                        ordered = sorted(parameters, key=lambda p: p['minimum_native_gaia_dr3_id'])
                        ordered_unique = all(p['native_ids_strictly_increasing'] for p in ordered) and all(a['maximum_native_gaia_dr3_id'] < b['minimum_native_gaia_dr3_id'] for a,b in zip(ordered,ordered[1:]))
                        if not ordered_unique:
                            unique = db.execute(f'SELECT count(DISTINCT gdr3_source_id) FROM "native_{family}_parameters"').fetchone()[0]
                            if unique != count:
                                raise ValueError('Catalogue-wide duplicate native Gaia DR3 identities')
                    objects.append(f'SELECT {literal(spec["catalogue_id"])} catalogue_id,gdr3_source_id native_gaia_dr3_source_id FROM "native_{family}_parameters"')
                    rows_by_release[family] = count
                if complete:
                    if len(parameters) != 10 or len(covariances) != 10:
                        raise ValueError('Incomplete native shard inventory')
                    for p in parameters:
                        c = next(c for c in covariances if c['shard'] == p['shard'])
                        if p['rows'] != c['rows']:
                            raise ValueError('Native paired-number parameter/covariance row counts disagree')
            if objects:
                db.execute('CREATE VIEW catalogue_objects AS ' + ' UNION ALL '.join(objects))
            db.execute('CHECKPOINT')
        target.replace(WORK / 'catalogues.duckdb')
        return rows_by_release


def run():
    ready()
    for path in [WORK / 'verified', WORK / 'transfers']:
        path.mkdir(exist_ok=True)
    for family in FAMILIES:
        (STORE / family).mkdir(parents=True, exist_ok=True)
    with (WORK / '.runner.lock').open('a+') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if (WORK / 'manifest.json').exists():
            return
        plan = json.loads((WORK / 'plan.json').read_text())
        for path, digest in PROTECTED.items():
            if file_sha256(ROOT / path) != digest:
                raise ValueError('Protected Current catalogue changed')
        for family, spec in plan['families'].items():
            if file_sha256(WORK / 'sources' / (spec['inventory'] + '.json')) != spec['metadata_sha256']:
                raise ValueError('Pinned publisher inventory changed')
        products = []
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = {pool.submit(acquire, job, plan): job for job in plan['jobs']}
            durable_json(WORK / 'status.json', {'phase': 'acquiring_and_verifying', 'updated_utc': now(),
                'pid': os.getpid(), 'verified_products': 0, 'planned_products': len(plan['jobs']), 'planned_native_bytes': plan['native_bytes']})
            for future in as_completed(futures):
                try:
                    products.append(future.result())
                except ValueError as error:
                    durable_json(WORK / 'scientific-review-blocker.json', {'error': str(error), 'updated_utc': now()})
                    for pending in futures:
                        pending.cancel()
                    raise
                counts = registry(products, plan)
                durable_json(WORK / 'status.json', {'phase': 'acquiring_and_verifying', 'updated_utc': now(),
                    'pid': os.getpid(), 'verified_products': len(products), 'planned_products': len(plan['jobs']),
                    'native_bytes_verified': sum(p['native_bytes'] for p in products), 'planned_native_bytes': plan['native_bytes'],
                    'verified_parameter_rows_by_release': counts, 'rows_are_overlapping_release_measurements': True, 'current_default': 'legacy'})
        counts = registry(products, plan, complete=True)
        manifest = {'status': 'verified_native_model_measurements', 'verified_utc': now(), 'products': products,
            'native_parameter_rows_by_release': counts, 'native_bytes': plan['native_bytes'],
            'all_published_parameter_covariance_shards_and_calibrations_present': True,
            'publisher_checksums_and_all_native_values_types_dimensions_metadata_verified': True,
            'native_Gaia_DR3_IDs_globally_unique_within_each_release': True,
            'covariance_only_files_have_no_IDs_and_no_guessed_star_join': True,
            'current_default': 'legacy', 'gaia_crossmatch_or_rendering_change': False,
            'source_discrepancies': plan['source_discrepancies'], 'limits': plan['limits']}
        durable_json(WORK / 'manifest.json', manifest)
        durable_json(WORK / 'status.json', {'phase': 'complete', 'updated_utc': now(),
            'native_parameter_rows_by_release': counts, 'native_bytes': plan['native_bytes'], 'current_default': 'legacy'})


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['plan', 'run', 'status', 'stop'])
    action = parser.parse_args().action
    try:
        if action == 'plan':
            plan = make_plan()
            print(json.dumps({k:v for k,v in plan.items() if k not in ['jobs','families']}, indent=2))
        elif action == 'run':
            run()
        elif action == 'stop':
            (WORK / 'STOP').write_text('User requested stop.\n')
        else:
            result = json.loads((WORK / 'status.json').read_text()) if (WORK / 'status.json').exists() else {'phase': 'not_started'}
            result['transfers'] = {p.stem:json.loads(p.read_text()) for p in (WORK / 'transfers').glob('*.json')}
            print(json.dumps(result, indent=2))
    except ValueError as error:
        durable_json(WORK / 'scientific-review-blocker.json', {'error':str(error),'updated_utc':now()})
        raise
