"""Extendable random-index Gaia survey sample with bounded disk use and native data."""
from contextlib import closing, contextmanager
import fcntl
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from astropy import units as u

from starmaps.catalog_download import ROOT, utc_now
from starmaps.gaia_download import FIELDS as BASE_FIELDS, read_result, save_json
from starmaps.hipparcos_download import file_sha256
from starmaps.normalized_catalog import native_values
from starmaps.tap_client import TapClient

GIB = 1024**3
MIB = 1024**2
TABLE = 'gaiadr4.gaia_source'
TAP = 'https://gea.esac.esa.int/tap-server/tap'
DOC = 'https://gea.esac.esa.int/archive/documentation/GDR4/Gaia_archive/chap_datamodel/sec_dm_main_source_catalogue/ssec_dm_gaia_source.html'
WORK = ROOT/'data/raw/in-progress/gaia-galaxy-dr4-v1'
OUTPUT = ROOT/'data/raw/candidates/gaia-galaxy-dr4'
FIELDS = dict(BASE_FIELDS, random_index=('integer', None), l=('float', 'deg'), b=('float', 'deg'),
              distance_gspphot=('float', 'pc'), classprob_dsc_combmod_star=('float', None),
              classprob_dsc_combmod_galaxy=('float', None), classprob_dsc_combmod_quasar=('float', None),
              ap_origin=('string', None), colour_origin=('string', None),
              radial_velocity_origin=('string', None), ra_error=('float', 'mas'),
              dec_error=('float', 'mas'), astrometric_gof_al=('float', None),
              astrometric_sigma5d_max=('float', 'mas'))
PART_ROWS = 10_000  # Small enough to fit ESA's 60-second execution limit in the live test.
MAX_RESPONSE = 64*MIB


def require(condition, message):
    if not condition:
        raise ValueError(message)


def disk_guard(work, output, pending=0, *, max_bytes=8*GIB, reserve=100*GIB, free=None):
    """Budget includes retained workspace, candidates and worst-case next writes."""
    used = sum(p.stat().st_size for root in (Path(work), Path(output))
               if root.exists() for p in root.rglob('*') if p.is_file())
    if used + pending > max_bytes:
        raise OSError('Gaia galaxy workspace/candidate byte cap reached; checkpoint preserved')
    if free is None:
        free = min(shutil.disk_usage(work).free, shutil.disk_usage(output).free)
    if free - pending < reserve:
        raise OSError('Gaia galaxy free-space reserve reached; checkpoint preserved')
    return {'retained_bytes': used, 'free_bytes': free, 'reserve_bytes': reserve,
            'max_workspace_and_candidate_bytes': max_bytes}


def validate(table, lo=None, hi=None):
    require(table.colnames == list(FIELDS), 'Galaxy sample field/order mismatch')
    for name, (kind, unit) in FIELDS.items():
        col = table[name]
        require(col.dtype.kind in {'integer': 'iu', 'float': 'f', 'boolean': 'b', 'string': 'US'}[kind],
                'Galaxy sample native datatype mismatch: '+name)
        require((col.unit is None or col.unit == u.dimensionless_unscaled) if unit is None else
                col.unit is not None and col.unit.to(u.Unit(unit)) == 1,
                'Galaxy sample native unit scale mismatch: '+name)
        if kind in ('integer', 'float'):
            require(np.isfinite(np.asarray(col)[~np.ma.getmaskarray(col)]).all(), 'Nonfinite '+name)
    if lo is None:
        return
    require(len(table) == hi-lo, 'Incomplete random-index partition')
    for name in ('source_id', 'random_index', 'ra', 'dec', 'ref_epoch'):
        require(not np.ma.getmaskarray(table[name]).any(), 'Missing required '+name)
    ids = np.asarray(table['source_id'])
    require(np.all(ids > 0) and len(np.unique(ids)) == len(ids), 'Duplicate/nonpositive Gaia identity')
    index = np.sort(np.asarray(table['random_index']))
    require(np.array_equal(index, np.arange(lo, hi, dtype=np.int64)),
            'Missing/duplicate/out-of-range random_index membership')
    require(np.all((table['ra'] >= 0) & (table['ra'] < 360)) and
            np.all((table['dec'] >= -90) & (table['dec'] <= 90)), 'Invalid native sky direction')
    require(np.all(table['ref_epoch'] == 2017.5), 'Unexpected Gaia reference epoch')


