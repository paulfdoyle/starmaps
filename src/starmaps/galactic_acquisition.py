"""Unattended acquisition of pinned published StarHorse products, without sky cuts.

Raw files remain authoritative. Only sealed, read-back-verified products enter
the supplementary database; source identities and measurement rows are separate.
"""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import threading
import time

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import requests
from astropy.io import fits
from astropy.table import Table
from bs4 import BeautifulSoup

from starmaps.gaia_async import durable_json
from starmaps.hipparcos_download import file_sha256
from starmaps.starhorse_download import native_equal

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / 'datasets/galactic-acquisition'
VOLUME = Path('/Volumes/STARMAP')
STORE = VOLUME / 'starmaps-data/catalogues/galactic-catalogues'
GIB = 2**30
RESERVE = 20 * GIB
BLOCK = 2**20
S3 = 'https://s3.data.aip.de:9000/'
SH21 = S3 + 'sh21/sh_edr3_2021_v1.2.parq/'
LISTS = {'starhorse2021': S3 + 'sh21/list-parquet.txt',
         'spectro2023': S3 + 'shaqueiroz2023/list.txt'}
PAGES = {'starhorse2021': 'https://data.aip.de/projects/starhorse2021.html',
         'spectro2023': 'https://data.aip.de/projects/aqueiroz2023.html',
         'starhorse2021-model': 'https://gaia.aip.de/metadata/gaiaedr3_contrib/starhorse/'}
EDGES = np.array([0., .3, 1., 3., 6., 10., 16., 25., 50., np.inf])
PROTECTED = {'data/processed/catalogue_sources.json': 'f99ef295613f7f33f9e42137629da0cfd9eae0a79d01af5cd21bf15a1fc55df8',
             'data/processed/updated_merged_star_exo_data.json': '424bdc9a15e285b4370b68e146f6dcdd076e68d90866a1e94b774a5aaa5e72d8'}


def now():
    return datetime.now(timezone.utc).isoformat()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def guard(path, pending=0, volume=VOLUME):
    """Never create a shadow mount directory or approach the physical floor."""
    path = Path(path)
    if path == volume or volume in path.parents:
        if not os.path.ismount(volume):
            raise OSError('External disk absent; downloads paused')
    existing = path
    while not existing.exists():
        existing = existing.parent
    if shutil.disk_usage(existing).free - pending < RESERVE:
        raise OSError('20 GiB writer reserve reached; checkpoints preserved')
    return shutil.disk_usage(existing).free


def literal(value):
    return "'" + str(value).replace("'", "''") + "'"


def head(url):
    require(url.startswith(S3), 'Unapproved scientific bulk host')
    r = requests.head(url, timeout=(10, 40), allow_redirects=True)
    r.raise_for_status()
    size = int(r.headers.get('Content-Length', 0))
    require(0 < size < 8 * GIB and r.headers.get('ETag'), 'Missing size/version validator')
    return {'url': url, 'bytes': size, 'etag': r.headers['ETag'],
            'last_modified': r.headers.get('Last-Modified'), 'checked_utc': now()}


def small(url, path, limit=8*2**20):
    """Bounded metadata receipt; errors are never published as scientific data."""
    guard(path.parent, limit)
    with requests.get(url, stream=True, timeout=(10, 40)) as r:
        r.raise_for_status()
        data = bytearray()
        for chunk in r.iter_content(BLOCK):
            data.extend(chunk)
            require(len(data) <= limit, 'Metadata response too large')
        path.write_bytes(data)
        durable_json(path.with_name(path.name+'.http.json'), {
            'url': url, 'final_url': r.url, 'bytes': len(data), 'retrieved_utc': now(),
            'sha256': file_sha256(path), 'headers': dict(r.headers)})
    return bytes(data)


