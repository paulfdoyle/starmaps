#!/usr/bin/env python3
"""Preserve the complete PS1 RR-Lyrae candidate catalogue and selection tables."""
import argparse
from datetime import datetime, timezone
import fcntl
import json
import math
from pathlib import Path
import sys
from urllib.parse import urlencode

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from astropy.io.votable import parse
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from starmaps.galactic_acquisition import guard, literal, array_native, PROTECTED
from starmaps.gaia_async import durable_json
from starmaps.hipparcos_download import file_sha256
from starmaps.starhorse_download import read_asu, native_equal
from starmaps.tap_client import TapClient

WORK = ROOT / 'datasets/ps1-rrlyrae'
STORE = Path('/Volumes/STARMAP/starmaps-data/catalogues/galactic-catalogues/ps1-rrlyrae-sesar2017')
CAT = 'J/AJ/153/204'
BASE = 'https://vizier.cfa.harvard.edu'
CATALOGUE_ID = 'ps1-rrlyrae-sesar2017-cds'
COUNTS = {'table5': 239044, 'table2': 100, 'table3': 100, 'table4': 100}


def now():
    return datetime.now(timezone.utc).isoformat()


def ready():
    if (WORK / 'STOP').exists() or (WORK / 'scientific-review-blocker.json').exists():
        raise OSError('STOP/scientific blocker present')
    guard(WORK, 4 * 2**20)
    guard(STORE, 256 * 2**20)


def make_plan():
    ready()
    if (WORK / 'plan.json').exists():
        raise ValueError('Pinned plan already exists')
    inventory = BeautifulSoup((WORK / 'raw/inventory.html').read_text(), 'html.parser').get_text(' ', strip=True)
    jobs = []
    widths = {'int': 4, 'short': 2, 'float': 4, 'double': 8}
    for key, rows in COUNTS.items():
        if f'({rows} rows)' not in inventory:
            raise ValueError('Changed native table row inventory')
        path = WORK / 'raw' / (key + '-native-probe.vot')
        native = parse(path).get_first_table()
        fields = [{'name': f.name, 'datatype': f.datatype, 'arraysize': f.arraysize,
                   'unit': str(f.unit) if f.unit is not None else None, 'description': f.description,
                   'precision': f.precision, 'width': f.width, 'ref': f.ref, 'xtype': f.xtype} for f in native.fields]
        if len(native.to_table(use_names_over_ids=True)) != 2 or any(f['datatype'] not in widths for f in fields):
            raise ValueError('Unusable source field probe')
        row_bytes = sum(widths[f['datatype']] for f in fields) + math.ceil(len(fields) / 8)
        params = {'-source': CAT + '/' + key, '-out': ','.join(f['name'] for f in fields),
                  '-out.max': str(rows + 1), '-out.form': 'bin2_64'}
        jobs.append({'table': key, 'rows': rows, 'fields': fields, 'params': params,
                     'byte_cap': math.ceil(row_bytes * (rows + 1) * 1.6) + 128 * 1024})
    plan = {'format': 'starmaps.ps1-rrlyrae-plan.v1', 'created_utc': now(), 'catalogue_id': CATALOGUE_ID,
        'publication_doi': '10.3847/1538-3881/aa661b', 'jobs': jobs,
        'inventory_sha256': file_sha256(WORK / 'raw/inventory.html'),
        'native_upper_bytes': sum(j['byte_cap'] for j in jobs), 'conservative_peak_bytes': 512 * 2**20,
        'source': 'https://cdsarc.cds.unistra.fr/viz-bin/cat/J/AJ/153/204',
        'source_readme': 'https://cdsarc.cds.unistra.fr/viz-bin/ReadMe/J/AJ/153/204?format=html&tex=true',
        'route': 'Documented bounded native BINARY2 exports. Explicitly select all24 published candidate fields plus recno, and all fields in three100-row selection-function tables. CDS-added external display links/Simbad columns are not published measurements and are excluded; their all-column probe returned an inconsistent zero-row table and is retained as a rejected diagnostic.',
        'identity': 'No named source ID is supplied by the native candidate table. Preserve exact native RA/Dec/period positional keys and all original records; recno is only a pinned-snapshot transport locator, never a physical-star ID. No Gaia association inferred.',
        'distance': 'DM native mag is preserved, including extreme negative fitted values. No derived3D positions published here. Note1 gives typical RRab random0.06mag/systematic0.03mag context, not individual errors; RRc moduli may be biased/more uncertain.',
        'classification': '239044 native candidate entries, not239044 confirmed RRab. Native classification scores, photometry, reddening and completeness/purity curves remain distinct. No automatic high-score selection, invented distance error or fitted stream/arm.',
        'current_default': 'legacy', 'gaia_rendering_unchanged': True}
    durable_json(WORK / 'plan.json', plan)
    return plan