def native_arrow(table, metadata, *, source_table=TABLE):
    arrays = [native_values(table, name) for name in table.colnames]
    fields = [pa.field(name, array.type, metadata={
        'unit': str(table[name].unit) if table[name].unit is not None else '1',
        'description': table[name].description or '',
        'source_metadata_json': json.dumps(table[name].meta, sort_keys=True)})
        for name, array in zip(table.colnames, arrays)]
    return pa.Table.from_arrays(arrays, schema=pa.schema(fields, metadata={
        'format': 'starmaps.gaia-native-galaxy-sample', 'version': '1', 'source_table': source_table,
        'frame': 'ICRS', 'epoch_scale': 'TCB', 'source_metadata_json': json.dumps(table.meta, sort_keys=True),
        'acquisition_json': json.dumps(metadata, sort_keys=True)}))


def query(client, work, name, adql, *, maxrec=10, max_bytes=2*MIB):
    path = work/(name+'.vot')
    meta = path.with_suffix('.source.json')
    if not path.exists():
        info = client.sync(adql, path, maxrec=maxrec, max_bytes=max_bytes)
        save_json(meta, {'query': adql, 'http': info})
    elif not meta.exists():
        # A crash can land between the UWS result rename and this receipt.
        # Recovery requires the durable result hash, never just a raw filename.
        if not hasattr(client, 'recover_receipt'):
            raise ValueError('Unreceipted galaxy query; preserve and inspect: '+name)
        info = client.recover_receipt(adql, path, maxrec=maxrec, max_bytes=max_bytes)
        save_json(meta, {'query': adql, 'http': info})
    info = json.loads(meta.read_text())
    require(info['query'] == adql and file_sha256(path) == info['http']['sha256'],
            'Changed galaxy query/checkpoint: '+name)
    table, fields = read_result(path)
    return table, fields, info


@contextmanager
def locked(work):
    with (work/'.lock').open('w') as stream:
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def acquire(rows=1_000_000, *, work=WORK, output=OUTPUT, max_bytes=8*GIB, reserve=100*GIB,
            client=None, progress=print):
    require(type(rows) is int and 0 < rows <= 10_000_000 and rows % PART_ROWS == 0,
            'Rows must be a positive multiple of 10000, at most 10000000')
    require(max_bytes > 0 and reserve >= 0, 'Invalid disk budgets')
    work, output = Path(work), Path(output)
    work.mkdir(parents=True, exist_ok=True); output.mkdir(parents=True, exist_ok=True)
    client = client or TapClient(TAP, timeout=60, retries=2)
    with locked(work):
        state_path = work/'state.json'
        state = json.loads(state_path.read_text()) if state_path.exists() else {
            'format': 'starmaps.gaia-galaxy-work', 'version': 1, 'source_table': TABLE,
            'tap_url': TAP, 'fields': list(FIELDS), 'created_utc': utc_now(), 'partitions': []}
        require(state['format'] == 'starmaps.gaia-galaxy-work' and state['version'] == 1
                and state['fields'] == list(FIELDS) and state['tap_url'] == TAP,
                'Incompatible galaxy checkpoint')
        require(not state['partitions'] or state.get('partition_rows') == PART_ROWS,
                'Partition sizing changed; use a new workspace')
        require(rows >= len(state['partitions'])*PART_ROWS, 'Use a new workspace for a smaller sample')
        estimate = rows*2048*3 + 256*MIB
        require(estimate <= max_bytes, 'Estimated raw + typed + publication copies exceed workspace cap')
        state.update(target_rows=rows, partition_rows=PART_ROWS, phase='downloading', max_bytes=max_bytes, reserve_bytes=reserve,
                     disk=disk_guard(work, output, estimate, max_bytes=max_bytes, reserve=reserve))
        save_json(state_path, state)
        schema, _, _ = query(client, work, 'schema', f'SELECT TOP 0 {", ".join(FIELDS)} FROM {TABLE}')
        validate(schema)
        predicate = f'random_index >= 0 AND random_index < {rows}'
        before, _, _ = query(client, work, f'count-before-{rows}', f'SELECT COUNT(*) AS n FROM {TABLE} WHERE {predicate}')
        require(len(before) == 1 and int(before['n'][0]) == rows, 'Galaxy sample count-before mismatch')
        for lo in range(0, rows, PART_ROWS):
            hi = lo+PART_ROWS
            name = f'part-{lo:010d}-{hi:010d}'
            disk_guard(work, output, 256*MIB, max_bytes=max_bytes, reserve=reserve)
            adql = f'SELECT {", ".join(FIELDS)} FROM {TABLE} WHERE random_index >= {lo} AND random_index < {hi}'
            table, field_meta, info = query(client, work, name, adql, maxrec=PART_ROWS+1, max_bytes=MAX_RESPONSE)
            validate(table, lo, hi)
            expected = native_arrow(table, {'query': adql, 'http': info['http'], 'field_metadata': field_meta})
            typed = work/(name+'.parquet')
            if not typed.exists():
                temp = typed.with_suffix('.parquet.part')
                pq.write_table(expected, temp, compression='zstd')
                require(expected.equals(pq.read_table(temp), check_metadata=True), 'Native Parquet round trip changed values/metadata')
                os.replace(temp, typed)
            else:
                require(expected.equals(pq.read_table(typed), check_metadata=True), 'Changed native Parquet checkpoint')
            part = {'lo': lo, 'hi': hi, 'rows': len(table), 'native': name+'.vot', 'typed': typed.name}
            i = lo//PART_ROWS
            if i < len(state['partitions']):
                require(state['partitions'][i] == part, 'Changed partition manifest')
            else:
                state['partitions'].append(part)
            state['completed_rows'] = hi
            state['disk'] = disk_guard(work, output, max_bytes=max_bytes, reserve=reserve)
            save_json(state_path, state)
            progress(f'Gaia survey sample: {hi:,}/{rows:,} rows verified; {state["disk"]["free_bytes"]/GIB:.1f} GiB free', flush=True)
        after, _, _ = query(client, work, f'count-after-{rows}', f'SELECT COUNT(*) AS n FROM {TABLE} WHERE {predicate}')
        require(int(after['n'][0]) == rows, 'Galaxy sample count-after mismatch')
        # Rebuild an independent disk-backed exact-ID index across every partition.
        index_path = work/'source-ids.sqlite'
        index_path.unlink(missing_ok=True)
        with closing(sqlite3.connect(index_path)) as db:
            db.execute('CREATE TABLE ids (source_id INTEGER PRIMARY KEY, random_index INTEGER UNIQUE)')
            for part in state['partitions']:
                table = pq.read_table(work/part['typed'], columns=['source_id', 'random_index'])
                db.executemany('INSERT INTO ids VALUES (?,?)', zip(table['source_id'].to_pylist(), table['random_index'].to_pylist()))
            require(db.execute('SELECT COUNT(*),MIN(random_index),MAX(random_index) FROM ids').fetchone()
                    == (rows, 0, rows-1), 'Incomplete global exact-ID membership')
            db.commit()
        return publish(work, output, state, max_bytes, reserve)


