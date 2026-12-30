"""Spatially stratified Gaia sample for a labelled, model-distance Galaxy overview."""
import json
import os
import re
from pathlib import Path
import shutil
import tempfile
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from astropy import units as u
from astropy.table import vstack

from starmaps.catalog_download import ROOT, utc_now
from starmaps.gaia_download import save_json
from starmaps.gaia_galaxy import FIELDS, GIB, MIB, TAP, disk_guard, locked, native_arrow, query, require, validate
from starmaps.hipparcos_download import file_sha256
from starmaps.tap_client import TapClient
from starmaps.gaia_async import ResumableAsyncTapClient, ExecutionLimitExceeded, durable_json
from starmaps.acquisition_budget import gaia_limits, gaia_quotas

WORK = ROOT/'data/raw/in-progress/gaia-structure-v2'
OUTPUT = ROOT/'data/raw/candidates/gaia-structure-dr4'
SHELLS_PC = (0, 300, 1000, 3000, 6000, 10000, 16000, 25000, 50000, 100001)
LEVEL = 2
CELL_WIDTH = 2**(59-2*LEVEL)
RANK_INITIAL_CEILING = 1_000_000
AP_FIELDS = ('source_id', 'distance_gspphot', 'distance_gspphot_lower',
             'distance_gspphot_upper', 'libname_gspphot', 'logposterior_gspphot',
             'logpost_spread_gspphot', 'mcmcaccept_gspphot')


class StructureTapClient(TapClient):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault('timeout', 70)
        kwargs.setdefault('retries', 0)
        super().__init__(*args, **kwargs)
        self.network_requests = 0
        self.network_seconds = 0.

    def sync(self, adql, path, *, maxrec=1000, max_bytes=MIB):
        # Exact-ID AP joins can exceed URI limits. A synchronous read-only POST
        # carries the same query; the transport does not blindly retry POSTs.
        encoded = urlencode({'REQUEST': 'doQuery', 'LANG': 'ADQL', 'QUERY': adql,
                             'FORMAT': 'votable', 'MAXREC': maxrec})
        started = time.monotonic()
        self.network_requests += 1
        try:
            if len(self.base_url+'/sync?'+encoded) > 7500:
                return self.download(self.base_url+'/sync', path, max_bytes=max_bytes,
                    form={'REQUEST': 'doQuery', 'LANG': 'ADQL', 'QUERY': adql,
                          'FORMAT': 'votable', 'MAXREC': maxrec})
            return super().sync(adql, path, maxrec=maxrec, max_bytes=max_bytes)
        except OSError as error:
            error.details = {**getattr(error, 'details', {}), 'query_name': Path(path).stem,
                             'query': adql, 'elapsed_seconds': round(time.monotonic()-started, 6)}
            raise
        finally:
            self.network_seconds += time.monotonic()-started


def strata():
    # Start with the distant disc, then the outer regions, before the nearby
    # shells. Every distance band visits every sky cell.
    for shell in (5, 6, 4, 7, 3, 8, 2, 1, 0):
        cells = list(range(12*4**LEVEL))
        # The first indexed pilot near the Galactic centre verified distant
        # sources here; start there while retaining all other cells in the plan.
        first = 4050000000000000000//CELL_WIDTH
        for cell in cells[first:]+cells[:first]:
            yield {'id': f'cell-{cell:02d}-shell-{shell:02d}', 'healpix_nested_level': LEVEL,
                   'cell': cell, 'source_id_lo': cell*CELL_WIDTH, 'source_id_hi': (cell+1)*CELL_WIDTH,
                   'distance_lo_pc': SHELLS_PC[shell], 'distance_hi_pc': SHELLS_PC[shell+1]}


def coverage_order(parts):
    """Seed order: interleave base pixels and rotate bands on every sweep.

    The first 192 requests visit every sky cell and all nine distance bands;
    nine sweeps cover every pair exactly once. Work with subsets for fixtures.
    """
    cells = [base*16+child for child in range(16)
             for base in (7, 8, 9, 10, 11, 0, 1, 2, 3, 4, 5, 6)]
    shells = (5, 6, 4, 7, 3, 8, 2, 1, 0)
    order = {(cell, SHELLS_PC[shell]): sweep*192+i
             for sweep in range(9) for i, cell in enumerate(cells)
             for shell in [shells[(i+sweep) % 9]]}
    return sorted(parts, key=lambda p: order.get((p['cell'], p['distance_lo_pc']), 1728))


def pass_quotas(quota, coverage_quota):
    require(type(quota) is int and 0 < quota <= 4096, 'Quota must be 1..4096 per spatial stratum')
    if coverage_quota is None:
        return [quota]  # Compatibility with existing fixed-quota acquisitions.
    require(type(coverage_quota) is int and 0 < coverage_quota <= quota,
            'Coverage quota must be 1..final quota')
    result = [coverage_quota]
    while result[-1] < quota:
        result.append(min(quota, result[-1]*4))
    return result


