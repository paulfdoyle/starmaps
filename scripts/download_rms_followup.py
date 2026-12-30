#!/usr/bin/env python3
"""Complete, checkpointed RMS2014 measurement tables on the external disk."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import fcntl
import json
from pathlib import Path
import shutil
import sys
from urllib.parse import urlencode

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from astropy.coordinates import SkyCoord
from astropy import units as u
from astropy.io.votable import parse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from starmaps.galactic_acquisition import guard, literal, array_native, PROTECTED
from starmaps.gaia_async import durable_json
from starmaps.hipparcos_download import file_sha256
from starmaps.starhorse_download import read_asu, native_equal
from starmaps.tap_client import TapClient

WORK = ROOT / 'datasets/rms-followup'
STORE = Path('/Volumes/STARMAP/starmaps-data/catalogues/galactic-catalogues/rms-urquhart2014')
BASE = 'https://vizier.cfa.harvard.edu'
CAT = 'J/MNRAS/437/1791'
CATALOGUE_ID = 'rms-urquhart2014-cds'


def now():
    return datetime.now(timezone.utc).isoformat()


def ready(work=WORK, store=STORE):
    if (work / 'STOP').exists() or (work / 'scientific-review-blocker.json').exists():
        raise OSError('STOP/scientific blocker present; preserve checkpoints')
    guard(work, 4 * 2**20)
    guard(store, 32 * 2**20)


def make_plan():
    ready()
    if (WORK / 'plan.json').exists():
        raise ValueError('Pinned plan already exists')
    preflight = json.loads((WORK / 'transfer-preflight.json').read_text())
    plan = {**preflight, 'format': 'starmaps.rms-followup-plan.v1', 'created_utc': now(),
            'store': str(STORE), 'catalogue_id': CATALOGUE_ID,
            'working_reserve_bytes': 20 * 2**30, 'conservative_peak_bytes': 32 * 2**20,
            'source_inventory': 'datasets/red-msx/raw/urquhart2014-inventory.html',
            'source_review': 'datasets/red-msx/distance-method-review.json',
            'publication_doi': '10.1093/mnras/stt2006', 'current_default': 'legacy',
            'scope': 'Three complete native parameter tables; no spectral plots, no spatial/quality sampling.'}
    durable_json(WORK / 'plan.json', plan)
    return plan


def verify_locators(table, expected):
    record = table['recno']
    if np.ma.getmaskarray(record).any() or not np.array_equal(np.sort(np.asarray(record)), np.arange(1, expected + 1)):
        raise ValueError('Missing/duplicate/out-of-range transport record locators')


def convert(item, plan):
    ready()
    key = item['table']
    proof = WORK / 'verified' / (key + '.json')
    if proof.exists():
        result = json.loads(proof.read_text())
        if Path(result['path']).stat().st_size != result['parquet_bytes']:
            raise ValueError('Sealed product changed')
        return result
    native = STORE / (key + '.vot')
    receipt_path = native.with_suffix('.vot.http.json')
    params = {'-source': CAT + '/' + key, '-out.all': '1',
              '-out.max': str(item['rows'] + 1), '-out.form': 'bin2_64'}
    if not native.exists():
        ready()
        receipt = TapClient(BASE, timeout=60, retries=1).download(
            BASE + '/viz-bin/votable?' + urlencode(params), native, max_bytes=item['byte_cap'])
        durable_json(receipt_path, {'params': params, 'http': receipt})
    receipt = json.loads(receipt_path.read_text())
    if receipt['params'] != params or receipt['http']['sha256'] != file_sha256(native):
        raise ValueError('Changed native export or parameters')
    if b'<BINARY2' not in native.read_bytes():
        raise ValueError('Explicit native BINARY2 null flags required')
    table, metadata = read_asu(native, catalogue=CAT + '/' + key, ivoid='ivo://cds.vizier/j/mnras/437/1791')
    if len(table) != item['rows'] or table.colnames != [f['name'] for f in item['schema']]:
        raise ValueError('Incomplete native table/field inventory')
    verify_locators(table, item['rows'])
    fields = parse(native).get_first_table().fields
    arrays = [array_native(table[f.name]) for f in fields]
    arrow_fields = []
    for pinned, field, array in zip(item['schema'], fields, arrays):
        actual = {'name': field.name, 'datatype': field.datatype, 'arraysize': field.arraysize,
                  'unit': str(field.unit) if field.unit is not None else None}
        if any(actual[k] != pinned[k] for k in actual):
            raise ValueError('Changed native type/width/unit')
        source = {**pinned, 'xtype': field.xtype, 'ref': field.ref,
                  'origin': 'CDS computed' if field.name in ['_RA.icrs', '_DE.icrs'] else
                  'transport locator' if field.name == 'recno' else 'native catalogue export'}
        arrow_fields.append(pa.field(field.name, array.type, metadata={
            'native_field_json': json.dumps(source, sort_keys=True),
            'native_unit_json': json.dumps(actual['unit'])}))
    schema = pa.schema(arrow_fields, metadata={
        'catalogue_id': CATALOGUE_ID, 'source_table': CAT + '/' + key,
        'publication_doi': plan['publication_doi'], 'source_receipt_json': json.dumps(receipt, sort_keys=True),
        'source_metadata_json': json.dumps(table.meta, sort_keys=True),
        'source_field_descriptions': json.dumps(metadata, sort_keys=True),
        'distance': 'Dist,Dnear,Dfar,Rgc native kpc; Z native pc. Individual distance errors not reported, never filled.',
        'identity': 'recno is a transport locator, never a star ID. MSX labels, spectral components and complex centres are separate.',
        'quality': 'Native distance-solution question marks retained. No inferred near/far solution or synthetic members.',
        'logL_note': 'Native column name logL and unit solLum retained. Publication Table2 labels this logarithmic luminosity; no conversion to linear luminosity is made.'})
    arrow = pa.Table.from_arrays(arrays, schema=schema)
    target = STORE / (key + '.parquet')
    temporary = target.with_suffix('.parquet.part')
    ready()
    pq.write_table(arrow, temporary, compression='zstd')
    if not native_equal(arrow, pq.read_table(temporary)):
        raise ValueError('Native values/types/nulls/metadata changed on read-back')
    temporary.replace(target)
    result = {'table': key, 'rows': len(table), 'columns': len(table.colnames), 'path': str(target),
              'parquet_bytes': target.stat().st_size, 'sha256': file_sha256(target), 'native_receipt': receipt,
              'all_native_values_types_masks_units_metadata_exact': True, 'verified_utc': now()}
    durable_json(proof, result)
    return result


def create_registry(db, paths):
    for key, path in paths.items():
        db.execute(f'CREATE VIEW native_{key} AS SELECT * FROM read_parquet({literal(path)})')
    db.execute(f"""CREATE VIEW catalogue_objects AS
        SELECT {literal(CATALOGUE_ID)} catalogue_id,'MSX source label' object_kind,rtrim(MSX) native_object_id
        FROM (SELECT MSX FROM native_table1 UNION SELECT MSX FROM native_table3)
        UNION ALL SELECT {literal(CATALOGUE_ID)},'star-forming complex',rtrim(Gname) FROM native_table2""")
    db.execute("""CREATE VIEW spectral_line_measurements AS
        SELECT * FROM native_table1""")
    db.execute("""CREATE VIEW distance_measurements AS
        SELECT 'MSX source label' object_kind,rtrim(MSX) native_object_id,
            Dist native_distance_kpc,Dnear native_near_kpc,Dfar native_far_kpc,
            n_Dist native_solution_flag,
            contains(coalesce(n_Dist,''),'?') lower_confidence_flag,
            CASE WHEN isfinite(Dist) AND Dist>0 THEN Dist ELSE NULL END positive_distance_kpc,
            CAST(NULL AS FLOAT) individual_distance_error_kpc,Z native_height_pc,Rgc native_Rgc_kpc
        FROM native_table3""")
    db.execute("""CREATE VIEW complex_measurements AS
        SELECT *,CAST(NULL AS FLOAT) individual_distance_error_kpc FROM native_table2""")


def run():
    ready()
    STORE.mkdir(parents=True, exist_ok=True)
    (WORK / 'verified').mkdir(exist_ok=True)
    with (WORK / '.runner.lock').open('a+') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if (WORK / 'manifest.json').exists():
            return json.loads((WORK / 'manifest.json').read_text())
        plan = json.loads((WORK / 'plan.json').read_text())
        if file_sha256(ROOT / plan['source_inventory']) != plan['inventory_sha256']:
            raise ValueError('Pinned native inventory changed')
        for path, digest in PROTECTED.items():
            if file_sha256(ROOT / path) != digest:
                raise ValueError('Protected Current catalogue changed')
        products = []
        for item in plan['items']:
            products.append(convert(item, plan))
            durable_json(WORK / 'status.json', {'phase': 'acquiring_and_verifying', 'updated_utc': now(),
                'verified_tables': len(products), 'planned_tables': 3,
                'native_bytes': sum(p['native_receipt']['http']['bytes'] for p in products)})
        target = WORK / 'catalogues.building.duckdb'
        if target.exists():
            target.unlink()
        with duckdb.connect(str(target)) as db:
            create_registry(db, {p['table']: p['path'] for p in products})
            counts = dict(db.execute('SELECT object_kind,count(*) FROM catalogue_objects GROUP BY 1').fetchall())
            if db.execute('SELECT count(*) FROM (SELECT object_kind,native_object_id,count(*) n FROM catalogue_objects GROUP BY ALL) WHERE n<>1').fetchone()[0]:
                raise ValueError('Duplicate within-catalogue object identities')
            flags = dict(db.execute("SELECT coalesce(rtrim(n_Dist),'native null'),count(*) FROM native_table3 GROUP BY 1").fetchall())
            positives = db.execute('SELECT count(*) FROM distance_measurements WHERE positive_distance_kpc IS NOT NULL').fetchone()[0]
            # Independently verify the CDS-computed ICRS auxiliary coordinates,
            # without changing original Galactic directions or source values.
            angular = {}
            for name in ['table2', 'table3']:
                data = db.execute(f'SELECT GLON,GLAT,"_RA.icrs","_DE.icrs" FROM native_{name}').fetchnumpy()
                native_gal = SkyCoord(l=data['GLON'] * u.deg, b=data['GLAT'] * u.deg, frame='galactic')
                calculated = SkyCoord(ra=data['_RA.icrs'] * u.deg, dec=data['_DE.icrs'] * u.deg, frame='icrs').galactic
                max_error = float(native_gal.separation(calculated).arcsec.max())
                if max_error > 1.:
                    raise ValueError('CDS auxiliary coordinates disagree with native Galactic directions')
                angular[name] = max_error
            db.execute('CHECKPOINT')
        target.replace(WORK / 'catalogues.duckdb')
        manifest = {'status': 'verified_native_measurements', 'verified_utc': now(), 'catalogue_id': CATALOGUE_ID,
            'products': products, 'rows_by_table': {p['table']: p['rows'] for p in products},
            'native_bytes': sum(p['native_receipt']['http']['bytes'] for p in products),
            'distinct_objects_by_kind': counts, 'native_solution_flags': flags,
            'positive_native_distance_solutions': positives, 'max_auxiliary_direction_error_arcsec': angular,
            'individual_distance_errors_unreported_and_null': True,
            'logL_native_unit_label_discrepancy_preserved': True,
            'no_crossmatch_or_complex_distance_fill_or_rendering': True, 'current_default': 'legacy',
            'limits': 'MSX beam/source labels, repeated spectral measurements, distance solutions and averaged complexes are not extra independent stars. Native N does not authorize synthetic members. No global typical uncertainty is assigned to individual objects.'}
        durable_json(WORK / 'manifest.json', manifest)
        durable_json(WORK / 'status.json', {'phase': 'complete', 'updated_utc': now(),
            'rows_by_table': manifest['rows_by_table'], 'native_bytes': manifest['native_bytes'], 'current_default': 'legacy'})
        return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['plan', 'run', 'status', 'stop'])
    action = parser.parse_args().action
    try:
        if action == 'plan':
            print(json.dumps(make_plan(), indent=2))
        elif action == 'run':
            result = run()
            print(json.dumps({k: v for k, v in result.items() if k != 'products'}, indent=2))
        elif action == 'stop':
            (WORK / 'STOP').write_text('User requested stop.\n')
        else:
            print((WORK / 'status.json').read_text() if (WORK / 'status.json').exists() else '{"phase":"not_started"}')
    except ValueError as error:
        durable_json(WORK / 'scientific-review-blocker.json', {'error': str(error), 'updated_utc': now()})
        raise
