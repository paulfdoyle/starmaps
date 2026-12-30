"""Acquire the complete Gaia DR4 very-bright product and a labelled sky-only adapter."""

import json
import os
from pathlib import Path
import shutil
import tempfile

import numpy as np
import pyarrow as pa
import pyarrow.ipc as ipc
import pyarrow.parquet as pq
from astropy import units as u
from astropy.table import Table

from starmaps.catalog_download import ROOT, assert_table_roundtrip, utc_now
from starmaps.catalogue_sources import DEFAULT_COLLECTION, select_catalogue
from starmaps.gaia_download import read_result
from starmaps.hipparcos_download import file_sha256
from starmaps.normalized_catalog import photometric_scope, native_values
from starmaps.orion_review import LookupParser
from starmaps.tap_client import TapClient

TABLE = 'gaiadr4.bright_source_astrometry'
LOOKUP_URL = 'https://gea.esac.esa.int/archive/documentation/GDR4/Data_processing/chap_vbs/sec_vbs_stars/'
DOC_URL = 'https://gea.esac.esa.int/archive/documentation/GDR4/Gaia_archive/chap_datamodel/sec_dm_bright_stars/ssec_dm_bright_source_astrometry.html'
ALIAS = {'6053808308391810048': '6053808308391809920'}
TAP_URL = 'https://gea.esac.esa.int/tap-server/tap'
WORK = ROOT/'data/raw/in-progress/gaia-dr4-vbs'
OUTPUT = ROOT/'data/raw/candidates/gaia-dr4-vbs'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def lookup_rows(html):
    parser = LookupParser()
    parser.feed(html)
    rows = {}
    for row in parser.rows:
        if len(row) == 7 and row[5].isdigit():
            key = str(int(row[5]))
            require(key not in rows, 'Duplicate identity in VBS lookup')
            rows[key] = {'hip_id': row[1], 'name': row[2], 'lookup_spectrum': row[3],
                         'estimated_g_from_hipparcos': float(row[4]), 'solution_label': row[6]}
    require(bool(rows), 'Empty VBS identity lookup')
    return rows


def validate_native(table, schema, expected_ids):
    names = {name.lower(): name for name in table.colnames}
    other = {name.lower(): name for name in schema.colnames}
    require(list(names) == list(other), 'VBS schema columns changed')
    for key, name in names.items():
        left, right = table[name], schema[other[key]]
        require(left.dtype.kind == right.dtype.kind, f'VBS datatype changed: {key}')
        require(left.unit == right.unit, f'VBS unit changed: {key}')
        if left.dtype.kind in 'iuf':
            require(np.isfinite(np.asarray(left)[~np.ma.getmaskarray(left)]).all(), f'Nonfinite native {key}')
    for key, expected in {'ra': 'deg', 'dec': 'deg', 'ref_epoch': 'yr', 'parallax': 'mas',
                           'parallax_error': 'mas', 'pmra': 'mas/yr', 'pmdec': 'mas/yr'}.items():
        require(table[names[key]].unit is not None and table[names[key]].unit.to(u.Unit(expected)) == 1,
                f'Wrong physical unit scale: {key}')
    ids = table[names['source_id']]
    require(ids.dtype.kind in 'iu' and not np.ma.getmaskarray(ids).any(), 'Invalid VBS IDs')
    actual = [str(int(value)) for value in ids]
    require(all(int(value) > 0 for value in actual) and len(set(actual)) == len(actual), 'Duplicate or nonpositive VBS ID')
    require(set(actual) == set(expected_ids), 'Incomplete VBS identity membership')
    ra, dec = table[names['ra']], table[names['dec']]
    require(not np.ma.getmaskarray(ra).any() and not np.ma.getmaskarray(dec).any(), 'Missing VBS direction')
    require(np.all((ra >= 0) & (ra < 360)) and np.all((dec >= -90) & (dec <= 90)), 'Invalid VBS direction')
    require(np.all(table[names['ref_epoch']] == 2017.5), 'Unexpected native reference epoch')
    return names


def scalar(value):
    if np.ma.is_masked(value): return None
    return value.item() if isinstance(value, np.generic) else value


def validate_completeness(table, schema, lookup, count_before, count_after):
    require(len(count_before) == len(count_after) == 1
            and int(count_before['n'][0]) == int(count_after['n'][0]) == len(table) == len(lookup) == 49,
            'Incomplete or changed full VBS product; expected documented 49 rows')
    require(len(table.colnames) == len(schema.colnames) == 62,
            'Incomplete VBS native schema; expected 62 fields')