def publish(work, output, state, max_bytes, reserve):
    rows = state['target_rows']
    selected = [work/'schema.vot', work/'schema.source.json', work/f'count-before-{rows}.vot',
                work/f'count-before-{rows}.source.json', work/f'count-after-{rows}.vot',
                work/f'count-after-{rows}.source.json']
    for part in state['partitions']:
        selected.extend(work/(part['native'][:-4]+suffix) for suffix in ('.vot', '.source.json', '.parquet'))
    files = {p.name: {'sha256': file_sha256(p), 'bytes': p.stat().st_size} for p in selected}
    import hashlib
    key = hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()[:16]
    destination = output/f'gaia-dr4-random-{rows}-v1-{key}'
    if not destination.exists():
        disk_guard(work, output, sum(p.stat().st_size for p in selected)+MIB, max_bytes=max_bytes, reserve=reserve)
        with tempfile.TemporaryDirectory(prefix='.staging-', dir=output) as directory:
            stage = Path(directory)
            for path in selected:
                shutil.copy2(path, stage/path.name)
            manifest = {'format': 'starmaps.gaia-galaxy-snapshot', 'version': 1,
                'status': 'verified_native_sample_only', 'created_utc': utc_now(), 'source_table': TABLE,
                'tap_url': TAP, 'documentation_url': DOC, 'rows': rows, 'fields': list(FIELDS),
                'frame': 'ICRS', 'epoch_scale': 'TCB', 'reference_epoch_jyear': 2017.5,
                'selection': f'0 <= random_index < {rows}; no magnitude, distance or quality cut',
                'completeness': 'Exact complete random-index interval and unique source IDs; not a complete Galaxy catalogue',
                'distance_policy': 'No 3D approval. Native parallax and model-derived distance_gspphot preserved separately.',
                'partitions': state['partitions'], 'files': files, 'disk': state['disk']}
            save_json(stage/'manifest.json', manifest)
            for name, info in files.items():
                require(file_sha256(stage/name) == info['sha256'], 'Galaxy publication checksum mismatch')
            os.rename(stage, destination)
    else:
        for name, info in files.items():
            require(file_sha256(destination/name) == info['sha256'], 'Changed published galaxy snapshot')
    state.update(phase='verified_published', snapshot=str(destination), completed_utc=utc_now())
    save_json(work/'state.json', state)
    return destination
