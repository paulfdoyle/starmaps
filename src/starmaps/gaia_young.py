"""Gaia DR4 hot-star acquisition and explicit, uncertainty-preserving selections."""
if not __debug__:
    raise RuntimeError('Scientific verification requires Python without -O')

from concurrent.futures import ThreadPoolExecutor, as_completed
import fcntl
import hashlib
import json
from pathlib import Path
import shutil
import threading
import time

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import duckdb

from starmaps.catalog_download import ROOT, utc_now
from starmaps.gaia_async import durable_json
from starmaps.gaia_bulk import native_table
from starmaps.gaia_bulk_transport import BulkStore, region_bounds
from starmaps.hipparcos_download import file_sha256

GIB = 1024**3
WORK = ROOT/'data/raw/candidates/gaia-young-dr4-v1'
HOT_ROWS = 13_045_699
HOT_PRODUCTS = {'hot': 'Astrophysical_parameters/ApHot'}
PARENT_PREDICATE = "h.flags_esphs IN ('0','1') AND h.teff_esphs>10000"
XP_EXTRA = [n+suffix for n in ['azero_gspphot', 'ag_gspphot', 'abp_gspphot',
            'arp_gspphot', 'ebpminrp_gspphot', 'absmag_g_gspphot', 'age_gspphot']
            for suffix in ['', '_lower', '_upper']] + [
            'logposterior_gspphot', 'loglikelihood_gspphot', 'logpost_spread_gspphot',
            'mcmcaccept_gspphot', 'libname_gspphot']
SOURCE_EXTRA = ['tentative_parallax_bias', 'astrometric_excess_noise',
                'visibility_periods_used', 'ipd_frac_multi_peak', 'ipd_frac_odd_win',
                'ipd_gof_harmonic_amplitude']


def quote(value):
    return "'"+str(value).replace("'", "''")+"'"


def guard(root, pending=0):
    # Other archive/cache writers leave >=20 GiB; this worker leaves 24 GiB,
    # including room for up to eight concurrently reserved small native files.
    if shutil.disk_usage(root).free-pending < 24*GIB:
        raise OSError('Young-star working reserve reached; checkpoints retained')
    used = sum(p.stat().st_size for p in Path(root).rglob('*') if p.is_file())
    if used+pending > 16*GIB:
        raise OSError('Young-star 16 GiB workspace cap reached; checkpoints retained')


def verify_hot_file(path, receipt):
    assert file_sha256(path) == receipt['sha256']
    native = pq.ParquetFile(path)
    empty = pa.Table.from_batches([], schema=native.schema_arrow)
    _, definitions = native_table(empty, native.schema_arrow.names)
    units = {d['name']: d['unit'] for d in definitions}
    assert units['teff_esphs'] == 'K' and units['ag_esphs'] == 'mag'
    lo, hi = region_bounds(receipt['entry']['region'])
    rows = 0
    previous = None
    minimum = None
    for batch in native.iter_batches(columns=['source_id'], batch_size=65536):
        ids = batch['source_id'].to_numpy(zero_copy_only=False)
        assert ids.dtype == np.int64 and not batch['source_id'].null_count
        assert np.all(ids >= lo) and np.all(ids < hi) and np.all(ids[1:] > ids[:-1])
        if len(ids):
            assert previous is None or ids[0] > previous
            minimum = int(ids[0]) if minimum is None else minimum
            previous = int(ids[-1])
        rows += len(ids)
    assert rows == native.metadata.num_rows
    return {'path': str(Path(path).resolve()), 'rows': rows, 'sha256': receipt['sha256'],
            'entry': receipt['entry'], 'id_min': minimum, 'id_max': previous,
            'fields': definitions,
            'native_schema_sha256': hashlib.sha256(native.schema_arrow.serialize()).hexdigest()}