def runtime_rows(table, names, lookup, hip_records):
    result = []
    for row in table:
        source_id = str(int(row[names['source_id']]))
        identity = lookup[source_id]
        alias = ALIAS.get(source_id)
        hip_id = identity['hip_id']
        hip = hip_records.get(int(hip_id)) if hip_id.isdigit() else None
        require(alias is not None or hip is not None, f'Missing exact Hipparcos fallback identity: {hip_id}')
        photometry = None
        if hip is not None and hip['Vmag'] is not None:
            require(np.isfinite(hip['Vmag']), 'Nonfinite fallback photometry')
            photometry = {'value': hip['Vmag'], 'unit': 'mag', 'band': 'JohnsonV',
                          'source': 'Hipparcos ESA1997', 'source_id': hip_id, 'field': 'Vmag',
                          'scope': photometric_scope(hip['CombMag'])[0], 'statistic': 'catalogue_value',
                          'role': 'fallback', 'observation_epoch': None,
                          'variability_flag': hip['VarFlag']}
        require(alias is not None or photometry is not None, f'Missing fallback V: {hip_id}')
        result.append({'source_id': source_id, 'source_product': TABLE,
                       'source_key': 'gaia/DR4/bright_source_astrometry/'+source_id,
                       'hip_id': hip_id, 'name': identity['name'], 'alias_of': alias,
                       'ra_deg': scalar(row[names['ra']]), 'dec_deg': scalar(row[names['dec']]),
                       'ref_epoch_jyear': scalar(row[names['ref_epoch']]), 'frame': 'ICRS', 'epoch_scale': 'TCB',
                       'matched_source_id': None if scalar(row[names['matched_source_id']]) in (None, 0)
                           else str(int(row[names['matched_source_id']])),
                       'native_parallax_mas': scalar(row[names['parallax']]),
                       'astrometric_params': int(row[names['astrometric_params']]),
                       'approved_distance_pc': None, 'distance_policy': 'sky_only_no_approved_distance_v1',
                       'photometry': photometry,
                       'fallback_spectrum': None if hip is None else hip['SpType'],
                       'fallback_bv': None if hip is None else hip['B-V']})
    return sorted(result, key=lambda row: int(row['source_id']))


def _query(client, work, name, query):
    path = work/(name+'.vot')
    metadata = path.with_suffix('.source.json')
    if not path.exists():
        info = client.sync(query, path, maxrec=101, max_bytes=4*1024*1024)
        metadata.write_text(json.dumps({'query': query, 'http': info}, indent=2)+'\n')
    saved = json.loads(metadata.read_text())
    require(saved['query'] == query and file_sha256(path) == saved['http']['sha256'], 'Changed VBS checkpoint/query')
    return read_result(path)


def _document(client, work, name, url):
    path = work/name
    metadata = path.with_suffix('.source.json')
    if not path.exists():
        info = client.download(url, path, max_bytes=2*1024*1024)
        metadata.write_text(json.dumps(info, indent=2)+'\n')
    saved = json.loads(metadata.read_text())
    require(saved['url'] == url and file_sha256(path) == saved['sha256'], 'Changed VBS documentation checkpoint')
    return path