def make_plan(work=WORK, store=STORE):
    work, store = Path(work), Path(store)
    guard(work); guard(store)
    work.mkdir(parents=True, exist_ok=True)
    sources = work / 'sources'; sources.mkdir(exist_ok=True)
    for key, url in PAGES.items():
        small(url, sources/(key+'.html'))
    lists = {k: small(url, sources/(k+'-list.txt')).decode().splitlines() for k, url in LISTS.items()}
    for name in ['_common_metadata', '_metadata']:
        small(SH21+name, sources/name)
    meta = pq.read_metadata(sources/'_metadata')
    require(meta.num_row_groups == 384, 'Changed StarHorse 2021 inventory')
    # Native _metadata incorrectly reports num_rows=0; sum the actual row groups.
    parts = {}
    for i in range(meta.num_row_groups):
        group = meta.row_group(i); name = group.column(0).file_path
        require(re.fullmatch(r'part\.\d+\.parquet', name), 'Unsafe native part name')
        parts[name] = parts.get(name, 0) + group.num_rows
    require(set(parts) == {f'part.{i}.parquet' for i in range(384)}, 'Incomplete/duplicate native part inventory')
    require(sum(parts.values()) == 362392321, 'Changed pinned SH2021 row count')
    expected_urls = {SH21+name for name in parts}
    listed = set(lists['starhorse2021'])
    require(listed <= expected_urls | {SH21+'_metadata', SH21+'_common_metadata'},
            'Published list contains files absent from the native metadata inventory')
    # The publisher's convenience list omits 62 data files. The actual native
    # Parquet metadata explicitly names all 384; verify every named object by
    # HEAD before using that authoritative inventory, and record the discrepancy.
    omitted = sorted(expected_urls-listed)
    fits_urls = lists['spectro2023']
    require(len(fits_urls) == len(set(fits_urls)) == 8 and
            all(re.fullmatch(re.escape(S3)+r'shaqueiroz2023/[A-Za-z0-9_]+_StarHorse_v2\.fits', u) for u in fits_urls),
            'Changed corrected spectroscopic publication list')
    jobs = []
    for url in fits_urls:
        name = url.rsplit('/', 1)[-1]
        jobs.append({'key': name[:-5].lower(), 'family': 'spectro2023', 'url': url,
                     'catalogue_id': 'starhorse2023-v2-'+name.split('_StarHorse')[0].lower(),
                     'doi': '10.17876/data/2023_1', 'expected_rows': None})
    for name in sorted(parts, key=lambda x: int(x.split('.')[1])):
        jobs.append({'key': 'sh21-'+name[:-8], 'family': 'starhorse2021', 'url': SH21+name,
                     'catalogue_id': 'starhorse-edr3-2021-v1.2',
                     'doi': '10.17876/data/2021_1', 'expected_rows': parts[name]})
    versions_path = sources/'object-versions.json'
    if versions_path.exists():
        cached = json.loads(versions_path.read_text())
        require(cached['metadata_sha256'] == file_sha256(sources/'_metadata'), 'Native inventory changed during planning')
        versions = cached['versions']
        require([v['url'] for v in versions] == [j['url'] for j in jobs], 'HEAD checkpoint inventory mismatch')
    else:
        with ThreadPoolExecutor(max_workers=4) as pool:
            versions = list(pool.map(head, [j['url'] for j in jobs]))
        durable_json(versions_path, {'metadata_sha256':file_sha256(sources/'_metadata'), 'versions':versions})
    for job, version in zip(jobs, versions):
        job.update(version)
    raw_bytes = sum(j['bytes'] for j in jobs)
    # Original Parquet retained once; FITS also receives a compact typed copy.
    fits_bytes = sum(j['bytes'] for j in jobs if j['family'] == 'spectro2023')
    guard(store, raw_bytes + fits_bytes*2 + 8*GIB)
    model = BeautifulSoup((sources/'starhorse2021-model.html').read_text(), 'html.parser')
    fields = {}
    for tr in model.find_all('tr'):
        cells = [c.get_text(' ', strip=True) for c in tr.find_all('td', recursive=False)]
        if len(cells) == 6 and not cells[0]:
            cells = cells[1:]
        if len(cells) == 5:
            fields[cells[0]] = dict(zip(['type', 'ucd', 'unit', 'description'], cells[1:]))
    require(fields.get('dist50', {}).get('unit') == 'kpc', 'Missing native distance-unit evidence')
    plan = {'format': 'starmaps.galactic-acquisition.v1', 'created_utc': now(), 'store': str(store),
            'volume': str(VOLUME), 'writer_reserve_bytes': RESERVE, 'minimum_free_bytes': 10*GIB,
            'jobs': jobs, 'raw_bytes': raw_bytes, 'processing_upper_extra_bytes': fits_bytes*2+8*GIB,
            'expected_sh2021_rows': 362392321, 'source_fields': fields,
            'native_metadata_sha256': file_sha256(sources/'_metadata'),
            'publisher_list_omitted_data_files': omitted,
            'inventory_evidence': 'All filenames and row counts come from native _metadata, '
                                  'including files omitted by the convenience list; every object is size/ETag pinned by HEAD.',
            'gaia_already_complete': {'source': 2000033276, 'ap': 999939280},
            'selection': 'Full published files, no angular, distance, brightness or quality cuts. '
                         'Each SH2021 file spans the sky; no Sun-shell quotas or fabricated fill.',
            'scientific_limits': 'Published model distances, affected by priors, extinction and survey selection. '
                                 'These are alternative catalogue measurements, not independently new physical stars. '
                                 'No DR3/EDR3 ID is relabelled as DR4.',
            'identity': 'Release/table plus exact native source identifier. Original repeated measurement rows stay separate.'}
    durable_json(work/'plan.json', plan)
    return plan