def data_prefix(part):
    return part.get('data_prefix', part['id'])


def request_inventory(work):
    names = {path.name for path in work.iterdir()}
    ranked = {name.split('-ranks-limit-')[0] for name in names
              if '-ranks-limit-' in name and name.endswith('.vot')
              and name[:-4]+'.source.json' in names}
    return names, ranked


def remaining_request_estimate(work, part, target, progressive=True, inventory=None):
    """Scheduling hint only; cached evidence is fully revalidated on use."""
    name = part['id']+(f'-q{target:04d}' if progressive else '')
    names, ranked = inventory if inventory is not None else request_inventory(work)
    def cached(suffix):
        return name+suffix+'.vot' in names and name+suffix+'.source.json' in names
    missing = sum(not cached('-'+suffix) for suffix in
                  ('count-before', 'measurements', 'rank-count', 'ap', 'count-after'))
    return missing + int(name not in ranked)


def priority_queue(parts, completed, failures, work, target, *, progressive=True,
                   attempts=None, now=None):
    """Fill missing bands/cells and unvisited pairs before enriching old pairs.

    Recompute after each result. A failed cell can use a different band, while
    partial requests re-enter after cooldown (at most twice per acquisition).
    """
    now = now or datetime.now(timezone.utc)
    attempts = attempts or {}
    cell_counts = Counter(p['cell'] for p in completed.values())
    cell_stars = Counter(p['cell'] for p in completed.values() if p['sample_rows'])
    band_counts = Counter(p['distance_lo_pc'] for p in completed.values())
    inventory = request_inventory(work)
    candidates = []
    for ordinal, part in enumerate(coverage_order(parts) if progressive else parts):
        old = completed.get(part['id'])
        if old and old['sample_rows'] >= min(target, old['population_rows']):
            continue
        if attempts.get(part['id'], 0) >= 2:
            continue
        failure = failures.get(f'q{target}:{part["id"]}', {})
        retry_at = failure.get('next_retry_utc')
        if retry_at and datetime.fromisoformat(retry_at) > now:
            continue
        if progressive:
            cost = remaining_request_estimate(work, part, target, inventory=inventory)
            key = (band_counts[part['distance_lo_pc']] > 0, cell_stars[part['cell']] > 0,
                   old is not None, cost, band_counts[part['distance_lo_pc']], cell_counts[part['cell']],
                   failure.get('attempts', 0), ordinal)
        else:
            key = (ordinal,)
        candidates.append((key, part))
    return [p for _, p in sorted(candidates, key=lambda value: value[0])]


def transient_failure(error):
    return isinstance(error, OSError) and any(text in str(error) for text in
        ('TAP transport failed', 'TAP HTTP 429', 'TAP HTTP 500', 'TAP HTTP 502', 'TAP HTTP 503', 'TAP HTTP 504'))


def estimated_rank_span(completed):
    """A query-cost hint from verified first-k spacings, never a selection cut.

    Median over prefixes with at least eight rows limits small-sample noise.
    A low estimate still expands until the exact count-proven prefix is found.
    """
    estimates=[(p['max_random_index']+1)*(p['population_rows']+1)//p['sample_rows']
               for p in completed if p['sample_rows']>=8 and p.get('max_random_index') is not None]
    return int(np.median(estimates)) if len(estimates)>=3 else None


def sampling_progress(state):
    parts = state['partitions']
    def done(quota):
        return sum(p['sample_rows'] >= min(quota, p['population_rows']) for p in parts)
    return {'coverage_complete_strata': done(state.get('coverage_quota', state['quota_per_stratum'])),
            'detail_complete_strata': done(state['quota_per_stratum']),
            'completed_strata': len(parts), 'completed_rows': sum(p['sample_rows'] for p in parts)}


def predicate(part):
    return (f'source_id >= {part["source_id_lo"]} AND source_id < {part["source_id_hi"]} '
            f'AND distance_gspphot >= {part["distance_lo_pc"]} AND distance_gspphot < {part["distance_hi_pc"]} '
            'AND distance_gspphot > 0 AND classprob_dsc_combmod_star >= 0.9')


