"""Stream a verified Gaia union and reviewed 3D policy to normalized v2 records."""

from collections import Counter
from contextlib import closing
import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
from uuid import uuid4

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import pyarrow.ipc as ipc
from astropy.table import Table

from starmaps.catalog_download import ROOT, DEFAULT_CURRENT_CATALOG, utc_now
from starmaps.gaia_download import FIELDS, GaiaConfig, validate_partition
from starmaps.gaia_quality import POLICY, quality_checks, arrow_columns
from starmaps.hipparcos_download import file_sha256
from starmaps.normalized_catalog import field, native_values

DEFAULT_OUTPUT_DIR = ROOT / 'data/processed/candidates/gaia-normalized'
EXTRA = ('ra_error', 'dec_error', 'ra_dec_corr', 'ra_parallax_corr', 'dec_parallax_corr',
         'astrometric_gof_al', 'tentative_parallax_bias', 'visibility_periods_used',
         'astrometric_sigma5d_max', 'blended')
BATCH = 8192


def checked_json(path):
    return json.loads(Path(path).read_text())


def check_files(root, files):
    for name, info in files.items():
        if Path(name).name != name or file_sha256(root / name) != info['sha256']:
            raise ValueError('Input checksum/path mismatch: ' + name)


def source_schema(table, names):
    return [field(name, native_values(table, name).type,
        str(table[name].unit) if table[name].unit is not None else '1',
        source_field=name, source_metadata_json=json.dumps(table[name].meta, sort_keys=True),
        description=table[name].description or '') for name in names]


def sql_rows(table, names):
    columns = [native_values(table, name).to_pylist() for name in names]
    return zip(*columns)


def ingest_snapshot(db, snapshot, manifest, progress):
    """Retain unique native rows and both memberships; conflicting overlaps fail."""
    jobs = checked_json(snapshot / 'queries-and-jobs.json')
    config = GaiaConfig(**manifest['config'])
    names = list(FIELDS)
    declarations = ','.join('"' + n + '" ' + (
        'TEXT' if FIELDS[n][0] == 'string' else 'REAL' if FIELDS[n][0] == 'float' else 'INTEGER')
        + (' PRIMARY KEY' if n == 'source_id' else '') for n in names)
    db.execute('CREATE TABLE native (' + declarations + ')')
    db.execute('CREATE TEMP TABLE incoming (' + declarations + ')')
    db.execute('CREATE TABLE membership (id INTEGER, sample TEXT, part TEXT, PRIMARY KEY(id,sample)) WITHOUT ROWID')
    placeholders = ','.join('?' for _ in names)
    different = ' OR '.join(f'n."{n}" IS NOT i."{n}"' for n in names)
    metadata = {}
    raw_fields = None
    counts = Counter()
    for part in jobs['partitions']:
        table = Table.read(snapshot / (part['id'] + '.ecsv.gz'), format='ascii.ecsv')
        validate_partition(table, part, config)
        if raw_fields is None:
            raw_fields = source_schema(table, names)
        metadata[part['id']] = table.meta
        db.execute('DELETE FROM incoming')
        db.executemany('INSERT INTO incoming VALUES (' + placeholders + ')', sql_rows(table, names))
        if db.execute('SELECT 1 FROM incoming i JOIN native n USING(source_id) WHERE ' + different + ' LIMIT 1').fetchone():
            raise ValueError('Conflicting native measurements in sample overlap')
        db.execute('INSERT OR IGNORE INTO native SELECT * FROM incoming')
        db.execute('INSERT INTO membership SELECT source_id,?,? FROM incoming', (part['sample'], part['id']))
        counts[part['sample']] += len(table)
        db.commit()
        if progress:
            progress(f'Ingested {part["id"]}: {len(table)} native rows')
    if dict(counts) != manifest['sample_rows']:
        raise ValueError('Incomplete Gaia sample memberships')
    return raw_fields, metadata