def validate_range(status, content_range, offset, total, end=None):
    end = total-1 if end is None else end
    if offset and status == 200:
        return False  # Server ignored Range: overwrite from byte zero, never append.
    if offset or status == 206:
        require(status == 206 and content_range == f'bytes {offset}-{end}/{total}', 'Invalid resumed Content-Range')
    else:
        require(status == 200, 'Unexpected bulk response')
    return True


def checksum(path, etag):
    """Verify native S3 ETags using the public single/multipart checksum format."""
    expected = etag.strip('"')
    digest = hashlib.md5(usedforsecurity=False)
    pieces = []
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(16*2**20), b''):
            digest.update(block); pieces.append(hashlib.md5(block, usedforsecurity=False).digest())
    if '-' not in expected:
        require(digest.hexdigest() == expected, 'Native S3 content checksum mismatch')
        return 'S3 single-part MD5'
    # All pinned AIP objects in this inventory use 16-MiB multipart uploads.
    actual = hashlib.md5(b''.join(pieces), usedforsecurity=False).hexdigest()+f'-{len(pieces)}'
    require(actual == expected, 'S3 multipart checksum mismatch; do not seal or guess a new version')
    return 'S3 multipart ETag, 16 MiB parts'


def download(job, path, tick, stop, session=None):
    guard(path.parent, job['bytes']); path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_name(path.name+'.part')
    if path.exists():
        require(path.stat().st_size == job['bytes'], 'Cached raw size differs')
        checksum(path, job['etag']); return
    offset = pending.stat().st_size if pending.exists() else 0
    require(offset <= job['bytes'], 'Partial download longer than source')
    while offset < job['bytes']:
        end = min(offset+16*2**20, job['bytes'])-1
        headers = {'If-Match': job['etag'], 'Accept-Encoding': 'identity'}
        headers['Range'] = f'bytes={offset}-{end}'
        get = session.get if session else requests.get
        with get(job['url'], headers=headers, stream=True, timeout=(15, 60)) as r:
            r.raise_for_status()
            require(r.headers.get('ETag') == job['etag'], 'Remote publication version changed')
            append = validate_range(r.status_code, r.headers.get('Content-Range'), offset, job['bytes'],end)
            if not append or r.status_code == 200:
                offset = 0;end = job['bytes']-1
            require(int(r.headers.get('Content-Length', -1)) == end+1-offset, 'Response length mismatch')
            with pending.open('ab' if offset else 'wb') as stream:
                for block in r.iter_content(BLOCK):
                    if stop():
                        raise InterruptedError('Requested stop; partial transfer retained')
                    guard(path.parent, 4*BLOCK); guard(WORK, 4*BLOCK)
                    require(offset+len(block) <= end+1, 'Response exceeds pinned range size')
                    stream.write(block); offset += len(block); tick(len(block))
                stream.flush(); os.fsync(stream.fileno())
            if offset != end+1:
                raise OSError('Truncated HTTP range; partial bytes remain resumable')
    require(pending.stat().st_size == job['bytes'], 'Truncated transfer')
    checksum(pending, job['etag']); pending.replace(path)
    durable_json(path.with_name(path.name+'.http.json'), {**job, 'retrieved_utc': now(),
                 'sha256': file_sha256(path), 'checksum': 'S3 content ETag verified'})