def validate_selected(table, part, expected):
    validate(table)
    require(len(table) == expected, 'Incomplete stratified sample')
    for name in ('source_id', 'random_index', 'distance_gspphot', 'classprob_dsc_combmod_star'):
        require(not np.ma.getmaskarray(table[name]).any(), 'Missing sample selector '+name)
    ids, ranks = np.asarray(table['source_id']), np.asarray(table['random_index'])
    require(np.all(ids > 0) and len(np.unique(ids)) == len(ids) and len(np.unique(ranks)) == len(ranks), 'Duplicate/invalid sample identity/rank')
    require(np.all((ids >= part['source_id_lo']) & (ids < part['source_id_hi'])), 'Wrong HEALPix cell')
    d = np.asarray(table['distance_gspphot'])
    require(np.all((d > 0) & (d >= part['distance_lo_pc']) & (d < part['distance_hi_pc'])), 'Wrong distance shell')
    require(np.all(np.asarray(table['classprob_dsc_combmod_star']) >= .9), 'Wrong star-probability selection')
    require(np.all(ranks >= 0) and np.all(ranks[1:] > ranks[:-1]), 'Random ranking not strictly increasing')
    require(not np.ma.getmaskarray(table['ra']).any() and not np.ma.getmaskarray(table['dec']).any()
            and np.all((table['ra'] >= 0) & (table['ra'] < 360)) and np.all(abs(table['dec']) <= 90)
            and np.all(table['ref_epoch'] == 2017.5), 'Invalid sky position/epoch')


def validate_ap(ap, selected):
    require(ap.colnames == list(AP_FIELDS), 'Distance uncertainty schema changed')
    for name in AP_FIELDS[1:4]:
        require(ap[name].unit is not None and ap[name].unit.to(u.pc) == 1, 'Wrong distance uncertainty unit')
    require(ap['source_id'].dtype.kind in 'iu' and not np.ma.getmaskarray(ap['source_id']).any(), 'Invalid AP identity')
    expected = {int(r['source_id']): float(r['distance_gspphot']) for r in selected}
    actual = [int(value) for value in ap['source_id']]
    require(len(actual) == len(set(actual)) and set(actual) == set(expected), 'Incomplete distance uncertainty membership')
    for row in ap:
        require(not np.ma.is_masked(row['distance_gspphot'])
                and float(row['distance_gspphot']) == expected[int(row['source_id'])],
                'Main/AP distance disagreement; source association requires review')
    # Intervals are preserved even when missing/inconsistent, with a later 3D hold.


def plan(quota=None, *, coverage_quota=None, work=WORK, output=OUTPUT, max_bytes=None, reserve=None):
    quota,coverage_quota=gaia_quotas(work,quota,coverage_quota)
    passes = pass_quotas(quota, coverage_quota)
    work, output = Path(work), Path(output)
    max_bytes, reserve = gaia_limits(work, output, max_bytes, reserve)
    work.mkdir(parents=True, exist_ok=True); output.mkdir(parents=True, exist_ok=True)
    parts = list(strata())
    # Includes raw evidence, combined native tables, retained earlier passes and
    # publication copies. The byte cap and free-space reserve also guard writes.
    estimate = len(parts)*quota*8192 + 256*MIB
    budget = disk_guard(work, output, estimate, max_bytes=max_bytes, reserve=reserve)
    return {'format': 'starmaps.gaia-structure-work', 'version': 1, 'tap_url': TAP,
            'quota_per_stratum': quota, 'maximum_rows': len(parts)*quota, 'strata_count': len(parts),
            'coverage_quota': passes[0], 'pass_quotas': passes, 'scheduler_version': 4,
            'query_mode': 'async', 'async_max_active_jobs': 1,
            'queue_policy': 'Missing bands/cells, then unvisited pairs before enrichment; within each tier recover cheap partial evidence and balance bands/cells; active UWS job first; serial requests',
            'coverage_maximum_rows': len(parts)*passes[0],
            'healpix_nested_level': LEVEL, 'shell_edges_pc': SHELLS_PC, 'fields': list(FIELDS),
            'ap_fields': AP_FIELDS, 'phase': 'planned', 'partitions': [], 'disk': budget,
            'selection': 'TOP quota ordered by Gaia random_index per HEALPix cell and published GSP-Phot distance shell; star probability >=0.9',
            'distance_method': 'Gaia DR4 ap_xp GSP-Phot median and 16th/84th percentiles; single-star model; no precision-core approval',
            'sampling': 'Stratified random prefix; per-stratum population/sample weight retained; not a volume-complete Galaxy census'}


def verify_committed(work, state):
    """Trust only hash-verified completed versions, never in-flight responses."""
    completed, ids = {}, set()
    for p in state['partitions']:
        require(p['id'] not in completed, 'Duplicate committed stratum')
        q = p.get('sample_quota', state.get('legacy_quota_per_stratum',state['quota_per_stratum']))
        require(0 < q <= state['quota_per_stratum'] and p['sample_rows'] == min(q, p['population_rows']),
                'Incomplete committed stratum')
        for name, info in p['files'].items():
            require(Path(name).name == name and (work/name).stat().st_size == info['bytes']
                    and file_sha256(work/name) == info['sha256'], 'Changed verified stratum file: '+name)
        if p['sample_rows']:
            table = pq.read_table(work/(data_prefix(p)+'-measurements.parquet'))
            ap = pq.read_table(work/(data_prefix(p)+'-ap.parquet'))
            selected = table['source_id'].to_pylist()
            require(len(selected) == p['sample_rows'] and len(set(selected)) == len(selected)
                    and not ids.intersection(selected), 'Duplicate/incomplete committed identities')
            require(set(ap['source_id'].to_pylist()) == set(selected) and ap.num_rows == len(selected),
                    'Incomplete committed distance uncertainties')
            ids.update(selected)
        completed[p['id']] = p
    return completed, ids