def ingest_review(db, review, diagnostics, raw_fields):
    report = checked_json(review / 'report.json')
    if report.get('status') != 'reviewed_candidate_policy_only_no_activation' or report['policy'] != POLICY:
        raise ValueError('Expected the versioned reviewed Gaia quality policy')
    check_files(review, report['files'])
    db.execute('CREATE TABLE decisions (id INTEGER PRIMARY KEY, eligible INTEGER, disposition TEXT, reasons INTEGER, distance REAL, sigma REAL)')
    reader = pq.ParquetFile(review / 'nearby_decisions.parquet')
    for batch in reader.iter_batches(batch_size=BATCH):
        d = batch.to_pydict()
        db.executemany('INSERT INTO decisions VALUES (?,?,?,?,?,?)', zip(d['source_id'], d['eligible_static_3d'],
            d['disposition'], d['reason_mask'], d['tentative_bias_corrected_distance_pc'], d['formal_distance_sigma_pc']))
    if db.execute("SELECT id FROM decisions EXCEPT SELECT id FROM membership WHERE sample='nearby'").fetchone() or db.execute(
            "SELECT id FROM membership WHERE sample='nearby' EXCEPT SELECT id FROM decisions").fetchone():
        raise ValueError('Review membership differs from the nearby selection')
    core_ids = sorted(row[0] for row in db.execute('SELECT id FROM decisions WHERE eligible=1'))
    with gzip.open(review / 'core_source_ids.txt.gz', 'rt') as stream:
        listed = [int(line) for line in stream]
    if listed != core_ids or len(core_ids) != report['eligible_nearby_rows']:
        raise ValueError('Reviewed core ID set/count mismatch')
    supplement = checked_json(diagnostics / 'manifest.json')
    if (supplement.get('status') != 'verified_frozen_candidate_diagnostics'
            or file_sha256(diagnostics / 'manifest.json') != report['supplement_manifest_sha256']):
        raise ValueError('Diagnostic supplement differs from the quality review')
    extra_fields, extra_meta = None, {}
    rows = 0
    db.execute('CREATE TABLE extra (id INTEGER PRIMARY KEY,' + ','.join('"'+n+'" REAL' for n in EXTRA) + ')')
    native_columns = list(FIELDS)
    for part in supplement['parts']:
        check_files(diagnostics, {part['raw']: {'sha256': part['http']['sha256']}, part['typed']: {'sha256': part['typed_sha256']}})
        table = Table.read(diagnostics / part['typed'], format='ascii.ecsv')
        if len(table) != part['rows']:
            raise ValueError('Supplement count mismatch')
        for name in EXTRA:
            expected_unit = 'mas' if name in ('ra_error', 'dec_error', 'tentative_parallax_bias', 'astrometric_sigma5d_max') else '1'
            actual_unit = str(table[name].unit) if table[name].unit is not None else '1'
            if actual_unit != expected_unit:
                raise ValueError('Wrong diagnostic unit: '+name)
        if extra_fields is None:
            extra_fields = source_schema(table, EXTRA)
        extra_meta[part['typed']] = table.meta
        # All overlapping values must still match the native source, including exact IDs.
        shared = [name for name in native_columns if name in table.colnames]
        for row in sql_rows(table, shared):
            sid = row[shared.index('source_id')]
            old = db.execute('SELECT ' + ','.join('"'+n+'"' for n in shared) + ' FROM native WHERE source_id=?', (sid,)).fetchone()
            if old != tuple(row):
                raise ValueError('Supplement/native mismatch')
        db.executemany('INSERT INTO extra VALUES (' + ','.join('?' for _ in range(1+len(EXTRA))) + ')', sql_rows(table, ['source_id', *EXTRA]))
        rows += len(table)
    if rows != supplement['requested_rows']:
        raise ValueError('Incomplete diagnostic supplement')
    db.commit()
    return report, extra_fields, extra_meta, core_ids