def download_hot(root=WORK, workers=8):
    root = Path(root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    assert 1 <= workers <= 8
    with (root/'.hot.lock').open('w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        guard(root)
        folder = root/'hot'
        folder.mkdir(exist_ok=True)
        if (folder/'manifest.json').exists():
            old = json.loads((folder/'manifest.json').read_text())
            assert old['status'] == 'verified' and old['rows'] == HOT_ROWS
            assert file_sha256(folder/'plan.json') == old['plan_sha256']
            for item in old['files']:
                assert file_sha256(item['path']) == item['sha256']
                assert pq.ParquetFile(item['path']).metadata.num_rows == item['rows']
            # A complete immutable catalogue is rechecked without resetting
            # counters or making another network request.
            return old
        def store_for(i):
            work = folder/f'worker-{i}'
            return BulkStore(work, work=work, output=work/'unused',
                             products=HOT_PRODUCTS, transfer_limit=None,
                             cache_limit=2*GIB, max_bytes=2*GIB, reserve=24*GIB)
        stores = [store_for(i) for i in range(workers)]
        entries = stores[0].manifests()['hot']
        total_bytes = sum(e['bytes'] for e in entries)
        assert total_bytes < 2*GIB
        # Pin the complete official inventory and assignment for safe resume.
        plan = {'format': 'starmaps.ap-hot-plan.v1', 'workers': workers,
                'entries': entries, 'official_native_bytes': total_bytes,
                'expected_official_rows': HOT_ROWS}
        plan_path = folder/'plan.json'
        if plan_path.exists():
            assert json.loads(plan_path.read_text()) == plan, 'Changed hot catalogue plan'
        else:
            durable_json(plan_path, plan)
        completed = []
        mutex = threading.Lock()
        started = time.monotonic()
        def publish(phase):
            value = {'format': 'starmaps.ap-hot-progress.v1', 'updated_utc': utc_now(),
                     'phase': phase, 'files': len(completed), 'total_files': len(entries),
                     'rows': sum(p['rows'] for p in completed),
                     'official_native_bytes': total_bytes,
                     'verified_native_bytes': sum(p['entry']['bytes'] for p in completed),
                     'elapsed_seconds': time.monotonic()-started,
                     'physical_free_bytes': shutil.disk_usage(root).free}
            durable_json(folder/'progress.json', value)
            return value
        def run_worker(i):
            store = stores[i]
            for entry in entries[i::workers]:
                path, receipt = store.download(entry)
                proof = verify_hot_file(path, receipt)
                with mutex:
                    completed.append(proof)
                    if len(completed) % 40 == 0:
                        guard(root)
                        print(json.dumps(publish('downloading')), flush=True)
        publish('downloading')
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for future in as_completed([pool.submit(run_worker, i) for i in range(workers)]):
                future.result()
        assert len(completed) == len(entries)
        assert sum(p['rows'] for p in completed) == HOT_ROWS
        ranges = sorted((p['id_min'], p['id_max']) for p in completed if p['rows'])
        assert all(a[1] < b[0] for a, b in zip(ranges, ranges[1:]))
        manifest = {'format': 'starmaps.ap-hot-native.v1', 'status': 'verified',
                    'created_utc': utc_now(), 'rows': HOT_ROWS,
                    'plan_sha256': file_sha256(plan_path),
                    'all_native_fields_retained': True,
                    'files': sorted(completed, key=lambda p: p['entry']['path'])}
        guard(root, 16*1024**2)
        durable_json(folder/'manifest.json', manifest)
        print(json.dumps(publish('complete')), flush=True)
        return manifest


def enrichment_query(cell):
    assert 0 <= cell < 48
    lo, hi = cell*2**57, (cell+1)*2**57
    fields = ['h.source_id'] + ['a.'+n for n in XP_EXTRA] + ['s.'+n for n in SOURCE_EXTRA]
    return ('SELECT '+','.join(fields)+' FROM gaiadr4.ap_hot AS h '
            'LEFT OUTER JOIN gaiadr4.ap_xp AS a ON a.source_id=h.source_id '
            'LEFT OUTER JOIN gaiadr4.gaia_source AS s ON s.source_id=h.source_id '
            f'WHERE {PARENT_PREDICATE} AND h.source_id>={lo} AND h.source_id<{hi}')


def download_enrichment(root=WORK, workers=2):
    from starmaps.gaia_async import ResumableAsyncTapClient
    from starmaps.gaia_download import TAP_URL, read_result
    from starmaps.gaia_galaxy import native_arrow
    root = Path(root).resolve()
    assert 1 <= workers <= 2
    hot_path = root/'hot/manifest.json'
    hot = json.loads(hot_path.read_text())
    assert hot['status'] == 'verified' and hot['rows'] == HOT_ROWS
    folder = root/'enrichment'
    folder.mkdir(exist_ok=True)
    with (root/'.enrichment.lock').open('w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        guard(root)
        db = duckdb.connect()
        db.execute("SET memory_limit='1GB'")
        db.execute('SET threads=2')
        db.from_parquet([p['path'] for p in hot['files']]).create_view('h')
        parent = db.execute('SELECT source_id FROM h WHERE '+PARENT_PREDICATE+' ORDER BY source_id').fetchnumpy()['source_id']
        assert parent.dtype == np.int64 and np.all(parent[1:] > parent[:-1])
        db.close()
        # Exact membership comes from the independently downloaded whole table,
        # not a second potentially truncated remote query.
        plan = {'format': 'starmaps.hot-enrichment-plan.v1', 'hot_manifest_sha256': file_sha256(hot_path),
                'parent_predicate': PARENT_PREDICATE, 'parent_rows': len(parent),
                'parent_ids_sha256': hashlib.sha256(parent.astype('<i8').tobytes()).hexdigest(),
                'workers': workers, 'queries': [enrichment_query(i) for i in range(48)]}
        if (folder/'plan.json').exists():
            assert json.loads((folder/'plan.json').read_text()) == plan, 'Changed enrichment plan'
        else:
            durable_json(folder/'plan.json', plan)
        if (folder/'manifest.json').exists():
            old=json.loads((folder/'manifest.json').read_text())
            assert old['status']=='verified' and old['parent_rows']==len(parent)
            assert old['plan_sha256']==file_sha256(folder/'plan.json')
            for item in old['partitions']:
                assert file_sha256(item['path'])==item['sha256']
                assert file_sha256(item['native_path'])==item['native_sha256']
                cell=item['cell']
                expected=parent[(parent>=cell*2**57)&(parent<(cell+1)*2**57)]
                ids=pq.read_table(item['path'],columns=['source_id'])['source_id'].to_numpy()
                np.testing.assert_array_equal(np.sort(ids),expected)
            return old
        done = []
        mutex = threading.Lock()
        def publish(phase):
            value = {'phase': phase, 'updated_utc': utc_now(), 'partitions': len(done),
                     'total_partitions': 48, 'rows': sum(p['rows'] for p in done),
                     'expected_rows': len(parent), 'physical_free_bytes': shutil.disk_usage(root).free}
            durable_json(folder/'progress.json', value)
            print(json.dumps(value), flush=True)
        def lane(i):
            work = folder/f'lane-{i}'
            work.mkdir(exist_ok=True)
            client = ResumableAsyncTapClient(TAP_URL, guard=lambda pending=0: guard(root, pending),
                                            max_wait=600, poll_seconds=2)
            for cell in range(i, 48, workers):
                expected = parent[(parent >= cell*2**57) & (parent < (cell+1)*2**57)]
                query = enrichment_query(cell)
                native_path = work/f'cell-{cell:02}.vot'
                typed = native_path.with_suffix('.parquet')
                proof = native_path.with_suffix('.verified.json')
                if proof.exists():
                    info = json.loads(proof.read_text())
                    assert info['query'] == query and info['rows'] == len(expected)
                    assert file_sha256(typed) == info['sha256']
                    assert file_sha256(native_path) == info['native_sha256']
                    result = pq.read_table(typed, columns=['source_id'])
                else:
                    maximum = max(8*1024**2, int(len(expected))*2500+4*1024**2)
                    assert maximum < 1024**3, 'Subdivide oversized enrichment query'
                    guard(root, maximum*2)
                    receipt = client.sync(query, native_path, maxrec=len(expected)+1, max_bytes=maximum)
                    table, fields = read_result(native_path)
                    assert table.colnames == ['source_id']+XP_EXTRA+SOURCE_EXTRA
                    assert table['source_id'].dtype == np.dtype('int64')
                    for n, unit in [('ag_gspphot','mag'), ('azero_gspphot','mag'),
                                    ('tentative_parallax_bias','mas'), ('age_gspphot','Gyr')]:
                        from astropy import units as u
                        assert table[n].unit is not None and table[n].unit.to(u.Unit(unit)) == 1
                    result = native_arrow(table, {'query': query, 'http': receipt, 'fields': fields},
                                          source_table='gaiadr4.ap_hot LEFT JOIN ap_xp LEFT JOIN gaia_source')
                    np.testing.assert_array_equal(np.sort(result['source_id'].to_numpy()), expected)
                    guard(root, result.nbytes*2+8*1024**2)
                    temp = typed.with_suffix('.parquet.part')
                    pq.write_table(result, temp, compression='zstd')
                    assert result.equals(pq.read_table(temp), check_metadata=True)
                    temp.replace(typed)
                    info = {'cell': cell, 'rows': len(result), 'query': query, 'path': str(typed),
                            'sha256': file_sha256(typed), 'native_sha256': file_sha256(native_path),
                            'native_path': str(native_path), 'http': receipt, 'fields': fields}
                    durable_json(proof, info)
                np.testing.assert_array_equal(np.sort(result['source_id'].to_numpy()), expected)
                with mutex:
                    done.append(info)
                    publish('downloading')
        publish('starting')
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for future in as_completed([pool.submit(lane, i) for i in range(workers)]):
                future.result()
        assert len(done) == 48 and sum(p['rows'] for p in done) == len(parent)
        manifest = {'format': 'starmaps.hot-enrichment.v1', 'status': 'verified',
                    'created_utc': utc_now(), 'parent_rows': len(parent),
                    'plan_sha256': file_sha256(folder/'plan.json'), 'partitions': sorted(done, key=lambda p:p['cell'])}
        durable_json(folder/'manifest.json', manifest)
        publish('complete')
        return manifest


def native_hot_schema(schema):
    _, definitions = native_table(pa.Table.from_batches([], schema=schema), schema.names)
    return pa.schema([pa.field(f.name, f.type, nullable=True, metadata={
        'unit': d['unit'] or '1', 'native_field_json': json.dumps(d, sort_keys=True),
        'source_table': 'gaiadr4.ap_hot'}) for f, d in zip(schema, definitions)],
        metadata={'format': 'starmaps.gaia-hot-parent.v1', 'release': 'DR4'})


def exact_left_join(parent, other, prefix):
    """Append native fields without replacing unknowns or rounding int64 IDs."""
    wanted = parent['source_id'].to_numpy()
    ids = other['source_id'].to_numpy()
    assert ids.dtype == np.int64 and np.all(ids[1:] > ids[:-1])
    index = np.searchsorted(ids, wanted)
    matched = index < len(ids)
    matched[matched] &= ids[index[matched]] == wanted[matched]
    take = pa.array(index, mask=~matched, type=pa.int64())
    for field in other.schema:
        if field.name == 'source_id':
            continue
        values = pc.take(other[field.name], take)
        parent = parent.append_column(pa.field(prefix+field.name, field.type, nullable=True,
                                               metadata=field.metadata), values)
    return parent, int(matched.sum())


def extract_parent_base(root=WORK, archive=None):
    """All quality-0/1 hot parents, including missing-distance/sky-only records."""
    from starmaps.gaia_archive import AP_FIELDS
    root = Path(root).resolve()
    archive = Path(archive or ROOT/'data/raw/candidates/gaia-archive-v1').resolve()
    folder = root/'base'
    folder.mkdir(exist_ok=True)
    source_fields = ['source_id', 'ra', 'dec', 'ref_epoch', 'parallax', 'parallax_error',
                     'ra_error', 'dec_error', 'phot_g_mean_mag', 'phot_bp_mean_mag',
                     'phot_rp_mean_mag', 'ruwe', 'unreliable_astrometry',
                     'unreliable_g_photometry', 'classprob_dsc_combmod_star', 'distance_gspphot']
    with (root/'.base.lock').open('w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        hot_path = root/'hot/manifest.json'
        hot = json.loads(hot_path.read_text())
        inventory = {}
        for path in sorted(archive.glob('worker-*/retained/*.json')):
            proof = json.loads(path.read_text())
            assert proof['status'] == 'verified' and proof['all_native_rows_retained']
            region = proof['entry']['region']
            product = proof['entry']['product']
            proof['path'] = str(path.parent/proof['file'])
            inventory.setdefault(region, {'source': [], 'ap': []})[product].append(proof)
        assert sum(p['rows'] for v in inventory.values() for p in v['source']) == 2_000_033_276
        assert sum(p['rows'] for v in inventory.values() for p in v['ap']) == 999_939_280
        inputs = {'format': 'starmaps.hot-base-inputs.v1', 'archive': inventory,
                  'hot_manifest_sha256': file_sha256(hot_path), 'parent_predicate': PARENT_PREDICATE,
                  'source_fields': source_fields, 'ap_fields': AP_FIELDS}
        if (folder/'inputs.json').exists():
            assert json.loads((folder/'inputs.json').read_text()) == inputs
        else:
            durable_json(folder/'inputs.json', inputs)
        if (folder/'manifest.json').exists():
            old=json.loads((folder/'manifest.json').read_text())
            assert old['status']=='verified' and old['inputs_sha256']==file_sha256(folder/'inputs.json')
            for item in old['files']:
                if item['rows']:
                    assert file_sha256(item['path'])==item['sha256']
                    assert pq.ParquetFile(item['path']).metadata.num_rows==item['rows']
            return old
        done = []
        for number, item in enumerate(hot['files'], 1):
            region = item['entry']['region']
            out = folder/f'region-{region}.parquet'
            proof_path = out.with_suffix('.json')
            if proof_path.exists():
                proof = json.loads(proof_path.read_text())
                assert (proof['rows'] == 0 and proof['path'] is None) or file_sha256(out) == proof['sha256']
                done.append(proof)
                continue
            guard(root, 64*1024**2)
            assert file_sha256(item['path']) == item['sha256']
            native = pq.read_table(item['path'])
            parent = native.filter(pc.and_(pc.is_in(native['flags_esphs'],
                                  value_set=pa.array(['0', '1'])), pc.greater(native['teff_esphs'], 10000)))
            parent = parent.cast(native_hot_schema(parent.schema))
            counts = {}
            if not len(parent):
                # Empty regions still have a receipt and contribute to complete
                # parent accounting; no empty native measurements are invented.
                proof = {'region': region, 'rows': 0, 'path': None, 'sha256': None}
                durable_json(proof_path, proof)
                done.append(proof)
                continue
            wanted = parent['source_id'].to_numpy()
            for kind, fields, prefix in [('source', source_fields, 's_'), ('ap', AP_FIELDS, 'a_')]:
                parts = []
                for evidence in sorted(inventory[region][kind], key=lambda p:p['id_min']):
                    path = Path(evidence['path'])
                    assert path.stat().st_size == evidence['bytes']
                    pf = pq.ParquetFile(path)
                    assert pf.metadata.num_rows == evidence['rows']
                    # Check all retained bytes before consuming immutable data.
                    assert file_sha256(path) == evidence['sha256']
                    if evidence['id_max'] < wanted[0] or evidence['id_min'] > wanted[-1]:
                        continue
                    for batch in pf.iter_batches(columns=fields, batch_size=65536, use_threads=False):
                        ids = batch['source_id'].to_numpy()
                        index = np.searchsorted(wanted, ids)
                        keep = index < len(wanted)
                        keep[keep] &= wanted[index[keep]] == ids[keep]
                        if keep.any():
                            parts.append(pa.Table.from_batches([batch]).filter(pa.array(keep)))
                schema = pq.read_schema(inventory[region][kind][0]['path'])
                schema = pa.schema([schema.field(n) for n in fields])
                matches = pa.concat_tables(parts) if parts else pa.Table.from_batches([], schema=schema)
                parent, counts[kind] = exact_left_join(parent, matches, prefix)
            # Preserve the equality check and original uncertainty intervals.
            sd, ad = [parent[n].to_numpy() for n in ['s_distance_gspphot', 'a_distance_gspphot']]
            both = np.isfinite(sd) & np.isfinite(ad)
            np.testing.assert_array_equal(sd[both], ad[both])
            temp = out.with_suffix('.parquet.part')
            guard(root, parent.nbytes*2+16*1024**2)
            pq.write_table(parent, temp, compression='zstd')
            assert parent.equals(pq.read_table(temp), check_metadata=True)
            temp.replace(out)
            proof = {'region': region, 'rows': len(parent), 'path': str(out),
                     'sha256': file_sha256(out), 'matched_source_rows': counts['source'],
                     'matched_ap_rows': counts['ap']}
            durable_json(proof_path, proof)
            done.append(proof)
            if number % 25 == 0:
                value = {'phase': 'extracting', 'regions': number, 'total_regions': len(hot['files']),
                         'rows': sum(p['rows'] for p in done), 'updated_utc': utc_now()}
                durable_json(folder/'progress.json', value)
                print(json.dumps(value), flush=True)
        db = duckdb.connect()
        db.from_parquet([p['path'] for p in done if p['rows']]).create_view('parents')
        actual, unique = db.execute('SELECT count(*), count(DISTINCT source_id) FROM parents').fetchone()
        assert actual == unique == sum(p['rows'] for p in done)
        db.close()
        manifest = {'format': 'starmaps.hot-base.v1', 'status': 'verified',
                    'created_utc': utc_now(), 'rows': actual, 'files': done,
                    'inputs_sha256': file_sha256(folder/'inputs.json')}
        durable_json(folder/'manifest.json', manifest)
        print(json.dumps({'phase': 'complete', 'parent_rows': actual}), flush=True)
        return manifest
