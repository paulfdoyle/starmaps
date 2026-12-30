#!/usr/bin/env python3
"""Verify/index the bounded, publisher-linked RMS native catalogue snapshot."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import fcntl
import json
from pathlib import Path
import sys
from urllib.parse import urljoin

import duckdb
import pyarrow.parquet as pq
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from starmaps.galactic_acquisition import guard, PROTECTED, VOLUME
from starmaps.gaia_async import durable_json
from starmaps.hipparcos_download import file_sha256
from starmaps.red_msx import parse_native, sky_measurements, create_registry_views, NAME
from starmaps.starhorse_download import native_equal
from starmaps.tap_client import TapClient

WORK = ROOT / 'datasets/red-msx'
INVENTORY = 'https://irsa.ipac.caltech.edu/data/RedMSX/catalog/'
FILENAME = 'apjs482377t1_mrt.txt'


def now():
    return datetime.now(timezone.utc).isoformat()


def ensure_running(work):
    if (work / 'STOP').exists():
        raise OSError('Explicit STOP marker present')
    if (work / 'scientific-review-blocker.json').exists():
        raise OSError('Scientific blocker requires a recorded resolution')
    guard(work, 32 * 2**20)
    guard(VOLUME, 32 * 2**20)


def make_plan(work=WORK):
    ensure_running(work)
    if (work / 'plan.json').exists():
        raise ValueError('Pinned plan already exists')
    raw = work / 'raw'
    inventory = BeautifulSoup((raw / 'inventory.html').read_text(), 'html.parser')
    links = {urljoin(INVENTORY, a['href']) for a in inventory.find_all('a', href=True) if a['href'].endswith('.txt')}
    if links != {INVENTORY + FILENAME}:
        raise ValueError('Changed authoritative native file inventory')
    source_inventory = BeautifulSoup((raw / 'cds-source-inventory.html').read_text(), 'html.parser')
    matching = [tr.get_text(' ', strip=True) for tr in source_inventory.find_all('tr')
                if 'J/ApJS/208/11/table1' in tr.get_text() and '(2798 rows)' in tr.get_text()]
    if len(matching) != 1:
        raise ValueError('Independent CDS native table row inventory unavailable/changed')
    receipt = json.loads((raw / (FILENAME + '.http.json')).read_text())
    preflight = json.loads((work / 'preflight.json').read_text())
    source = raw / FILENAME
    digest = file_sha256(source)
    if digest != receipt['sha256'] or digest != preflight['native_file_sha256'] or source.stat().st_size != preflight['native_file_bytes']:
        raise ValueError('Staged native file differs from its pinned source receipt')
    metadata = {p.name: file_sha256(p) for p in raw.iterdir() if p.name in [
        'overview.html', 'inventory.html', 'columns.html', 'cds-source-inventory.html',
        'urquhart2014-inventory.html', 'urquhart2014-paper.pdf', 'lumsden2013-paper.pdf']}
    plan = {'format': 'starmaps.red-msx-plan.v1', 'created_utc': now(),
            'catalogue_id': 'rms-lumsden2013-irsa-' + digest[:12],
            'source_url': INVENTORY + FILENAME, 'source_bytes': source.stat().st_size,
            'source_sha256': digest, 'source_receipt': receipt,
            'source_inventory_rows': 2798, 'source_inventory_evidence': matching[0],
            'metadata_sha256': metadata, 'conservative_peak_bytes': 32 * 2**20,
            'writer_reserve_bytes': 20 * 2**30,
            'scope': 'Complete IRSA-linked table1 snapshot. Publisher/CDS table2 and later RMS releases are separate products, not claimed acquired here.',
            'identity': 'Exact complete native RMS Name, including component suffix. No Gaia ID or cross-catalogue physical-star association inferred.',
            'source_revision_note': '2013 publication with a content-hash snapshot ID. HTTP mirror modification date is not assumed to be a scientific release date.',
            'selection': 'No sky, GC radius, brightness, class or distance cut in acquisition.',
            'current_default': 'legacy', 'gaia_rendering_unchanged': True}
    durable_json(work / 'plan.json', plan)
    return plan


def build(work=WORK):
    ensure_running(work)
    with (work / '.runner.lock').open('a+') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if (work / 'manifest.json').exists():
            return json.loads((work / 'manifest.json').read_text())
        plan = json.loads((work / 'plan.json').read_text())
        raw = work / 'raw'
        for name, digest in plan['metadata_sha256'].items():
            if file_sha256(raw / name) != digest:
                raise ValueError('Pinned source metadata changed: ' + name)
        for name, digest in PROTECTED.items():
            if file_sha256(ROOT / name) != digest:
                raise ValueError('Protected Current catalogue changed')
        source = raw / FILENAME
        if not source.exists():
            # Only restore the exact small pinned file, never silently adopt a
            # new online revision. Source receipt/version remains immutable.
            partial = source.with_suffix('.txt.part')
            receipt = TapClient(INVENTORY, timeout=40, retries=1).download(
                plan['source_url'], partial, max_bytes=plan['source_bytes'])
            if file_sha256(partial) != plan['source_sha256']:
                raise ValueError('Restored source differs from pinned snapshot')
            partial.replace(source)
            durable_json(raw / 'restoration-receipt.json', receipt)
        if source.stat().st_size != plan['source_bytes'] or file_sha256(source) != plan['source_sha256']:
            raise ValueError('Native snapshot size/SHA changed')
        durable_json(work / 'status.json', {'phase': 'verifying_native_snapshot', 'updated_utc': now()})
        table = parse_native(source, plan)
        if len(table) != plan['source_inventory_rows']:
            raise ValueError('Incomplete native catalogue row count')
        sky = sky_measurements(table, plan['catalogue_id'])
        output = work / 'processed/v1'
        output.mkdir(parents=True, exist_ok=True)
        products = []
        for key, data in [('native', table), ('sky', sky)]:
            ensure_running(work)
            dest = output / (key + '.parquet')
            temp = dest.with_suffix('.parquet.part')
            pq.write_table(data, temp, compression='zstd')
            if not native_equal(data, pq.read_table(temp)):
                raise ValueError('Native/derived values, types, nulls, units or metadata changed on read-back')
            temp.replace(dest)
            products.append({'key': key, 'path': str(dest), 'rows': len(data),
                             'columns': data.num_columns, 'bytes': dest.stat().st_size,
                             'sha256': file_sha256(dest)})
        ensure_running(work)
        temporary = work / 'catalogues.building.duckdb'
        if temporary.exists():
            temporary.unlink()
        with duckdb.connect(str(temporary)) as db:
            create_registry_views(db, output / 'native.parquet', output / 'sky.parquet', plan['catalogue_id'])
            if db.execute('SELECT count(*),count(DISTINCT native_object_id) FROM catalogue_objects').fetchone() != (2798, 2798):
                raise ValueError('Missing or duplicated catalogue identities')
            statuses = dict(db.execute('SELECT distance_status,count(*) FROM distance_measurements GROUP BY 1').fetchall())
            if db.execute('SELECT count(*) FROM distance_measurements WHERE individual_distance_error_kpc IS NOT NULL').fetchone()[0]:
                raise ValueError('Unsupported individual distance uncertainty introduced')
            by_type = dict(db.execute('SELECT Type,count(*) FROM native_rms GROUP BY Type').fetchall())
            positive_by_type = dict(db.execute('SELECT n.Type,count(*) FROM native_rms n JOIN distance_measurements d ON n.Name=d.native_object_id WHERE positive_distance_kpc IS NOT NULL GROUP BY n.Type').fetchall())
            db.execute('CHECKPOINT')
        temporary.replace(work / 'catalogues.duckdb')
        manifest = {'status': 'verified_native_snapshot', 'verified_utc': now(), 'catalogue_id': plan['catalogue_id'],
                    'native_objects': len(table), 'native_fields': len(table.column_names) - 2,
                    'products': products, 'measured_native_bytes': plan['source_bytes'],
                    'native_source_sha256': plan['source_sha256'], 'source_url': plan['source_url'],
                    'source_receipt': plan['source_receipt'], 'source_metadata_sha256': plan['metadata_sha256'],
                    'native_type_counts': by_type, 'native_positive_distance_by_type': positive_by_type,
                    'distance_status_counts': statuses,
                    'native_negative_one_adopted_distances': Counter(table['Dis'].to_pylist())[-1.],
                    'native_zero_adopted_distances': Counter(table['Dis'].to_pylist())[0.],
                    'distinct_encoded_name_bases': len({NAME.fullmatch(n).group(1) for n in table['Name'].to_pylist()}),
                    'independent_fixed_byte_decode_and_exact_readback': True,
                    'individual_distance_uncertainties_reported': False,
                    'per_object_distance_method_reported': False,
                    'near_far_used_as_error_bounds_or_fallback_positions': False,
                    'CCut_interpreted_or_applied': False, 'ICRS_or_XYZ_inferred': False,
                    'gaia_association_or_rendering_performed': False, 'current_default': 'legacy',
                    'limits': 'Catalogue entries include nebulae and ambiguous/evolved populations; not extra independently identified physical stars. Positive adopted distances have unknown individual errors. No native flag, measurement or missing value is replaced.'}
        durable_json(work / 'manifest.json', manifest)
        durable_json(work / 'status.json', {'phase': 'complete', 'updated_utc': now(),
            'native_objects': len(table), 'distance_status_counts': statuses, 'current_default': 'legacy'})
        return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['plan', 'run', 'status', 'stop'])
    action = parser.parse_args().action
    try:
        if action == 'plan':
            print(json.dumps(make_plan(), indent=2))
        elif action == 'run':
            result = build()
            print(json.dumps({k: v for k, v in result.items() if k not in ['products', 'source_receipt', 'source_metadata_sha256']}, indent=2))
        elif action == 'stop':
            (WORK / 'STOP').write_text('User requested stop.\n')
        else:
            result = json.loads((WORK / 'status.json').read_text()) if (WORK / 'status.json').exists() else {'phase': 'not_started'}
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