def create_registry(db, paths):
    """Keep candidate entries and global calibration distinct from star identities."""
    for key, path in paths.items():
        db.execute(f'CREATE VIEW native_{key} AS SELECT * FROM read_parquet({literal(path)})')
    db.execute(f"""CREATE VIEW catalogue_entries AS SELECT {literal(CATALOGUE_ID)} catalogue_id,
        RAJ2000 native_ra_j2000_deg,DEJ2000 native_dec_j2000_deg,Per native_period_days,
        S3ab native_RRab_score,S3c native_RRc_score,DM native_distance_modulus_mag,
        CAST(NULL AS FLOAT) individual_DM_error_mag FROM native_table5""")
    duplicate_positions = db.execute('SELECT count(*) FROM (SELECT RAJ2000,DEJ2000,count(*) n FROM native_table5 GROUP BY ALL) WHERE n>1').fetchone()[0]
    negative_dm = db.execute('SELECT count(*) FROM native_table5 WHERE DM<=0').fetchone()[0]
    selected = db.execute('SELECT count(*) FROM native_table5 WHERE S3ab>CAST(0.8 AS FLOAT)').fetchone()[0]
    if db.execute('SELECT count(*) FROM native_table5 WHERE RAJ2000 IS NULL OR DEJ2000 IS NULL OR NOT isfinite(RAJ2000) OR NOT isfinite(DEJ2000) OR RAJ2000<0 OR RAJ2000>=360 OR abs(DEJ2000)>90').fetchone()[0]:
        raise ValueError('Invalid native directions')
    return duplicate_positions, negative_dm, selected