def array_native(column):
    values = np.asarray(column)
    if values.dtype.kind in 'US':
        values = values.astype(str).tolist()
    elif values.dtype.byteorder not in ('=', '|'):
        values = values.astype(values.dtype.newbyteorder('='))
    return pa.array(values, mask=np.ma.getmaskarray(column))


def convert_fits(path, target, job):
    """All native columns, with bounded Arrow batches and exact read-back checks."""
    table = Table.read(path, format='fits', memmap=True)
    with fits.open(path, memmap=True) as hdus:
        header = hdus[1].header
        require(len(table) == header['NAXIS2'] and len(table.colnames) == header['TFIELDS'], 'Incomplete native FITS table')
        header_text = header.tostring(sep='\n', endcard=True, padding=False)
    require(0 < len(table) <= 5000000 and 'dist50' in table.colnames and 'dist16' in table.colnames and 'dist84' in table.colnames,
            'Changed spectroscopic native schema/size')
    schema = None; writer = None
    temp = target.with_name(target.name+'.part')
    for column in ['dist16', 'dist50', 'dist84']:
        require(table[column].unit is None or str(table[column].unit) == 'kpc',
                'Native distance unit conflicts with published kpc data model')
    for start in range(0, len(table), 65536):
        guard(target.parent, 2*path.stat().st_size)
        chunk = table[start:start+65536]
        arrays = [array_native(chunk[name]) for name in table.colnames]
        if schema is None:
            fields = []
            for name, array in zip(table.colnames, arrays):
                unit = str(table[name].unit) if table[name].unit is not None else None
                fields.append(pa.field(name, array.type, metadata={'native_unit_json': json.dumps(unit),
                              'description': table[name].description or '', 'native_column_name': name}))
            schema = pa.schema(fields, metadata={'format': 'starmaps.starhorse-full-native.v1',
                       'catalogue_id': job['catalogue_id'], 'doi': job['doi'], 'native_fits_header': header_text,
                       'native_source_url': job['url'], 'native_source_etag': job['etag'],
                       'units_warning': 'FITS TUNIT fields may be absent. Preserve null native units; '
                                        'published data-model kpc distance units are recorded separately.'})
            writer = pq.ParquetWriter(temp, schema, compression='zstd')
        writer.write_table(pa.Table.from_arrays(arrays, schema=schema))
    writer.close()
    read = pq.ParquetFile(temp)
    require(read.metadata.num_rows == len(table), 'Converted FITS row loss')
    for i, batch in enumerate(read.iter_batches(batch_size=65536)):
        chunk = table[i*65536:(i+1)*65536]
        original = pa.Table.from_arrays([array_native(chunk[name]) for name in table.colnames], schema=schema)
        require(native_equal(original, pa.Table.from_batches([batch])), 'Native FITS/Parquet values, nulls or metadata differ')
    temp.replace(target)
    return len(table), table.colnames[0]