def combine_native(work, previous, suffix, native):
    if previous is None or not previous['sample_rows']:
        return native
    name = data_prefix(previous)+suffix+'.parquet'
    prior = pq.read_table(work/name)
    require(prior.schema.remove_metadata().equals(native.schema.remove_metadata(), check_metadata=True),
            'Changed native schema/units during sample extension')
    for key in (b'format', b'version', b'source_table', b'frame', b'epoch_scale'):
        require(prior.schema.metadata[key] == native.schema.metadata[key], 'Changed native source metadata')
    metadata = dict(native.schema.metadata)
    metadata[b'acquisition_json'] = json.dumps({
        'operation': 'append_verified_random_prefix',
        'previous_native_file': name, 'previous_sha256': file_sha256(work/name),
        'previous_rows': prior.num_rows,
        'delta_acquisition': json.loads(native.schema.metadata[b'acquisition_json'])}, sort_keys=True).encode()
    # Older files remain immutable and are included in the new evidence inventory.
    return pa.concat_tables([prior, native]).replace_schema_metadata(metadata)


def query_exact_ids(client, work, name, fields, source_table, ids, *, maxrec, max_bytes, order=None):
    """Fetch an exact ID set; bisect only proven terminal execution timeouts.

    Each leaf keeps its original VOTable/receipt. A split is a local assembly,
    explicitly labelled in Parquet provenance, never a fabricated server result.
    """
    requested = ','.join(map(str, ids))
    adql = f'SELECT {", ".join(fields)} FROM {source_table} WHERE source_id IN ({requested})'
    split_path = work/(name+'.split.json')
    # Exact-ID membership needs no database sort. Preserve any older saved
    # query verbatim, but sort newly fetched measurements locally instead.
    for saved in (work/(name+'.source.json'), work/(name+'.uws.json'), split_path):
        if saved.exists():
            old_query = json.loads(saved.read_text())['query']
            require(old_query in (adql, adql+' ORDER BY '+order) if order else old_query == adql,
                    'Changed exact-ID query checkpoint')
            adql = old_query
            break
    middle = len(ids)//2
    expected = {'query': adql, 'maxrec': maxrec, 'max_bytes': max_bytes,
                'children': [{'name': name+'-a', 'ids': ids[:middle]},
                             {'name': name+'-b', 'ids': ids[middle:]}]}
    if not split_path.exists():
        try:
            table, metadata, receipt = query(client, work, name, adql, maxrec=maxrec, max_bytes=max_bytes)
            actual = [int(value) for value in table['source_id']]
            require(len(actual) == len(ids) and len(set(actual)) == len(ids) and set(actual) == set(ids),
                    'Incomplete exact-ID batch')
            if order:
                table.sort(order)
                if not adql.endswith(' ORDER BY '+order):
                    receipt = {**receipt, 'http': {**receipt['http'], 'local_row_sort': order}}
            return table, metadata, receipt, {name+'.vot', name+'.source.json'}
        except ExecutionLimitExceeded:
            require(len(ids) > 1, 'A single-source batch exceeded the service execution limit; inspect before retrying')
            journal_path = work/(name+'.uws.json')
            job = json.loads(journal_path.read_text())
            evidence = {journal_path.name} | {job[key] for key in ('creation_file', 'status_file', 'start_file') if job.get(key)}
            client.guard(2*MIB)
            durable_json(split_path, {'format': 'starmaps.exact-id-timeout-split', 'version': 1,
                **expected, 'created_utc': utc_now(), 'parent_job_url': job['job_url'],
                'evidence': {f: {'bytes': (work/f).stat().st_size, 'sha256': file_sha256(work/f)} for f in sorted(evidence)}})
    split = json.loads(split_path.read_text())
    require(len(ids) > 1 and all(split[key] == value for key, value in expected.items()),
            'Changed exact-ID split checkpoint')
    client.acknowledge_split(work, name)
    files = set(split['evidence']) | {split_path.name}
    tables, metadata, receipts = [], None, []
    for child in split['children']:
        table, child_meta, receipt, child_files = query_exact_ids(
            client, work, child['name'], fields, source_table, child['ids'],
            maxrec=maxrec, max_bytes=max_bytes, order=order)
        require(metadata is None or metadata == child_meta, 'Changed native schema/units between exact-ID batches')
        metadata = child_meta
        tables.append(table); receipts.append(receipt); files.update(child_files)
    table = vstack(tables, join_type='exact', metadata_conflicts='error')
    if order:
        table.sort(order)
    receipt = {'query': adql, 'http': {'operation': 'local_exact_id_batch_assembly',
        'split_plan': split_path.name, 'components': receipts,
        'uws': {'files': sorted(files), 'phase': 'COMPLETED_CHILDREN_ONLY'}}}
    return table, metadata, receipt, files