def run():
    ready()
    STORE.mkdir(parents=True, exist_ok=True)
    (WORK / 'verified').mkdir(exist_ok=True)
    with (WORK / '.runner.lock').open('a+') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if (WORK / 'manifest.json').exists():
            return
        plan = json.loads((WORK / 'plan.json').read_text())
        if file_sha256(WORK / 'raw/inventory.html') != plan['inventory_sha256']:
            raise ValueError('Pinned source inventory changed')
        for path, digest in PROTECTED.items():
            if file_sha256(ROOT / path) != digest:
                raise ValueError('Protected Current catalogue changed')
        products = []
        for job in plan['jobs']:
            ready()
            key = job['table']
            proof = WORK / 'verified' / (key + '.json')
            if proof.exists():
                product = json.loads(proof.read_text())
                if Path(product['path']).stat().st_size != product['parquet_bytes']:
                    raise ValueError('Sealed native product changed')
                products.append(product)
                continue
            native = STORE / (key + '.vot')
            receipt_path = native.with_suffix('.vot.http.json')
            if not native.exists():
                info = TapClient(BASE, timeout=120, retries=1).download(BASE + '/viz-bin/votable?' + urlencode(job['params']), native, max_bytes=job['byte_cap'])
                durable_json(receipt_path, {'params': job['params'], 'http': info})
            receipt = json.loads(receipt_path.read_text())
            if receipt['params'] != job['params'] or receipt['http']['sha256'] != file_sha256(native):
                raise ValueError('Changed native export checkpoint')
            table, fields = read_asu(native, catalogue=CAT + '/' + key, ivoid='ivo://cds.vizier/j/aj/153/204')
            if len(table) != job['rows'] or table.colnames != [f['name'] for f in job['fields']]:
                raise ValueError('Incomplete published candidate/selection table')
            if np.ma.getmaskarray(table['recno']).any() or not np.array_equal(np.sort(np.asarray(table['recno'])), np.arange(1, job['rows'] + 1)):
                raise ValueError('Missing/duplicated native record locators')
            arrays = [array_native(table[f['name']]) for f in fields]
            for f, pinned in zip(fields, job['fields']):
                if any(f[k] != pinned[k] for k in ['name', 'datatype', 'arraysize', 'unit']):
                    raise ValueError('Changed native field type/unit/width')
            schema = pa.schema([pa.field(f['name'], a.type, metadata={
                'native_field_json': json.dumps(pinned, sort_keys=True), 'native_unit_json': json.dumps(f['unit'])})
                for f, a, pinned in zip(fields, arrays, job['fields'])], metadata={
                'catalogue_id': CATALOGUE_ID, 'source_table': CAT + '/' + key, 'publication_doi': plan['publication_doi'],
                'source_receipt_json': json.dumps(receipt, sort_keys=True), 'source_metadata_json': json.dumps(table.meta, sort_keys=True),
                'identity': plan['identity'], 'distance': plan['distance'], 'classification': plan['classification']})
            arrow = pa.Table.from_arrays(arrays, schema=schema)
            dest = STORE / (key + '.parquet')
            temporary = dest.with_suffix('.parquet.part')
            ready()
            pq.write_table(arrow, temporary, compression='zstd')
            if not native_equal(arrow, pq.read_table(temporary)):
                raise ValueError('Native values/types/masks/units/metadata changed on read-back')
            temporary.replace(dest)
            product = {'table': key, 'rows': len(table), 'columns': table.colnames, 'path': str(dest),
                'parquet_bytes': dest.stat().st_size, 'sha256': file_sha256(dest), 'native_receipt': receipt}
            durable_json(proof, product)
            products.append(product)
            durable_json(WORK / 'status.json', {'phase': 'acquiring_and_verifying', 'updated_utc': now(),
                'verified_tables': len(products), 'planned_tables': len(plan['jobs'])})
        target = WORK / 'catalogues.building.duckdb'
        if target.exists():
            target.unlink()
        with duckdb.connect(str(target)) as db:
            duplicate_positions, negative_dm, selected = create_registry(db, {p['table']: p['path'] for p in products})
            db.execute('CHECKPOINT')
        target.replace(WORK / 'catalogues.duckdb')
        manifest = {'status': 'verified_native_candidate_measurements', 'verified_utc': now(), 'catalogue_id': CATALOGUE_ID,
            'products': products, 'rows_by_table': COUNTS, 'candidate_rows': COUNTS['table5'],
            'duplicate_native_direction_groups_for_review': duplicate_positions,
            'native_nonpositive_distance_moduli_retained': negative_dm,
            'native_encoded_RRab_score_gt_0p8_rows': selected,
            'native_bytes': sum(p['native_receipt']['http']['bytes'] for p in products),
            'all_native_values_types_masks_units_metadata_exact': True,
            'individual_DM_errors_unreported_and_null': True, 'native_named_ID_not_provided': True,
            'Gaia_crossmatch_or_derived_3D_positions_or_rendering_performed': False, 'current_default': 'legacy',
            'limits': plan['classification'] + ' ' + plan['identity'] + ' ' + plan['distance']}
        durable_json(WORK / 'manifest.json', manifest)
        durable_json(WORK / 'status.json', {'phase': 'complete', 'updated_utc': now(),
            'candidate_rows': COUNTS['table5'], 'native_bytes': manifest['native_bytes'], 'current_default': 'legacy'})


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['plan', 'run', 'status', 'stop'])
    action = parser.parse_args().action
    try:
        if action == 'plan':
            result = make_plan()
            print(json.dumps({k: v for k, v in result.items() if k != 'jobs'}, indent=2))
        elif action == 'run':
            run()
        elif action == 'stop':
            (WORK / 'STOP').write_text('User requested stop.\n')
        else:
            print((WORK / 'status.json').read_text() if (WORK / 'status.json').exists() else '{"phase":"not_started"}')
    except ValueError as error:
        durable_json(WORK / 'scientific-review-blocker.json', {'error': str(error), 'updated_utc': now()})
        raise