def coverage(path, family):
    """Observed coverage only: unknown/invalid model positions remain in storage."""
    cols = pq.read_schema(path).names
    lon = 'glon' if family == 'starhorse2021' else 'GLON'
    lat = 'glat' if family == 'starhorse2021' else 'GLAT'
    require(all(c in cols for c in [lon, lat, 'dist16', 'dist50', 'dist84']), 'Missing scientific coverage fields')
    grid = np.zeros((192, 9), dtype=np.int64); gc = np.zeros(9, dtype=np.int64)
    valid_count = 0; null_count = 0; interval_count = 0
    max_error = 0.
    extra = ['xgal', 'ygal', 'zgal'] if family == 'starhorse2021' else []
    for batch in pq.ParquetFile(path).iter_batches(batch_size=65536, columns=[lon, lat, 'dist16', 'dist50', 'dist84']+extra):
        vals = {name: batch.column(i).to_numpy(zero_copy_only=False).astype(float) for i, name in enumerate(batch.schema.names)}
        l, b, d = vals[lon], vals[lat], vals['dist50']
        valid = np.isfinite(l)&np.isfinite(b)&(abs(b)<=90)&np.isfinite(d)&(d>0)
        valid_count += int(valid.sum()); null_count += int((~valid).sum())
        ordered = valid&np.isfinite(vals['dist16'])&np.isfinite(vals['dist84'])&(vals['dist16']>0)&(vals['dist16']<=d)&(vals['dist84']>=d)
        interval_count += int(ordered.sum())
        lr, br = np.deg2rad(l[valid]), np.deg2rad(b[valid]); dv = d[valid]
        sky = np.minimum((l[valid]%360/15).astype(int),23)+24*np.minimum(((np.sin(br)+1)*4).astype(int),7)
        band = np.searchsorted(EDGES, dv, side='right')-1
        np.add.at(grid, (sky, band), 1)
        x, y, z = dv*np.cos(br)*np.cos(lr)-8.2, dv*np.cos(br)*np.sin(lr), dv*np.sin(br)
        np.add.at(gc, np.searchsorted(EDGES, np.sqrt(x*x+y*y+z*z), side='right')-1, 1)
        if extra:
            for key, ref in zip(extra, [x, y, z]):
                native = vals[key][valid]; finite = np.isfinite(native)
                if finite.any():
                    err = abs(native[finite]-ref[finite]); max_error = max(max_error,float(err.max()))
                    require(np.all(err < .002+2e-5*dv[finite]), 'Native Galactic coordinates disagree with published kpc convention')
    return {'grid_192_by_9': grid.tolist(), 'GC_radius_bands': gc.tolist(),
            'position_rows': valid_count, 'held_position_rows': null_count,
            'ordered_native_interval_rows': interval_count, 'max_native_xyz_check_error_kpc': max_error,
            'sky_cells': int((grid.sum(axis=1)>0).sum()), 'distance_ranges': int((grid.sum(axis=0)>0).sum()),
            'observed_pairs': int((grid>0).sum()), 'distance_edges_kpc': EDGES[:-1].tolist(),
            'grid_definition': '24 Galactic-longitude x 8 equal-sin(latitude) cells; heliocentric bands. '
                               'GC-radius counts reported separately; no quotas or completeness claim for empty space.'}


def verify_product(job, raw, previous, work):
    if job['family'] == 'starhorse2021':
        path = raw; native_meta = pq.read_metadata(work/'sources/_metadata')
        expected = [native_meta.row_group(i) for i in range(native_meta.num_row_groups)
                    if native_meta.row_group(i).column(0).file_path == raw.name]
        actual = pq.ParquetFile(path)
        require(actual.metadata.num_rows == job['expected_rows'] and actual.num_row_groups == len(expected), 'Native Parquet row completeness failure')
        require(actual.schema_arrow.equals(native_meta.schema.to_arrow_schema(), check_metadata=True), 'Native schema/type/metadata change')
        for i, reference in enumerate(expected):
            current = actual.metadata.row_group(i)
            for j in range(current.num_columns):
                require(current.column(j).to_dict() == {**reference.column(j).to_dict(), 'file_path': ''},
                        'Native row-group footer differs from publisher inventory')
        identity = 'source_id'
        c = duckdb.connect(); c.execute("SET memory_limit='2GB'")
        try:
            distinct, total, positive = c.execute(f'SELECT count(DISTINCT source_id),count(*),min(source_id)>0 FROM read_parquet({literal(path)})').fetchone()
            require(distinct == total and positive, 'Duplicate/missing/nonpositive native SH2021 IDs')
            prior = [p['path'] for p in previous if p['catalogue_id'] == job['catalogue_id']]
            if prior:
                duplicates = c.execute(f'SELECT count(*) FROM read_parquet({literal(path)}) n SEMI JOIN '
                            f'read_parquet([{",".join(literal(p) for p in prior)}]) o USING(source_id)').fetchone()[0]
                require(duplicates == 0, 'SH2021 IDs overlap a sealed part; do not double count')
            # Decode every column, including fields not required by coverage.
            decoded = sum(len(b) for b in actual.iter_batches(batch_size=65536))
            require(decoded == total, 'Unreadable native Parquet pages')
        finally:
            c.close()
    else:
        path = raw.parent/(raw.stem+'.parquet')
        total, identity = convert_fits(raw, path, job)
        c = duckdb.connect()
        try:
            distinct = c.execute(f'SELECT count(DISTINCT {literal_identifier(identity)}) FROM read_parquet({literal(path)})').fetchone()[0]
            require(distinct > 0, 'Missing native survey identities')
        finally:
            c.close()
    result = {**job, 'status': 'verified', 'verified_utc': now(), 'path': str(path),
              'raw_path': str(raw), 'sha256': file_sha256(path), 'raw_sha256': file_sha256(raw),
              'rows': total, 'unique_native_ids': distinct, 'identity_column': identity,
              'columns': len(pq.read_schema(path)), 'coverage': coverage(path, job['family']),
              'published_distance_unit': 'kpc', 'native_unit_metadata_unchanged': True,
              'units_source': PAGES[job['family']],
              'gaia_identity_warning': 'Native DR3_source_id spelling is retained; no conversion to DR4. '
                                       'Spectroscopic input uses Gaia EDR3 astrometry; source identifiers are not epoch-propagated.'}
    return result