def acquire_part(client, work, part, quota, previous, all_ids, progressive, rank_span_hint=None):
    name = part['id']+(f'-q{quota:04d}' if progressive else '')
    where = predicate(part)
    count, _, _ = query(client, work, name+'-count-before', f'SELECT COUNT(*) AS n FROM gaiadr4.gaia_source WHERE {where}')
    require(len(count) == 1 and int(count['n'][0]) >= 0, 'Invalid stratum population count')
    population = int(count['n'][0]); n = min(quota, population)
    if previous:
        require(population == previous['population_rows'], 'Changed stratum population during extension')
    files = set(previous['files']) if previous else set()
    files.update([name+'-count-before.vot', name+'-count-before.source.json'])
    new_ids = []
    if n:
        ceiling = RANK_INITIAL_CEILING if population > quota else 2**63-1
        if rank_span_hint and population > quota:
            ceiling=max(ceiling,min(2**63-1,(rank_span_hint*quota*2+population-1)//population))
        if previous and previous['sample_rows'] and previous.get('max_random_index') is not None:
            # A larger bound changes query cost only: the independent rank count
            # and unchanged prior prefix still prove exactly the same first-k set.
            ceiling=max(ceiling,min(2**63-1,(previous['max_random_index']+1)*quota*2//previous['sample_rows']))
        # Replay saved bounds in their original order before using a new hint.
        # Include journals so an interrupted rank query resumes with exactly
        # its saved NAME/ADQL, even before a result/receipt was downloaded.
        rank_pattern=re.compile(re.escape(name)+r'-ranks-limit-(\d+)\.(?:vot|source\.json|uws\.json)$')
        saved_bounds=sorted({int(match[1]) for path in work.glob(name+'-ranks-limit-*')
                             if (match:=rank_pattern.fullmatch(path.name))})
        require(all(0<bound<=2**63-1 for bound in saved_bounds),'Invalid saved random-rank bound')
        suggested=ceiling
        if saved_bounds: ceiling=saved_bounds.pop(0)
        while True:
            rank_name = name+f'-ranks-limit-{ceiling}'
            rank_query = f'SELECT TOP {quota} source_id, random_index FROM gaiadr4.gaia_source WHERE {where} AND random_index < {ceiling} ORDER BY random_index'
            ranked, _, _ = query(client, work, rank_name, rank_query, maxrec=quota+1, max_bytes=2*MIB)
            files.update([rank_name+'.vot', rank_name+'.source.json'])
            if len(ranked) == n:
                break
            require(len(ranked) < n and ceiling < 2**63-1, 'Incomplete rank-prefix search')
            ceiling = saved_bounds.pop(0) if saved_bounds else min(max(ceiling*8,suggested),2**63-1)
        require(ranked.colnames == ['source_id', 'random_index'] and len(ranked) == n
                and all(ranked[f].dtype.kind in 'iu' and not np.ma.getmaskarray(ranked[f]).any()
                        for f in ranked.colnames), 'Invalid ranked identity selection')
        rank_ids = [int(v) for v in ranked['source_id']]
        ranks = [int(v) for v in ranked['random_index']]
        require(len(set(rank_ids)) == n and len(set(ranks)) == n
                and ranks[0] >= 0 and all(a < b for a,b in zip(ranks, ranks[1:])), 'Invalid random-rank prefix')
        old_n = previous['sample_rows'] if previous else 0
        if old_n:
            prior = pq.read_table(work/(data_prefix(previous)+'-measurements.parquet'), columns=['source_id','random_index'])
            require(prior['source_id'].to_pylist() == rank_ids[:old_n]
                    and prior['random_index'].to_pylist() == ranks[:old_n], 'Extension changed verified random prefix')
        new_ids = rank_ids[old_n:]
        require(new_ids and not all_ids.intersection(new_ids), 'Duplicate identity across spatial strata')
        selected, meta, info, evidence = query_exact_ids(client, work, name+'-measurements',
            FIELDS, 'gaiadr4.gaia_source', new_ids, maxrec=quota+1, max_bytes=16*MIB, order='random_index')
        files.update(evidence)
        validate_selected(selected, part, n-old_n)
        require(list(selected['source_id']) == new_ids and list(selected['random_index']) == ranks[old_n:],
                'Measurements differ from ranked selection')
        prefix, _, _ = query(client, work, name+'-rank-count',
            f'SELECT COUNT(*) AS n FROM gaiadr4.gaia_source WHERE {where} AND random_index <= {ranks[-1]}')
        require(len(prefix) == 1 and int(prefix['n'][0]) == n, 'Incomplete random-rank prefix')
        files.update([name+'-rank-count.vot', name+'-rank-count.source.json'])
        ap, ap_meta, ap_info, evidence = query_exact_ids(client, work, name+'-ap',
            AP_FIELDS, 'gaiadr4.ap_xp', sorted(new_ids), maxrec=quota+1, max_bytes=8*MIB)
        files.update(evidence)
        validate_ap(ap, selected)
        for suffix, table, metadata, receipt in [('-measurements', selected, meta, info), ('-ap', ap, ap_meta, ap_info)]:
            native = native_arrow(table, {'query': receipt['query'], 'http': receipt['http'], 'field_metadata': metadata},
                                  source_table='gaiadr4.ap_xp' if suffix == '-ap' else 'gaiadr4.gaia_source')
            native = combine_native(work, previous, suffix, native)
            require(native.num_rows == n, 'Incomplete combined native sample')
            typed = work/(name+suffix+'.parquet')
            if not typed.exists():
                temp = typed.with_suffix('.parquet.part'); pq.write_table(native, temp, compression='zstd')
                require(native.equals(pq.read_table(temp), check_metadata=True), 'Structure native round trip mismatch')
                os.replace(temp, typed)
            else:
                require(native.equals(pq.read_table(typed), check_metadata=True), 'Changed structure Parquet checkpoint')
            files.add(name+suffix+'.parquet')
    after, _, _ = query(client, work, name+'-count-after', f'SELECT COUNT(*) AS n FROM gaiadr4.gaia_source WHERE {where}')
    require(len(after) == 1 and int(after['n'][0]) == population, 'Changed stratum population count')
    files.update([name+'-count-after.vot', name+'-count-after.source.json'])
    # UWS job journals and final descriptors are immutable once downloaded.
    # Carry them into the same checksum inventory as the native measurements.
    for filename in list(files):
        if filename.endswith('.source.json'):
            receipt = json.loads((work/filename).read_text())
            for evidence in receipt['http'].get('uws', {}).get('files', []):
                require(Path(evidence).name == evidence, 'Invalid UWS evidence path')
                files.add(evidence)
    result = {**part, 'population_rows': population, 'sample_rows': n,
              'inclusion_probability': n/population if population else None,
              'population_weight': population/n if n else None,
              'max_random_index': ranks[-1] if n else None,
              'files': {f: {'bytes': (work/f).stat().st_size, 'sha256': file_sha256(work/f)} for f in sorted(files)}}
    if progressive:
        result.update(sample_quota=quota, data_prefix=name)
    return result, new_ids


def acquire(quota=None, *, coverage_quota=None, work=WORK, output=OUTPUT, max_bytes=None,
            reserve=None, client=None, progress=print, query_mode='async', adopt_async_job=None):
    work, output = Path(work), Path(output)
    quota,coverage_quota=gaia_quotas(work,quota,coverage_quota)
    max_bytes, reserve = gaia_limits(work, output, max_bytes, reserve)
    proposed = plan(quota, coverage_quota=coverage_quota, work=work, output=output, max_bytes=max_bytes, reserve=reserve)
    require(query_mode in ('async', 'sync'), 'Query mode must be async or sync')
    client = client or (ResumableAsyncTapClient(TAP,
        guard=lambda pending: disk_guard(work, output, pending, max_bytes=max_bytes, reserve=reserve),
        progress=progress) if query_mode == 'async' else StructureTapClient(TAP))
    with locked(work):
        existing_state=work/'state.json'
        if existing_state.exists():
            require(json.loads(existing_state.read_text()).get('query_mode')!='bulk-parquet',
                    'This workspace uses the verified bulk downloader; use scripts/download_gaia_bulk.py run to resume it')
        if adopt_async_job:
            require(isinstance(client, ResumableAsyncTapClient), 'Adoption requires asynchronous transport')
            client.adopt(work, *adopt_async_job)
        require(query_mode != 'sync' or not ResumableAsyncTapClient.active(work),
                'Resume the outstanding asynchronous job before switching transport')
        state_path = work/'state.json'
        state = json.loads(state_path.read_text()) if state_path.exists() else proposed
        if state_path.exists():
            require(state['format'] == proposed['format'] and state['quota_per_stratum'] <= quota
                    and state['fields'] == list(FIELDS) and state['shell_edges_pc'] == list(SHELLS_PC)
                    and state['healpix_nested_level'] == LEVEL and state['tap_url'] == TAP
                    and state['ap_fields'] == list(AP_FIELDS),
                    'Incompatible structure checkpoint; preserve it and use a new directory')
        completed, all_ids = verify_committed(work, state)
        if state['quota_per_stratum'] < quota:
            backup=work/f'state-before-q{quota}.json'
            if not backup.exists(): shutil.copy2(state_path,backup)
            state.setdefault('legacy_quota_per_stratum',state['quota_per_stratum'])
            state['quota_per_stratum']=quota
            state['maximum_rows']=proposed['maximum_rows']
        require(coverage_quota is not None or not any('data_prefix' in p for p in completed.values()),
                'Progressive checkpoint requires an explicit coverage quota')
        require(set(completed) <= {p['id'] for p in strata()}, 'Unplanned committed stratum')
        if state_path.exists() and state.get('scheduler_version', 1) < 2:
            # Keep the original checkpoint as well as every original native file.
            backup = work/'state-before-coverage-v2.json'
            require(not backup.exists(), 'Migration checkpoint already exists; inspect before replacing')
            shutil.copy2(state_path, backup)
        if state_path.exists() and state.get('scheduler_version', 1) < 3:
            backup = work/'state-before-priority-v3.json'
            require(not backup.exists(), 'Priority migration checkpoint already exists; inspect before replacing')
            shutil.copy2(state_path, backup)
        if state_path.exists() and state.get('scheduler_version',1)<4:
            backup=work/'state-before-priority-v4.json'
            if not backup.exists():shutil.copy2(state_path,backup)
        for key in ('coverage_quota', 'pass_quotas', 'scheduler_version', 'coverage_maximum_rows', 'queue_policy'):
            state[key] = proposed[key]
        state.update(phase='downloading', started_utc=state.get('started_utc', utc_now()), disk=proposed['disk'],
                     query_mode=query_mode, async_max_active_jobs=1)
        state.update(sampling_progress(state))
        save_json(state_path, state)
        schema, _, _ = query(client, work, 'schema', f'SELECT TOP 0 {", ".join(FIELDS)} FROM gaiadr4.gaia_source')
        validate(schema)
        failures = state.setdefault('deferred_strata', {})
        previous_metrics = dict(state.get('request_metrics', {}))
        def metrics():
            return {'network_requests': previous_metrics.get('network_requests', 0)+getattr(client,'network_requests',0),
                    'network_seconds': previous_metrics.get('network_seconds', 0)+getattr(client,'network_seconds',0)}

        schedule=[(target,False) for target in state['pass_quotas']]
        active=ResumableAsyncTapClient.active(work)
        if active:
            for part in strata():
                prefix=part['id']+'-q'
                if active['name'].startswith(prefix):
                    pending_target=int(active['name'][len(prefix):].split('-',1)[0])
                    if pending_target not in state['pass_quotas']:
                        schedule.insert(0,(pending_target,True))
                    break
        for target, resume_only in schedule:
            state['active_pass_quota'] = target
            save_json(state_path, state)
            attempts = Counter()
            consecutive_failures = 0
            while True:
                ordered = priority_queue(list(strata()), completed, failures, work, target,
                                         progressive=coverage_quota is not None, attempts=attempts)
                active = ResumableAsyncTapClient.active(work)
                if active:
                    # The prior job owns the next operation even during cooldown;
                    # do not leak queued jobs by skipping ahead to another cell.
                    matches = [p for p in strata() if active['name'].startswith(
                        p['id']+(f'-q{target:04d}-' if coverage_quota is not None else '-'))]
                    if not matches and all(p['id'] in completed and completed[p['id']]['sample_rows'] >=
                                           min(target, completed[p['id']]['population_rows']) for p in strata()):
                        break  # A resumed job belongs to a later detail pass.
                    require(len(matches) == 1, 'Active asynchronous query does not match this pass')
                    ordered = matches
                if not ordered:
                    break
                part = ordered[0]
                attempts[part['id']] += 1
                old = completed.get(part['id'])
                if old and old['sample_rows'] >= min(target, old['population_rows']):
                    continue
                disk_guard(work, output, 64*MIB, max_bytes=max_bytes, reserve=reserve)
                progress(f'Gaia coverage q{target}: {part["id"]}; {part["distance_lo_pc"]:,}..{part["distance_hi_pc"]:,} pc; count/query', flush=True)
                failure_key = f'q{target}:{part["id"]}'
                state['active_request'] = {'id': part['id'], 'cell': part['cell'],
                    'distance_lo_pc': part['distance_lo_pc'], 'distance_hi_pc': part['distance_hi_pc'],
                    'target': target, 'started_utc': utc_now(),
                    'minimum_remaining_requests': remaining_request_estimate(work, part, target, coverage_quota is not None)}
                hint=estimated_rank_span(completed.values())
                state['active_request']['rank_span_hint']=hint
                save_json(state_path, state)
                began = time.monotonic()
                before_requests = getattr(client,'network_requests',0)
                try:
                    result, new_ids = acquire_part(client, work, part, target, old, all_ids, coverage_quota is not None,rank_span_hint=hint)
                except OSError as error:
                    if not transient_failure(error):
                        raise
                    consecutive_failures += 1
                    details = getattr(error, 'details', {})
                    attempt = failures.get(failure_key, {}).get('attempts', 0)+1
                    delay = max(min(30*2**min(attempt-1,4), 480), details.get('retry_after_seconds') or 0)
                    retry_at = (datetime.now(timezone.utc)+timedelta(seconds=delay)).isoformat()
                    failures[failure_key] = {'error': str(error), 'time_utc': utc_now(), 'attempts': attempt,
                        'next_retry_utc': retry_at, 'request': details}
                    state.update(request_metrics=metrics(), last_request_seconds=time.monotonic()-began)
                    state.pop('active_request',None)
                    save_json(state_path, state)
                    progress(f'Deferred {failure_key}; retry after {delay:g}s; checkpoint preserved: {error}', flush=True)
                    body = details.get('body_excerpt','').lower()
                    global_busy = (details.get('status') == 429 or details.get('retry_after_seconds') is not None
                                   or details.get('async_active_job', False)
                                   or ('maximum number' in body and ('queued' in body or 'synchronous' in body)))
                    if consecutive_failures >= 3 or global_busy:
                        error.retry_after_seconds = delay
                        raise
                    continue
                consecutive_failures = 0
                failures.pop(failure_key, None)
                if old:
                    state.setdefault('partition_history', []).append(old)
                    state['partitions'][state['partitions'].index(old)] = result
                else:
                    state['partitions'].append(result)
                completed[part['id']] = result
                all_ids.update(new_ids)
                state.update(sampling_progress(state), disk=disk_guard(work, output, max_bytes=max_bytes, reserve=reserve),
                             request_metrics=metrics(), last_verified_utc=utc_now(),
                             last_request_seconds=round(time.monotonic()-began,6),
                             last_partition_network_requests=getattr(client,'network_requests',0)-before_requests)
                state.pop('active_request',None)
                save_json(state_path, state)
                progress(f'Verified {part["id"]}: {result["sample_rows"]:,}/{result["population_rows"]:,}; '
                         f'coverage {state["coverage_complete_strata"]}/{state["strata_count"]}; '
                         f'detail {state["detail_complete_strata"]}/{state["strata_count"]}; '
                         f'{state["completed_rows"]:,} rows', flush=True)
                if resume_only: break
            if not resume_only and any(p['id'] not in completed or completed[p['id']]['sample_rows'] < min(target, completed[p['id']]['population_rows']) for p in strata()):
                raise OSError('TAP transport failed: coverage pass has deferred strata; detail remains paused')
        return publish(work, output, state, max_bytes, reserve)


def publish(work, output, state, max_bytes, reserve):
    quota = state['quota_per_stratum']
    require(len(state['partitions']) == len(list(strata())), 'Incomplete spatial coverage')
    selected_files = {'schema.vot', 'schema.source.json'} | {f for p in state['partitions'] for f in p['files']}
    schema_receipt = json.loads((work/'schema.source.json').read_text())
    selected_files.update(schema_receipt['http'].get('uws', {}).get('files', []))
    disk_guard(work, output, sum((work/f).stat().st_size for f in selected_files)+MIB, max_bytes=max_bytes, reserve=reserve)
    import hashlib
    key = hashlib.sha256(json.dumps(state['partitions'], sort_keys=True).encode()).hexdigest()[:16]
    destination = output/f'gaia-dr4-structure-q{quota}-v1-{key}'
    files = {f: {'bytes': (work/f).stat().st_size, 'sha256': file_sha256(work/f)} for f in selected_files}
    if not destination.exists():
        with tempfile.TemporaryDirectory(dir=output, prefix='.staging-') as d:
            stage = Path(d)
            for f in selected_files:
                shutil.copy2(work/f, stage/f)
                require(file_sha256(stage/f) == files[f]['sha256'], 'Structure publication checksum changed')
            save_json(stage/'manifest.json', {**state, 'format': 'starmaps.gaia-structure-snapshot',
                'phase': 'verified_native_stratified_sample_only', 'files': files, 'created_utc': utc_now()})
            os.rename(stage, destination)
    else:
        for f, info in files.items():
            require(file_sha256(destination/f) == info['sha256'], 'Published structure sample changed')
    state.update(phase='verified_published', snapshot=str(destination))
    save_json(work/'state.json', state)
    return destination