def normalized_schema(raw_fields, extra_fields):
    return pa.schema([
        field('source_key', pa.string(), nullable=False), field('catalogue', pa.string(), nullable=False),
        field('release', pa.string(), nullable=False), field('source_table', pa.string(), nullable=False),
        field('source_id_text', pa.string(), nullable=False), field('source_numeric_id', pa.uint64(), nullable=False),
        *raw_fields, *extra_fields,
        field('in_sky_sample', pa.bool_(), nullable=False), field('in_nearby_sample', pa.bool_(), nullable=False),
        field('has_diagnostics', pa.bool_(), nullable=False), field('review_disposition', pa.string(), nullable=False),
        field('review_reason_mask', pa.uint32()), field('external_core_eligible', pa.bool_(), nullable=False),
        field('distance_pc', pa.float64(), 'pc'), field('linearized_error_pc', pa.float64(), 'pc'),
        field('review_linearized_error_pc', pa.float64(), 'pc', source='original reviewed estimate; native float32 intermediate retained'),
    ], metadata={b'format': b'starmaps.normalized', b'schema_version': b'2', b'table': b'records',
        b'adapter': b'gaia-dr4-reviewed-v1', b'frame': b'ICRS', b'epoch_scale': b'TCB',
        b'photometry': b'Native Gaia G/BP/RP consolidated measurements; no Johnson V conversion; scope unspecified',
        b'propagation': b'none', b'distance_policy': POLICY['id'].encode(), b'policy_json': json.dumps(POLICY, sort_keys=True).encode()})


def write_records(db, stage, schema, progress):
    names = list(FIELDS)
    select = ','.join('n."'+n+'"' for n in names) + ',' + ','.join('e."'+n+'"' for n in EXTRA)
    cursor = db.execute('SELECT '+select+',m.sky,m.nearby,e.id,d.eligible,d.disposition,d.reasons,d.distance,d.sigma '
        'FROM native n JOIN (SELECT id,MAX(sample="sky") sky,MAX(sample="nearby") nearby FROM membership GROUP BY id) m ON n.source_id=m.id '
        'LEFT JOIN extra e ON n.source_id=e.id LEFT JOIN decisions d ON n.source_id=d.id ORDER BY n.source_id')
    counts = Counter()
    membership_hash, core_hash = hashlib.sha256(), hashlib.sha256()
    path = stage / 'records.parquet'
    expected_path = stage / '_expected.arrow'
    with pq.ParquetWriter(path, schema, compression='snappy', version='2.6') as writer, \
            ipc.new_file(expected_path, schema) as expected_writer:
        while rows := cursor.fetchmany(BATCH):
            cols = list(zip(*rows))
            n = len(rows)
            ids = cols[0]
            keys = [f'gaia/DR4/source_id/{sid}' for sid in ids]
            native = {name: pa.array([None if v is None else bool(v) for v in cols[i]]
                if FIELDS[name][0] == 'boolean' else cols[i], type=schema.field(name).type)
                for i, name in enumerate(names)}
            extra_start = len(names)
            extra = {name: pa.array(cols[extra_start+i], type=schema.field(name).type) for i, name in enumerate(EXTRA)}
            rest = cols[len(names)+len(EXTRA):]
            sky, nearby, has_diag = [[bool(v) for v in column] for column in rest[:3]]
            accepted = np.array([bool(v) for v in rest[3]])
            disposition = [v if v is not None else 'not_reviewed_for_3d' for v in rest[4]]
            # Recompute the published core policy from raw measurements, not cached geometry.
            c = arrow_columns(pa.table(native))
            d = {name: np.asarray(extra[name].to_numpy(zero_copy_only=False), dtype=float) for name in EXTRA}
            checks = quality_checks(c, d)
            recomputed = np.logical_and.reduce(list(checks.values())) & np.array(nearby)
            if not np.array_equal(recomputed, accepted):
                raise ValueError('Reviewed eligibility differs from native measurements/policy')
            first = np.full(n, 'core_static_3d', dtype='U64')
            pending, reasons = np.ones(n, dtype=bool), np.zeros(n, dtype=np.uint32)
            for bit, (label, passed) in enumerate(checks.items()):
                first[pending & ~passed] = label
                pending &= passed
                reasons[~passed] |= np.uint32(1 << bit)
            for i, member in enumerate(nearby):
                if member and (disposition[i] != first[i] or rest[5][i] != reasons[i]):
                    raise ValueError('Review disposition/reason bits differ from raw policy checks')
            with np.errstate(divide='ignore', invalid='ignore'):
                corrected = c['parallax'] - d['tentative_parallax_bias']
                distance = 1000/corrected
                review_sigma = 1000*c['parallax_error']/corrected**2
                sigma = 1000*c['parallax_error'].astype(np.float64)/corrected**2
            for i, ok in enumerate(accepted):
                if ok:
                    if not np.isclose(rest[6][i], distance[i], rtol=2e-14, atol=0) or not np.isclose(rest[7][i], review_sigma[i], rtol=2e-14, atol=0):
                        raise ValueError('Reviewed distance estimate differs from native measurements')
                    core_hash.update(f'{ids[i]}\n'.encode())
                elif rest[6][i] is not None or rest[7][i] is not None:
                    raise ValueError('Held source has a distance estimate')
                membership_hash.update(f'{ids[i]}\n'.encode())
            arrays = [pa.array(keys), pa.array(['Gaia']*n), pa.array(['DR4']*n), pa.array(['gaiadr4.gaia_source']*n),
                pa.array(list(map(str, ids))), pa.array(ids, type=pa.uint64()), *native.values(), *extra.values(),
                pa.array(sky), pa.array(nearby), pa.array(has_diag), pa.array(disposition),
                pa.array(rest[5], type=pa.uint32()), pa.array(accepted),
                pa.array(rest[6], type=pa.float64()), pa.array(sigma, mask=~accepted, type=pa.float64()),
                pa.array(rest[7], type=pa.float64())]
            table = pa.Table.from_arrays(arrays, schema=schema)
            writer.write_table(table, row_group_size=BATCH)
            expected_writer.write_table(table)
            counts.update(rows=n, core=int(accepted.sum()), sky_memberships=sum(sky), nearby_memberships=sum(nearby), diagnostics=sum(has_diag))
            counts.update({'status:'+label: count for label, count in Counter(disposition).items()})
            if progress and counts['rows'] % (BATCH*32) < BATCH:
                progress(f'Normalized {counts["rows"]:,} unique Gaia records')
    restored = pq.ParquetFile(path)
    with ipc.open_file(expected_path) as expected:
        if restored.num_row_groups != expected.num_record_batches:
            raise ValueError('Parquet batch coverage mismatch')
        for i in range(restored.num_row_groups):
            if not restored.read_row_group(i).equals(pa.Table.from_batches([expected.get_batch(i)]), check_metadata=True):
                raise ValueError('Parquet changed a value, type, mask or metadata item')
    expected_path.unlink()
    return dict(counts), membership_hash.hexdigest(), core_hash.hexdigest()