def literal_identifier(value):
    return '"'+value.replace('"', '""')+'"'


def sealed(work):
    return [json.loads(p.read_text()) for p in sorted((work/'verified').glob('*.json'))]


def publish_database(work, proofs):
    """Small atomic registry/views, not another copy of hundreds of millions of rows."""
    guard(work, GIB)
    path = work/'catalogues.duckdb'; temp = work/'catalogues.building.duckdb'
    if temp.exists(): temp.unlink()  # Only this worker's disposable unpromoted registry.
    c = duckdb.connect(str(temp)); c.execute("SET memory_limit='2GB'")
    try:
        c.execute('CREATE TABLE products(catalogue_id VARCHAR,product_id VARCHAR PRIMARY KEY,path VARCHAR,sha256 VARCHAR,rows BIGINT,metadata JSON)')
        groups = {}
        for p in proofs:
            require(Path(p['path']).stat().st_size > 0 and p['status'] == 'verified', 'Unsealed registry input')
            c.execute('INSERT INTO products VALUES (?,?,?,?,?,?)', [p['catalogue_id'],p['key'],p['path'],p['sha256'],p['rows'],json.dumps(p)])
            groups.setdefault(p['catalogue_id'], []).append(p)
        objects = []; measurements = []
        for i, (catalogue, parts) in enumerate(sorted(groups.items())):
            name = 'native_'+re.sub('[^a-zA-Z0-9_]','_',catalogue)
            paths = '['+','.join(literal(p['path']) for p in parts)+']'
            c.execute(f'CREATE VIEW {name} AS SELECT * FROM read_parquet({paths},union_by_name=true)')
            column = literal_identifier(parts[0]['identity_column'])
            objects.append(f'SELECT DISTINCT {literal(catalogue)} catalogue_id,CAST({column} AS VARCHAR) source_id FROM {name} WHERE {column} IS NOT NULL')
            measurements.append(f'SELECT {literal(catalogue)} catalogue_id,CAST({column} AS VARCHAR) source_id,dist16 lower_kpc,dist50 distance_kpc,dist84 upper_kpc FROM {name}')
        if objects:
            c.execute('CREATE VIEW catalogue_objects AS '+' UNION ALL '.join(objects))
            c.execute('CREATE VIEW distance_measurements AS '+' UNION ALL '.join(measurements))
        c.execute('CHECKPOINT')
    finally:
        c.close()
    os.replace(temp, path)
    durable_json(work/'database.json', {'updated_utc':now(), 'products':len(proofs),
        'verified_measurement_rows':sum(p['rows'] for p in proofs),
        'gaia_database':str(ROOT/'data/processed/star-database/catalogues.duckdb'),
        'identity':'catalogue_objects has DISTINCT release/table + exact native ID; native views preserve repeated measurements.',
        'external_disk_required':True, 'current_default':'legacy'})