def create_snapshot(work=WORK, output=OUTPUT, collection=DEFAULT_COLLECTION, client=None):
    work, output = Path(work), Path(output)
    work.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    client = client or TapClient(TAP_URL, timeout=60, retries=2)
    count_before, _ = _query(client, work, 'count-before', f'SELECT COUNT(*) AS n FROM {TABLE}')
    schema, schema_meta = _query(client, work, 'schema', f'SELECT TOP 0 * FROM {TABLE}')
    table, metadata = _query(client, work, 'full', f'SELECT * FROM {TABLE}')
    lookup_path = _document(client, work, 'lookup.html', LOOKUP_URL)
    _document(client, work, 'documentation.html', DOC_URL)
    lookup = lookup_rows(lookup_path.read_text())
    count_after, _ = _query(client, work, 'count-after', f'SELECT COUNT(*) AS n FROM {TABLE}')
    validate_completeness(table, schema, lookup, count_before, count_after)
    names = validate_native(table, schema, lookup)
    hip_source = select_catalogue('hipparcos-1997', collection)
    normalized = Path(hip_source['normalized'])
    hip_manifest = json.loads((normalized/'manifest.json').read_text())
    info = hip_manifest['tables']['source_measurements']
    hip_path = normalized/info['file']
    require(file_sha256(hip_path) == info['sha256'], 'Changed native Hipparcos table')
    hip_ids = [int(value['hip_id']) for value in lookup.values() if value['hip_id'].isdigit()]
    hip_table = pq.read_table(hip_path, filters=[('HIP', 'in', hip_ids)])
    for name in ('Vmag', 'B-V'):
        require(hip_table.schema.field(name).metadata[b'unit'] == b'mag', 'Wrong Hipparcos colour/photometry unit')
    hip = {int(row['HIP']): row for row in hip_table.to_pylist()}
    require(set(hip) == set(hip_ids), 'Incomplete Hipparcos fallback table')
    rows = runtime_rows(table, names, lookup, hip)
    table.meta['starmaps_acquisition'] = {'table': TABLE, 'query': f'SELECT * FROM {TABLE}', 'frame': 'ICRS',
        'epoch_scale': 'TCB', 'selection': 'Full product; no magnitude/distance filters', 'native_fields': len(table.colnames)}
    from hashlib import sha256
    key = sha256(('native-arrow-v2'+file_sha256(work/'full.vot')+file_sha256(lookup_path)+info['sha256']).encode()).hexdigest()[:16]
    destination = output/('gaia-dr4-vbs-v2-'+key)
    if destination.exists():
        verify_snapshot(destination)
        return destination
    with tempfile.TemporaryDirectory(prefix='.vbs-staging-', dir=output) as temporary:
        stage = Path(temporary)
        for path in work.iterdir():
            if path.is_file() and not path.name.endswith('.part'): shutil.copy2(path, stage/path.name)
        table.write(stage/'native.ecsv.gz', format='ascii.ecsv')
        assert_table_roundtrip(table, Table.read(stage/'native.ecsv.gz', format='ascii.ecsv'))
        arrays = [native_values(table, name) for name in table.colnames]
        fields = [pa.field(name, array.type, metadata={
            'unit': str(table[name].unit) if table[name].unit is not None else '1',
            'description': table[name].description or '',
            'source_metadata_json': json.dumps(table[name].meta, sort_keys=True)})
            for name, array in zip(table.colnames, arrays)]
        arrow = pa.Table.from_arrays(arrays, schema=pa.schema(fields, metadata={
            'format': 'starmaps.native-source', 'source_table': TABLE, 'frame': 'ICRS', 'epoch_scale': 'TCB',
            'source_metadata_json': json.dumps(table.meta, sort_keys=True)}))
        with ipc.new_file(stage/'native.arrow', arrow.schema) as writer: writer.write_table(arrow)
        (stage/'lookup.json').write_text(json.dumps({'rows': lookup,
            'units': {'estimated_g_from_hipparcos': 'mag'},
            'note': 'Published G estimates derived from Hipparcos; not measured Gaia G; not used for display brightness'}, indent=2)+'\n')
        pq.write_table(hip_table, stage/'hipparcos-native.parquet')
        require(hip_table.equals(pq.read_table(stage/'hipparcos-native.parquet'), check_metadata=True), 'Hipparcos round trip changed metadata')
        payload = {'format': 'starmaps.sky-supplement', 'version': 1, 'source_product': TABLE,
                   'frame': 'ICRS', 'epoch_scale': 'TCB',
                   'units': {'ra_deg': 'deg', 'dec_deg': 'deg', 'ref_epoch_jyear': 'yr',
                             'native_parallax_mas': 'mas', 'approved_distance_pc': 'pc', 'fallback_bv': 'mag'},
                   'rows': rows}
        (stage/'sky-records.json').write_text(json.dumps(payload, indent=2, allow_nan=False)+'\n')
        manifest = {'format': 'starmaps.gaia-vbs-snapshot', 'version': 2, 'status': 'verified_sky_supplement',
                    'created_utc': utc_now(), 'source_table': TABLE, 'native_rows': len(table), 'native_fields': len(table.colnames),
                    'distinct_targets': len(rows)-len(ALIAS), 'alias_rows': ALIAS,
                    'identity_source': LOOKUP_URL, 'documentation_url': DOC_URL,
                    'field_metadata': metadata, 'schema_metadata': schema_meta,
                    'hipparcos_source_manifest_sha256': hip_source['normalized_manifest_sha256'],
                    'hipparcos_native_sha256': info['sha256'],
                    'distance_policy': 'sky_only_no_approved_distance_v1',
                    'photometry_policy': 'Unchanged Hipparcos Johnson V fallback; not measured or transformed Gaia G',
                    'checks': {'counts_before_after': [int(count_before['n'][0]), int(count_after['n'][0])],
                               'independent_exact_id_membership': True, 'native_ecsv_roundtrip': True,
                               'hipparcos_parquet_roundtrip': True},
                    'files': {p.name: {'sha256': file_sha256(p), 'bytes': p.stat().st_size} for p in stage.iterdir()}}
        (stage/'manifest.json').write_text(json.dumps(manifest, indent=2, allow_nan=False)+'\n')
        verify_snapshot(stage)
        os.rename(stage, destination)
    return destination