def normalize_gaia(snapshot, review, diagnostics, *, output_dir=DEFAULT_OUTPUT_DIR, progress=None):
    snapshot, review, diagnostics = map(lambda p: Path(p).resolve(), (snapshot, review, diagnostics))
    manifest = checked_json(snapshot / 'manifest.json')
    if manifest.get('table') != 'gaiadr4.gaia_source' or manifest.get('status') != 'verified_bounded_selections_candidate_only':
        raise ValueError('Expected a verified Gaia DR4 source snapshot')
    check_files(snapshot, manifest['files'])
    quality = checked_json(review / 'report.json')
    if quality['source_manifest_sha256'] != file_sha256(snapshot / 'manifest.json'):
        raise ValueError('Review belongs to another Gaia source snapshot')
    for name, checksum in quality['runtime_files'].items():
        if file_sha256(ROOT / name) != checksum:
            raise ValueError('Active app input changed: '+name)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(output_dir).free < sum(manifest['sample_rows'].values())*2048 + 1024**3:
        raise OSError('Insufficient free space for bounded normalization workspace and reserve')
    with tempfile.TemporaryDirectory(prefix='.staging-', dir=output_dir) as temporary:
        stage = Path(temporary)
        with closing(sqlite3.connect(stage / 'working.sqlite')) as db:
            db.execute('PRAGMA journal_mode=OFF')
            db.execute('PRAGMA synchronous=OFF')
            raw_fields, raw_metadata = ingest_snapshot(db, snapshot, manifest, progress)
            quality, extra_fields, extra_metadata, core_ids = ingest_review(db, review, diagnostics, raw_fields)
            record_schema = normalized_schema(raw_fields, extra_fields)
            counts, member_hash, core_hash = write_records(db, stage, record_schema, progress)
            expected_unique = manifest['sample_rows']['sky'] + manifest['sample_rows']['nearby'] - checked_json(snapshot/'verification.json')['overlap_source_ids']
            if (counts['rows'] != expected_unique or counts['core'] != quality['eligible_nearby_rows']
                    or counts['sky_memberships'] != manifest['sample_rows']['sky']
                    or counts['nearby_memberships'] != manifest['sample_rows']['nearby']):
                raise ValueError('Normalized source/core/sample completeness mismatch')
            membership_schema = pa.schema([field('source_numeric_id', pa.uint64(), nullable=False),
                field('sample', pa.string(), nullable=False), field('partition', pa.string(), nullable=False)],
                metadata={b'format': b'starmaps.normalized', b'schema_version': b'2', b'table': b'memberships'})
            cursor = db.execute('SELECT id,sample,part FROM membership ORDER BY id,sample')
            with pq.ParquetWriter(stage/'memberships.parquet', membership_schema, compression='snappy') as writer:
                while rows := cursor.fetchmany(BATCH):
                    writer.write_table(pa.Table.from_arrays([pa.array(c, type=f.type) for c,f in zip(zip(*rows), membership_schema)], schema=membership_schema))
        (stage/'working.sqlite').unlink()
        (stage/'native_partition_metadata.json').write_text(json.dumps(raw_metadata, sort_keys=True)+'\n')
        (stage/'diagnostic_partition_metadata.json').write_text(json.dumps(extra_metadata, sort_keys=True)+'\n')
        for original, name in [(snapshot/'manifest.json','source_manifest.json'), (snapshot/'queries-and-jobs.json','source_partitions.json'),
                (review/'report.json','review_report.json'), (diagnostics/'manifest.json','diagnostic_manifest.json')]:
            shutil.copyfile(original, stage/name)
        (stage/'policy.json').write_text(json.dumps(POLICY, sort_keys=True)+'\n')
        (stage/'review_core_ids.txt').write_text(''.join(f'{sid}\n' for sid in core_ids))
        for name, checksum in quality['runtime_files'].items():
            if file_sha256(ROOT/name) != checksum:
                raise ValueError('Active app input changed during normalization: '+name)
        report = {'status': 'verified_normalized_candidate_only', 'runtime_catalog_changed': False,
            'checks': counts, 'membership_sha256': member_hash, 'core_membership_sha256': core_hash,
            'preservation': 'All 23 acquired fields, 10 additional diagnostic fields, masks, field/table metadata and both sample memberships retained',
            'runtime_files': quality['runtime_files']}
        (stage/'verification.json').write_text(json.dumps(report, indent=2)+'\n')
        files = {p.name: {'file': p.name, 'bytes': p.stat().st_size, 'sha256': file_sha256(p)} for p in stage.iterdir()}
        result = {'format': 'starmaps.normalized', 'schema_version': 2, 'adapter': 'gaia-dr4-reviewed-v1',
            'status': report['status'], 'catalogue': 'Gaia', 'release': 'DR4', 'coordinate_frame': 'ICRS',
            'reference_epoch_jyear': 2017.5, 'epoch_scale': 'TCB', 'distance_policy': POLICY['id'],
            'rows': counts['rows'], 'reviewed_core_rows': counts['core'], 'diagnostic_rows': counts['diagnostics'],
            'sample_rows': manifest['sample_rows'], 'membership_sha256': member_hash, 'core_membership_sha256': core_hash,
            'source_snapshot_manifest_sha256': file_sha256(snapshot/'manifest.json'),
            'source_snapshot': str(snapshot), 'quality_review': str(review), 'diagnostic_snapshot': str(diagnostics),
            'review_report_sha256': file_sha256(review/'report.json'), 'created_utc': utc_now(),
            'current_catalogue_sha256': file_sha256(DEFAULT_CURRENT_CATALOG),
            'files': files, 'producer_sha256': file_sha256(__file__),
            'policy_implementation_sha256': file_sha256(ROOT/'src/starmaps/gaia_quality.py'),
            'pyarrow_version': pa.__version__,
            'limitations': ['Native epoch, no propagation, crossmatch or physical-star deduplication.',
                'Tentative-bias-corrected inverse parallax; formal uncertainty excludes calibration/model uncertainty.',
                'Gaia G/BP/RP retained; no V conversion; photometric scope remains unspecified.',
                'Independent catalogue version; no app activation or replacement of earlier catalogues.']}
        (stage/'manifest.json').write_text(json.dumps(result, indent=2)+'\n')
        destination = output_dir / ('gaia-dr4-v2-' + uuid4().hex[:12])
        os.rename(stage, destination)
    return destination, report