class Runner:
    def __init__(self, work=WORK):
        self.work = Path(work); self.plan = json.loads((self.work/'plan.json').read_text())
        self.store = Path(self.plan['store']); self.lock = threading.RLock()
        self.active = {}; self.errors = {}; self.claimed = set(); self.blocked_families = set()
        self.wire = 0; self.started = time.monotonic()
        self.done = {p['key']:p for p in sealed(self.work)}; self.retry_at = {}
        self.stopping = threading.Event()

    def stopped(self):
        return self.stopping.is_set() or (self.work/'STOP').exists()

    def status(self, phase='running'):
        with self.lock:
            proofs = list(self.done.values()); by_cat = Counter(); grid = np.zeros((192,9),dtype=np.int64)
            gc = np.zeros(9,dtype=np.int64)
            for p in proofs:
                by_cat[p['catalogue_id']] += p['rows']; grid += np.array(p['coverage']['grid_192_by_9']);gc+=p['coverage']['GC_radius_bands']
            ext_free = shutil.disk_usage(VOLUME).free if os.path.ismount(VOLUME) else None
            rate = self.wire/max(1,time.monotonic()-self.started)
            remaining = sum(j['bytes'] for j in self.plan['jobs'] if j['key'] not in self.done)
            report = {'format':'starmaps.galactic-progress.v1','updated_utc':now(),'pid':os.getpid(),'phase':phase,
                'verified_products':len(proofs),'planned_products':len(self.plan['jobs']),
                'verified_measurement_rows':sum(by_cat.values()),'rows_by_catalogue':dict(by_cat),
                'existing_gaia':self.plan['gaia_already_complete'],'session_wire_bytes':self.wire,
                'session_bytes_per_second':rate,'remaining_object_bytes_upper_bound':remaining,
                'transfer_only_eta_seconds':remaining/rate if rate>0 else None,
                'eta_warning':'Session-average rate; remaining verification work not separately projected; partial bytes included in upper bound.',
                'active':self.active,'errors':self.errors,'internal_free_gib':shutil.disk_usage(ROOT).free/GIB,
                'scientific_review_blocked_families':sorted(self.blocked_families),
                'external_mounted':os.path.ismount(VOLUME),'external_free_gib':ext_free/GIB if ext_free is not None else None,
                'writer_reserve_gib':20,'physical_floor_gib':10,'sky_cells':int((grid.sum(axis=1)>0).sum()),
                'distance_ranges':int((grid.sum(axis=0)>0).sum()),'observed_pairs':int((grid>0).sum()),
                'coverage_measurement_counts_not_independent_star_counts':grid.tolist(),
                'GC_radius_band_measurement_counts':gc.tolist(),'current_default':'legacy',
                'new_catalogues_not_mixed_into_Gaia_view':True}
            durable_json(self.work/'status.json',report)
            return report

    def next_job(self, worker):
        with self.lock:
            pending=[j for j in self.plan['jobs'] if j['key'] not in self.done and j['key'] not in self.claimed
                     and j['family'] not in self.blocked_families and self.retry_at.get(j['key'],0)<=time.time()]
            # A dedicated spectroscopy lane adds the complete distant-survey footprint;
            # other lanes acquire full all-sky SH2021 parts, then help remaining work.
            preferred=[j for j in pending if j['family']==('spectro2023' if worker==0 else 'starhorse2021')]
            if not pending:return None
            job=(preferred or pending)[0];self.claimed.add(job['key']);return job

    def worker(self, worker):
        session=requests.Session()
        while not self.stopped():
            try:
                guard(self.store, GIB); guard(self.work, GIB)
                with self.lock:self.errors.pop('_storage',None)
            except (OSError,ValueError) as error:
                with self.lock:self.errors['_storage']={'time':now(),'error':str(error)}
                self.stopping.wait(30);continue
            job=self.next_job(worker)
            if job is None:
                with self.lock:
                    complete=len(self.done)==len(self.plan['jobs'])
                if complete:return
                self.stopping.wait(10);continue
            key=job['key']
            try:
                guard(self.store,job['bytes']*3);guard(self.work,GIB)
                raw=self.store/job['family']/job['url'].rsplit('/',1)[-1]
                with self.lock:self.active[key]={'worker':worker,'phase':'downloading','bytes_received':0,'total_bytes':job['bytes']}
                def tick(size):
                    with self.lock:self.wire+=size;self.active[key]['bytes_received']+=size
                download(job,raw,tick,self.stopped,session)
                with self.lock:
                    self.active[key]['phase']='verifying';previous=list(self.done.values())
                proof=verify_product(job,raw,previous,self.work)
                # The last overlap check and publication share a lock: concurrent
                # completions cannot miss each other's newly verified source IDs.
                with self.lock:
                    if job['family']=='starhorse2021':
                        newly=[p for k,p in self.done.items() if k not in {v['key'] for v in previous}
                               and p['catalogue_id']==job['catalogue_id']]
                        if newly:
                            c=duckdb.connect()
                            try:
                                paths='['+','.join(literal(p['path']) for p in newly)+']'
                                count=c.execute(f'SELECT count(*) FROM read_parquet({literal(proof["path"])}) n SEMI JOIN read_parquet({paths}) o USING(source_id)').fetchone()[0]
                                require(count==0,'Concurrent SH2021 identity overlap')
                            finally:c.close()
                    self.done[key]=proof
                    (self.work/'verified').mkdir(exist_ok=True)
                    durable_json(self.work/'verified'/(key+'.json'),proof)
                    publish_database(self.work,list(self.done.values()))
                    self.errors.pop(key,None)
                print(json.dumps({'verified':key,'rows':proof['rows'],'sky_cells':proof['coverage']['sky_cells'],'time':now()}),flush=True)
            except Exception as error:
                with self.lock:
                    self.errors[key]={'time':now(),'error':str(error),'type':type(error).__name__}
                    self.retry_at[key]=time.time()+(600 if isinstance(error,(OSError,requests.RequestException)) else 86400)
                    if not isinstance(error,(OSError,requests.RequestException)):
                        self.blocked_families.add(job['family'])
                print(json.dumps({'deferred':key,'error':str(error),'time':now()}),flush=True)
            finally:
                with self.lock:self.active.pop(key,None);self.claimed.discard(key)

    def run(self, workers=3):
        for name,digest in PROTECTED.items():require(file_sha256(ROOT/name)==digest,'Protected Current catalogue changed')
        require(file_sha256(self.work/'sources/_metadata')==self.plan['native_metadata_sha256'], 'Pinned inventory changed')
        with (self.work/'.runner.lock').open('a+') as stream:
            fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
            stream.seek(0);stream.truncate()
            stream.write(str(os.getpid()));stream.flush()
            durable_json(self.work/'runner.json',{'pid':os.getpid(),'started_utc':now(),'workers':workers})
            while not self.stopped():
                try:guard(self.store);guard(self.work);break
                except (OSError,ValueError):
                    self.status('paused_storage');self.stopping.wait(30)
            if self.stopped():return self.status('stopped')
            self.status('checking_sealed_products')
            for proof in self.done.values():
                require(file_sha256(proof['path'])==proof['sha256'], 'Sealed external product changed')
            if self.done:publish_database(self.work,list(self.done.values()))
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futures=[pool.submit(self.worker,i) for i in range(workers)]
                while not all(f.done() for f in futures):
                    self.status('paused_external_absent' if not os.path.ismount(VOLUME) else 'running')
                    self.stopping.wait(5)
                for future in futures:future.result()
            # A registry failure never makes a verified file disappear. Retry
            # publication before declaring a fully downloaded queue complete.
            while self.done and not self.stopped():
                try:publish_database(self.work,list(self.done.values()));break
                except (OSError,duckdb.Error) as error:
                    self.errors['_database']={'time':now(),'error':str(error)}
                    self.status('verified_pending_index');self.stopping.wait(30)
            return self.status('complete' if len(self.done)==len(self.plan['jobs']) else 'stopped')