def verify_snapshot(path):
    path = Path(path)
    manifest = json.loads((path/'manifest.json').read_text())
    require(manifest['format'] == 'starmaps.gaia-vbs-snapshot' and manifest['version'] == 2
            and manifest['status'] == 'verified_sky_supplement', 'Unverified VBS snapshot/version')
    require(manifest['source_table'] == TABLE and manifest['native_rows'] == 49
            and manifest['native_fields'] == 62 and manifest['distinct_targets'] == 48
            and manifest['alias_rows'] == ALIAS, 'Incomplete VBS manifest')
    require({'full.vot', 'schema.vot', 'count-before.vot', 'count-after.vot', 'lookup.html',
             'lookup.json', 'documentation.html', 'native.ecsv.gz', 'native.arrow',
             'hipparcos-native.parquet', 'sky-records.json'} <= set(manifest['files']),
            'Missing native VBS evidence')
    for name, info in manifest['files'].items():
        require(Path(name).name == name and file_sha256(path/name) == info['sha256']
                and (path/name).stat().st_size == info['bytes'], 'VBS snapshot integrity failed: '+name)
    native, _ = read_result(path/'full.vot')
    schema, _ = read_result(path/'schema.vot')
    lookup = lookup_rows((path/'lookup.html').read_text())
    count_before, _ = read_result(path/'count-before.vot')
    count_after, _ = read_result(path/'count-after.vot')
    validate_completeness(native, schema, lookup, count_before, count_after)
    names = validate_native(native, schema, lookup)
    restored = Table.read(path/'native.ecsv.gz', format='ascii.ecsv')
    # Acquisition metadata is appended deliberately; every native column must agree.
    original_meta = dict(restored.meta)
    acquisition = original_meta.pop('starmaps_acquisition', None)
    require(original_meta == native.meta and acquisition == {'table': TABLE, 'query': f'SELECT * FROM {TABLE}',
            'frame': 'ICRS', 'epoch_scale': 'TCB', 'selection': 'Full product; no magnitude/distance filters',
            'native_fields': len(native.colnames)}, 'Native table source metadata changed')
    native.meta = restored.meta.copy()
    assert_table_roundtrip(native, restored)
    with ipc.open_file(path/'native.arrow') as reader:
        arrow = reader.read_all()
    require(arrow.num_rows == len(native) and arrow.column_names == native.colnames, 'Incomplete native Arrow data')
    for name in native.colnames:
        require(arrow[name].combine_chunks().equals(native_values(native, name)), 'Native Arrow values or masks changed: '+name)
        require(arrow.schema.field(name).metadata[b'unit'].decode() == (str(native[name].unit) if native[name].unit is not None else '1'),
                'Native Arrow unit changed: '+name)
        require(json.loads(arrow.schema.field(name).metadata[b'source_metadata_json']) == native[name].meta,
                'Native Arrow metadata changed: '+name)
    require(json.loads(arrow.schema.metadata[b'source_metadata_json']) == restored.meta, 'Native Arrow table metadata changed')
    hip = {int(row['HIP']): row for row in pq.read_table(path/'hipparcos-native.parquet').to_pylist()}
    expected = runtime_rows(native, names, lookup, hip)
    payload = json.loads((path/'sky-records.json').read_text())
    require(payload['rows'] == expected and len(expected) == manifest['native_rows'] == 49,
            'Incomplete or changed VBS runtime rows')
    return manifest


def register_snapshot(path, collection=DEFAULT_COLLECTION):
    path, collection = Path(path).resolve(), Path(collection)
    manifest = verify_snapshot(path)
    value = json.loads(collection.read_text())
    descriptor = {'id': path.name, 'manifest': str(path/'manifest.json'),
                  'manifest_sha256': file_sha256(path/'manifest.json')}
    supplements = value.setdefault('sky_supplements', {})
    require('gaia-dr4' not in supplements or supplements['gaia-dr4'] == descriptor,
            'A VBS supplement is already registered; preserve it and use a new collection version')
    supplements['gaia-dr4'] = descriptor
    require(value['active_app_default'] == 'legacy', 'Current must remain default')
    with tempfile.NamedTemporaryFile(mode='w', dir=collection.parent, delete=False, prefix='.vbs-collection-') as stream:
        temporary = Path(stream.name)
        stream.write(json.dumps(value, indent=2)+'\n')
    os.replace(temporary, collection)
    return manifest
