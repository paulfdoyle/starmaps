"""Plan, checkpoint and verify bounded Gaia DR4 source selections. No promotion."""

from dataclasses import asdict, dataclass
from contextlib import closing
import gzip
import hashlib
import json
import math
import os
import platform
from pathlib import Path
import shutil
import sqlite3
import tempfile
import time
from uuid import uuid4
import xml.etree.ElementTree as ET

from astropy.io.votable import parse as parse_votable
import astropy
from astropy.table import Table
import astropy.units as u
import numpy as np

from starmaps.catalog_download import DEFAULT_CURRENT_CATALOG, ROOT, assert_table_roundtrip, utc_now
from starmaps.hipparcos_download import file_sha256
from starmaps.tap_client import TapClient, local_name


TAP_URL = 'https://gea.esac.esa.int/tap-server/tap'
SOURCE_TABLE = 'gaiadr4.gaia_source'
DOCUMENTATION_URL = 'https://gaia.aip.de/metadata/gaiadr4/gaia_source/'
DEFAULT_OUTPUT_DIR = ROOT / 'data/raw/candidates/gaia-dr4'
DEFAULT_WORK_DIR = ROOT / 'data/raw/in-progress/gaia-dr4'
GIB = 1024 ** 3
MIB = 1024 ** 2
MAX_PART_BYTES = 512 * MIB
FIELDS = {
    'source_id': ('integer', None), 'solution_id': ('integer', None), 'ref_epoch': ('float', 'yr'),
    'ra': ('float', 'deg'), 'dec': ('float', 'deg'), 'parallax': ('float', 'mas'),
    'parallax_error': ('float', 'mas'), 'parallax_over_error': ('float', None),
    'pmra': ('float', 'mas/yr'), 'pmdec': ('float', 'mas/yr'), 'radial_velocity': ('float', 'km/s'),
    'phot_g_mean_mag': ('float', 'mag'), 'phot_bp_mean_mag': ('float', 'mag'),
    'phot_rp_mean_mag': ('float', 'mag'), 'bp_rp': ('float', 'mag'), 'ruwe': ('float', None),
    'astrometric_params': ('integer', None), 'unreliable_astrometry': ('boolean', None),
    'unreliable_g_photometry': ('boolean', None), 'astrometry_origin': ('string', None),
    'g_photometry_origin': ('string', None), 'winning_source_id_astro': ('integer', None),
    'winning_source_id_phot': ('integer', None),
}


@dataclass
class GaiaConfig:
    sample: str = 'both'
    partition_axis: str = 'ra'
    sky_limit_g: float = 12.0
    nearby_radius_pc: float = 100.0
    nearby_min_snr: float = 0.0
    max_total_rows: int = 5_000_000
    max_partition_rows: int = 200_000
    max_download_bytes: int = 8 * GIB
    reserve_bytes: int = GIB
    job_wait_seconds: float = 600.0

    def validate(self):
        if self.sample not in ('sky', 'nearby', 'both'):
            raise ValueError('Sample must be sky, nearby or both')
        if self.partition_axis not in ('ra', 'source_id'):
            raise ValueError('Partition axis must be ra or source_id')
        if not (math.isfinite(self.sky_limit_g) and -5 <= self.sky_limit_g <= 20):
            raise ValueError('G limit must be finite and between -5 and 20')
        if not (math.isfinite(self.nearby_radius_pc) and 0 < self.nearby_radius_pc <= 1000):
            raise ValueError('Nearby radius must be finite, positive and at most 1000 pc')
        if not math.isfinite(self.nearby_min_snr) or self.nearby_min_snr < 0:
            raise ValueError('Nearby minimum parallax SNR must be finite and nonnegative')
        for value in (self.max_total_rows, self.max_partition_rows, self.max_download_bytes):
            if not isinstance(value, int) or value <= 0:
                raise ValueError('Row and byte budgets must be positive integers')
        if self.reserve_bytes < 0 or not math.isfinite(self.job_wait_seconds) or self.job_wait_seconds <= 0:
            raise ValueError('Invalid disk reserve or job wait')
        return self

    def selections(self):
        predicates = {'sky': f'phot_g_mean_mag <= {self.sky_limit_g:.15g}',
                      'nearby': f'parallax >= {1000 / self.nearby_radius_pc:.15g}'}
        if self.nearby_min_snr:
            predicates['nearby'] += f' AND parallax_over_error >= {self.nearby_min_snr:.15g}'
        return {key: value for key, value in predicates.items() if self.sample in ('both', key)}


def save_json(path, value):
    path = Path(path)
    temporary = path.with_name(path.name + '.tmp')
    temporary.write_text(json.dumps(value, indent=2, allow_nan=False) + '\n')
    os.replace(temporary, path)


def read_result(path):
    try:
        return _read_result(path)
    except ET.ParseError as error:
        raise ValueError('Malformed or truncated TAP VOTable') from error


def _read_result(path):
    """Require TAP success including trailing status; reject external streams."""
    statuses, tables = [], 0
    for event, element in ET.iterparse(path, events=('start', 'end')):
        tag = local_name(element.tag)
        if event == 'start':
            if tag == 'INFO' and element.attrib.get('name', '').upper() == 'QUERY_STATUS':
                statuses.append(element.attrib.get('value', '').upper())
            if tag == 'TABLE':
                tables += 1
            if tag == 'STREAM' and any(local_name(key) == 'href' for key in element.attrib):
                raise ValueError('External VOTable streams are not accepted')
        elif tag in ('TR', 'STREAM'):
            element.clear()
    if not statuses or any(status != 'OK' for status in statuses):
        raise ValueError(f'TAP query status must be OK, not {statuses or "missing"}')
    if tables != 1:
        raise ValueError('Expected exactly one TAP result table')
    votable = parse_votable(path)
    native = votable.get_first_table()
    table = native.to_table(use_names_over_ids=True)
    field_metadata = []
    for field in native.fields:
        if field.datatype in ('char', 'unicodeChar') and table[field.name].dtype.kind == 'O':
            table.replace_column(field.name, table[field.name].astype(str))
        item = {'name': field.name, 'id': field.ID, 'datatype': field.datatype,
                'arraysize': field.arraysize, 'unit': str(field.unit) if field.unit else None,
                'ucd': field.ucd, 'utype': field.utype, 'description': field.description}
        field_metadata.append(item)
        if field.name in table.colnames:
            table[field.name].meta['votable_field'] = item
    return table, field_metadata


def validate_schema(table):
    if table.colnames != list(FIELDS):
        raise ValueError('Gaia DR4 selected columns/order differ from the required schema')
    for name, (kind, expected_unit) in FIELDS.items():
        column = table[name]
        allowed = {'integer': 'iu', 'float': 'f', 'boolean': 'b', 'string': 'US'}[kind]
        if column.dtype.kind not in allowed:
            raise ValueError(f'Wrong Gaia datatype for {name}: {column.dtype}')
        actual = column.unit
        if expected_unit is None:
            if actual is not None and actual != u.dimensionless_unscaled:
                raise ValueError(f'Unexpected units for {name}: {actual}')
        elif actual is None or not u.isclose(1 * actual, 1 * u.Unit(expected_unit)):
            raise ValueError(f'Wrong Gaia units for {name}: {actual}; expected {expected_unit}')


def validate_partition(table, partition, config):
    validate_schema(table)
    if len(table) != partition['expected_rows']:
        raise ValueError(f'Incomplete partition: expected {partition["expected_rows"]} rows, received {len(table)}')
    ids = np.asarray(table['source_id'])
    outside_signed = ids.dtype.kind == 'u' and np.any(ids > np.iinfo(np.int64).max)
    if np.ma.getmaskarray(table['source_id']).any() or np.any(ids <= 0) or outside_signed or len(np.unique(ids)) != len(ids):
        raise ValueError('Missing, duplicate or invalid source_id')
    for name, (kind, _) in FIELDS.items():
        if kind in ('integer', 'float'):
            values = np.asarray(table[name])
            present = ~np.ma.getmaskarray(table[name])
            if not np.isfinite(values[present]).all():
                raise ValueError(f'Nonfinite Gaia value in {name}')
    column, limit = ('phot_g_mean_mag', config.sky_limit_g) if partition['sample'] == 'sky' else ('parallax', 1000 / config.nearby_radius_pc)
    values = np.asarray(table[column])
    if np.ma.getmaskarray(table[column]).any() or np.any(values > limit if partition['sample'] == 'sky' else values < limit):
        raise ValueError('Returned records violate sample selection')
    if partition['sample'] == 'nearby' and config.nearby_min_snr:
        snr = table['parallax_over_error']
        if np.ma.getmaskarray(snr).any() or np.any(np.asarray(snr) < config.nearby_min_snr):
            raise ValueError('Returned records violate explicitly selected nearby SNR threshold')
    bounds = partition['bounds']
    axis = partition.get('axis', 'ra')
    if axis == 'source_id':
        if bounds is None or any(type(value) is not int for value in bounds):
            raise ValueError('Source ID partition boundaries must be exact integers')
        # Avoid numpy promoting int64 to float64 for an upper bound of 2**63.
        upper = np.ones(len(ids), dtype=bool) if bounds[1] == 2**63 else ids < bounds[1]
        correct = (ids >= bounds[0]) & upper
    elif axis == 'ra':
        ra, mask = np.asarray(table['ra']), np.ma.getmaskarray(table['ra'])
        correct = (mask | (ra < 0) | (ra >= 360)) if bounds is None else (~mask & (ra >= bounds[0]) & (ra < bounds[1]))
    else:
        raise ValueError('Unknown partition axis')
    if not np.all(correct):
        raise ValueError('Returned record violates disjoint ' + axis + ' partition')
    return [str(int(value)) for value in ids]


def estimate(config, counts=None, *, free_bytes=None):
    config.validate()
    rows = sum(counts.values()) if counts is not None else config.max_total_rows
    low, high = rows * 256, rows * 1024
    return {'basis': 'measured selection counts' if counts is not None else 'configured row-cap budget; not a measured source count',
            'selected_rows_with_sample_overlap': rows, 'counts': counts,
            'raw_download_estimate_bytes': {'low': low, 'high': high},
            'workspace_estimate_bytes': high * 4 + 512 * MIB,
            'free_bytes': free_bytes, 'reserve_bytes': config.reserve_bytes,
            'max_retained_raw_result_bytes': config.max_download_bytes,
            'assumptions': '256–1024 bytes/row for 23-column VOTables; workspace includes raw, typed conversion, ID index and temporary copies. Retries can increase wire traffic.'}


def check_space(plan, config, path):
    free = shutil.disk_usage(path).free
    if plan['selected_rows_with_sample_overlap'] > config.max_total_rows:
        raise ValueError('Selection exceeds --max-total-rows; narrow the sample or deliberately raise the budget')
    if plan['raw_download_estimate_bytes']['high'] > config.max_download_bytes:
        raise ValueError('Estimated results exceed the raw download byte budget')
    if free < plan['workspace_estimate_bytes'] + config.reserve_bytes:
        raise OSError('Insufficient disk space for estimated workspace plus reserve')


def create_work(config, *, tap_url=TAP_URL, work_parent=DEFAULT_WORK_DIR):
    config.validate()
    parent = Path(work_parent)
    parent.mkdir(parents=True, exist_ok=True)
    work = parent / ('gaia-dr4-' + uuid4().hex[:12])
    work.mkdir()
    state = {'format': 'starmaps.gaia-work', 'version': 1, 'tap_url': tap_url,
             'source_table': SOURCE_TABLE, 'fields': list(FIELDS), 'config': asdict(config),
             'created_utc': utc_now(), 'phase': 'preflight', 'partitions': [], 'queries': [],
             'current_catalogue_sha256': file_sha256(DEFAULT_CURRENT_CATALOG)}
    save_json(work / 'state.json', state)
    return work


def load_state(work):
    state = json.loads((Path(work) / 'state.json').read_text())
    if (state.get('format'), state.get('version'), state.get('source_table'), state.get('fields')) != (
            'starmaps.gaia-work', 1, SOURCE_TABLE, list(FIELDS)):
        raise ValueError('Unsupported Gaia checkpoint/schema contract')
    GaiaConfig(**state['config']).validate()
    return state


def query_to_file(work, state, client, query, label, *, maxrec=1000):
    path = Path(work) / f'{label}.vot'
    if path.exists():
        path = Path(work) / f'{label}-{len(state["queries"])}.vot'
    http = client.sync(query, path, maxrec=maxrec)
    state['queries'].append({'file': path.name, 'query': query, 'http': http})
    save_json(Path(work) / 'state.json', state)
    return read_result(path)[0]


def count(work, state, client, predicate):
    label = 'count-' + str(len(state['queries']))
    table = query_to_file(work, state, client, f'SELECT COUNT(*) AS n FROM {SOURCE_TABLE} WHERE {predicate}', label, maxrec=2)
    if len(table) != 1 or table.colnames != ['n'] or table['n'].dtype.kind not in 'iu' or np.ma.getmaskarray(table['n']).any():
        raise ValueError('Invalid or truncated count result')
    result = int(table['n'][0])
    if result < 0:
        raise ValueError('Negative source count')
    return result


def plan_download(work, client):
    work = Path(work)
    state = load_state(work)
    if client.base_url != state['tap_url']:
        raise ValueError('TAP client service differs from the saved checkpoint')
    config = GaiaConfig(**state['config'])
    capability = work / 'capabilities.xml'
    if not capability.exists():
        state['capabilities_http'] = client.download(client.base_url + '/capabilities', capability, max_bytes=MIB)
        save_json(work / 'state.json', state)
    schema = query_to_file(work, state, client, f'SELECT TOP 0 {", ".join(FIELDS)} FROM {SOURCE_TABLE}', 'schema', maxrec=1)
    if len(schema):
        raise ValueError('Schema-only query returned data unexpectedly')
    validate_schema(schema)
    hard_limits = [int(element.text) for element in ET.parse(capability).getroot().iter()
                   if local_name(element.tag) == 'hard' and element.attrib.get('unit') == 'row'
                   and element.text and element.text.strip().isdigit()]
    max_partition_rows = min(config.max_partition_rows, min(hard_limits) - 1) if hard_limits else config.max_partition_rows
    if max_partition_rows <= 0:
        raise ValueError('Service row limit is too small for verified bounded queries')
    counts = {sample: count(work, state, client, predicate) for sample, predicate in config.selections().items()}
    plan = estimate(config, counts, free_bytes=shutil.disk_usage(work).free)
    state['estimate'] = plan
    save_json(work / 'state.json', state)
    check_space(plan, config, work)
    partitions = []
    axis = config.partition_axis
    source_ids = axis == 'source_id'
    width, number_bins = (2**50, 8192) if source_ids else (1, 360)
    domain_end = width * number_bins
    literal = str if source_ids else lambda value: f'{value:.15g}'
    def split(sample, predicate, lo, hi, n, depth=0):
        if n <= max_partition_rows:
            partitions.append({'sample': sample, 'axis': axis, 'bounds': [lo, hi], 'predicate': f'({predicate}) AND {axis} >= {literal(lo)} AND {axis} < {literal(hi)}', 'expected_rows': n})
        else:
            if depth >= 24:
                raise ValueError('Cannot bound dense partition after 24 splits')
            mid = (lo + hi) // 2 if source_ids else (lo + hi) / 2
            left = count(work, state, client, f'({predicate}) AND {axis} >= {literal(lo)} AND {axis} < {literal(mid)}')
            if left > n:
                raise ValueError('Inconsistent partition counts; source selection changed')
            split(sample, predicate, lo, mid, left, depth + 1)
            split(sample, predicate, mid, hi, n - left, depth + 1)
    for sample, predicate in config.selections().items():
        # A small aggregate supplies exact counts for adjacent integer bins.
        # ID ranges use the source's integer index, without converting IDs to
        # floating point or changing the scientific selection.
        expression = f'source_id / {width}' if source_ids else 'ra'
        grouped = query_to_file(work, state, client,
            f'SELECT FLOOR({expression}) AS bin_id, COUNT(*) AS n FROM {SOURCE_TABLE} '
            f'WHERE ({predicate}) AND {axis} >= 0 AND {axis} < {domain_end} GROUP BY bin_id',
            axis + '-bins-' + str(len(state['queries'])), maxrec=number_bins + 1)
        if grouped.colnames != ['bin_id', 'n'] or grouped['n'].dtype.kind not in 'iu':
            raise ValueError('Invalid grouped partition count schema')
        bins = [0] * number_bins
        seen = set()
        for row in grouped:
            if np.ma.is_masked(row['bin_id']) or np.ma.is_masked(row['n']):
                raise ValueError('Missing grouped partition count')
            degree, n = float(row['bin_id']), int(row['n'])
            if not math.isfinite(degree) or not degree.is_integer() or not 0 <= degree < number_bins or n < 0 or int(degree) in seen:
                raise ValueError('Invalid or duplicate grouped partition bin')
            seen.add(int(degree))
            bins[int(degree)] = n
        valid = sum(bins)
        if valid > counts[sample]:
            raise ValueError('Inconsistent source counts')
        lo, accumulated = 0, 0
        cast = int if source_ids else float
        for bin_id, n in enumerate(bins):
            degree = bin_id * width
            if n > max_partition_rows:
                if degree > lo:
                    split(sample, predicate, cast(lo), cast(degree), accumulated)
                split(sample, predicate, cast(degree), cast(degree + width), n)
                lo, accumulated = degree + width, 0
            elif accumulated + n > max_partition_rows:
                split(sample, predicate, cast(lo), cast(degree), accumulated)
                lo, accumulated = degree, n
            else:
                accumulated += n
        if lo < domain_end:
            split(sample, predicate, cast(lo), cast(domain_end), accumulated)
        other = counts[sample] - valid
        if other and source_ids:
            raise ValueError('Selection contains missing or out-of-range source IDs')
        if other:
            if other > max_partition_rows:
                raise ValueError('Too many null/out-of-range RA records for a bounded partition')
            partitions.append({'sample': sample, 'bounds': None, 'predicate': f'({predicate}) AND (ra IS NULL OR ra < 0 OR ra >= 360)', 'expected_rows': other})
    for i, part in enumerate(partitions):
        part.update(id=f'part-{i:04d}', phase='planned', run_id='starmaps-' + uuid4().hex,
                    query=f'SELECT {", ".join(FIELDS)} FROM {SOURCE_TABLE} WHERE {part["predicate"]}')
    state.update(phase='planned', counts=counts, partitions=partitions)
    save_json(work / 'state.json', state)
    return state


def prepare_partition_job(work, state, client, part):
    """Keep at most a two-part window running; persist URLs before starting."""
    if part['phase'] == 'verified':
        return
    if part['phase'] in ('submitting', 'submission_unknown') and not part.get('job_url'):
        raise ValueError(f'Indeterminate job submission {part["run_id"]}; locate that job before resubmitting')
    if not part.get('job_url'):
        part['phase'] = 'submitting'
        save_json(work / 'state.json', state)
        try:
            url, http = client.submit(part['query'], work / (part['id'] + '-created.xml'),
                                     maxrec=part['expected_rows'] + 1, run_id=part['run_id'])
        except Exception:
            part['phase'] = 'submission_unknown'
            save_json(work / 'state.json', state)
            raise
        part.update(job_url=url, submission_http=http, phase='submitted')
        save_json(work / 'state.json', state)
    if part['phase'] in ('submitted', 'PENDING'):
        path = work / (part['id'] + '-prefetch.xml')
        path.unlink(missing_ok=True)
        job = client.describe(part['job_url'], path)
        if job['query'] is None or ' '.join(job['query'].lower().split()) != ' '.join(part['query'].lower().split()):
            raise ValueError('Prefetched UWS job query differs from planned selection')
        part.update(phase=job['phase'], last_job_http=job['http'])
        save_json(work / 'state.json', state)
        if job['phase'] == 'PENDING':
            start = work / (part['id'] + '-start.xml')
            start.unlink(missing_ok=True)
            client.start(part['job_url'], start)
            part['phase'] = 'RUN_REQUESTED'
            save_json(work / 'state.json', state)


def fetch_download(work, client, *, output_dir=DEFAULT_OUTPUT_DIR, sleep=time.sleep, progress=None):
    work = Path(work)
    state = load_state(work)
    config = GaiaConfig(**state['config'])
    if client.base_url != state['tap_url']:
        raise ValueError('TAP client service differs from the saved checkpoint')
    if state['phase'] == 'published':
        published = Path(state['published_directory'])
        manifest = json.loads((published / 'manifest.json').read_text())
        for name, info in manifest['files'].items():
            if Path(name).name != name or file_sha256(published / name) != info['sha256']:
                raise ValueError('Published candidate checksum/path mismatch')
        return published, json.loads((published / 'verification.json').read_text())
    if 'counts' not in state:
        state = plan_download(work, client)
    check_space(state['estimate'], config, work)
    state['phase'] = 'fetching'
    save_json(work / 'state.json', state)
    raw_bytes = 0
    db_path = work / 'source-ids.sqlite'
    with closing(sqlite3.connect(db_path)) as db:
        db.execute('DROP TABLE IF EXISTS ids')
        db.execute('CREATE TABLE ids (sample TEXT NOT NULL, source_id TEXT NOT NULL, PRIMARY KEY(sample,source_id)) WITHOUT ROWID')
        for index, part in enumerate(state['partitions']):
            for queued in state['partitions'][index:index + 2]:
                prepare_partition_job(work, state, client, queued)
            raw = work / (part['id'] + '.vot')
            typed = work / (part['id'] + '.ecsv.gz')
            verified = (part['phase'] == 'verified' and raw.exists() and typed.exists()
                        and file_sha256(raw) == part.get('raw_sha256') and file_sha256(typed) == part.get('typed_sha256'))
            if not verified:
                deadline = time.monotonic() + config.job_wait_seconds
                while True:
                    description_path = work / (part['id'] + '-job.xml')
                    description_path.unlink(missing_ok=True)
                    job = client.describe(part['job_url'], description_path)
                    if job['query'] is None or ' '.join(job['query'].lower().split()) != ' '.join(part['query'].lower().split()):
                        raise ValueError('Saved UWS job query does not match planned selection')
                    part.update(phase=job['phase'], last_job_http=job['http'])
                    save_json(work / 'state.json', state)
                    if job['phase'] == 'COMPLETED':
                        if not job['result_url']:
                            raise ValueError('Completed job has no result URL')
                        break
                    if job['phase'] in ('ERROR', 'ABORTED', 'ARCHIVED', 'UNKNOWN'):
                        raise ValueError(f'UWS job cannot be downloaded in phase {job["phase"]}')
                    if job['phase'] == 'PENDING':
                        start_path = work / (part['id'] + '-start.xml')
                        start_path.unlink(missing_ok=True)
                        client.start(part['job_url'], start_path)
                    elif job['phase'] not in ('QUEUED', 'EXECUTING', 'HELD', 'SUSPENDED'):
                        raise ValueError(f'Unrecognized UWS phase {job["phase"]}')
                    if time.monotonic() >= deadline:
                        raise TimeoutError('UWS wait limit reached; resume the saved workspace later')
                    sleep(2)
                raw.unlink(missing_ok=True)
                remaining = config.max_download_bytes - raw_bytes
                if remaining <= 0:
                    raise ValueError('Raw result byte budget exhausted')
                part['result_http'] = client.download(job['result_url'], raw, max_bytes=min(MAX_PART_BYTES, remaining))
                table, field_metadata = read_result(raw)
                validate_partition(table, part, config)
                table.meta.update(catalogue='Gaia DR4', table=SOURCE_TABLE, tap_url=state['tap_url'],
                    query=part['query'], sample=part['sample'], frame='ICRS',
                    epoch='Native per-row ref_epoch retained; no propagation',
                    photometry='Native G, BP, RP; no Johnson V conversion',
                    fields=field_metadata, result_http=part['result_http'])
                typed.unlink(missing_ok=True)
                with gzip.open(typed, 'wt', encoding='utf-8', newline='') as stream:
                    table.write(stream, format='ascii.ecsv')
                assert_table_roundtrip(table, Table.read(typed, format='ascii.ecsv'))
                part.update(phase='verified', rows=len(table), raw_sha256=file_sha256(raw), typed_sha256=file_sha256(typed),
                            producer_sha256=file_sha256(__file__))
                save_json(work / 'state.json', state)
            else:
                table = Table.read(typed, format='ascii.ecsv')
            ids = validate_partition(table, part, config)
            raw_bytes += raw.stat().st_size
            if raw_bytes > config.max_download_bytes:
                raise ValueError('Retained raw results exceed byte budget')
            try:
                db.executemany('INSERT INTO ids VALUES (?,?)', ((part['sample'], value) for value in ids))
            except sqlite3.IntegrityError as error:
                raise ValueError('Duplicate source_id across partitions of one sample') from error
            db.commit()
            if progress is not None:
                progress(f'Verified {part["id"]} ({part["sample"]}): {len(table)} rows')
            if shutil.disk_usage(work).free < config.reserve_bytes + 2 * MAX_PART_BYTES:
                raise OSError('Disk reserve reached; resume later after freeing space')
        totals = dict(db.execute('SELECT sample, COUNT(*) FROM ids GROUP BY sample'))
        totals = {sample: totals.get(sample, 0) for sample in state['counts']}
        if totals != state['counts']:
            raise ValueError('Partition union is incomplete for the declared selections')
        post_counts = {sample: count(work, state, client, predicate) for sample, predicate in config.selections().items()}
        if post_counts != state['counts']:
            raise ValueError('Source selection counts changed during acquisition')
        overlap = db.execute("SELECT COUNT(*) FROM ids a JOIN ids b ON a.source_id=b.source_id WHERE a.sample='sky' AND b.sample='nearby'").fetchone()[0]
    if file_sha256(DEFAULT_CURRENT_CATALOG) != state['current_catalogue_sha256']:
        raise ValueError('Active catalogue changed during acquisition; not publishing verification')
    output_dir = Path(output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    copy_bytes = sum(path.stat().st_size for path in work.iterdir()
                     if path.is_file() and path.name != 'state.json' and not path.name.endswith(('.part', '.tmp')))
    if shutil.disk_usage(output_dir).free < copy_bytes + config.reserve_bytes + 16 * MIB:
        raise OSError('Insufficient space on candidate output volume; verified checkpoint retained')
    destination = output_dir / ('gaia-dr4-' + uuid4().hex[:12])
    with tempfile.TemporaryDirectory(prefix='.staging-', dir=output_dir) as temporary:
        stage = Path(temporary)
        for path in work.iterdir():
            if path.is_file() and path.name != 'state.json' and not path.name.endswith(('.part', '.tmp')):
                shutil.copyfile(path, stage / path.name)
        save_json(stage / 'queries-and-jobs.json', state)
        report = {'status': 'verified_bounded_selections_candidate_only', 'runtime_catalog_changed': False,
                  'sample_rows': totals, 'overlap_source_ids': overlap,
                  'distinct_source_ids': sum(totals.values()) - overlap,
                  'partitions': len(state['partitions']), 'retained_raw_result_bytes': raw_bytes,
                  'completeness': 'Counts before/after, disjoint partition coverage, exact per-partition lengths, unique IDs per sample and TAP OK statuses passed',
                  'partition_axis': config.partition_axis,
                  'ecsv_roundtrip': 'all values, masks, types, units, descriptions and metadata',
                  'current_catalogue_sha256': state['current_catalogue_sha256'],
                  'limitations': ['Complete declared selections, not a complete physical or stellar census.',
                      'Nearby selection uses measured parallax, not inferred true distance.',
                      'Samples may overlap; native bands, unknown distances and quality flags retained.',
                      'No independent full-release membership index, normalization, crossmatch or app activation.']}
        save_json(stage / 'verification.json', report)
        manifest = {'schema_version': 1, 'catalogue': 'Gaia DR4', 'table': SOURCE_TABLE,
            'status': report['status'], 'tap_url': state['tap_url'], 'config': asdict(config),
            'sample_rows': totals, 'estimate': state['estimate'], 'created_utc': utc_now(),
            'documentation_url': DOCUMENTATION_URL, 'source_fields': list(FIELDS),
            'pipeline_sha256': file_sha256(__file__),
            'software': {'python': platform.python_version(), 'astropy': astropy.__version__,
                         'numpy': np.__version__,
                         'transport_sha256': file_sha256(ROOT / 'src/starmaps/tap_client.py'),
                         'roundtrip_module_sha256': file_sha256(ROOT / 'src/starmaps/catalog_download.py')},
            'files': {path.name: {'sha256': file_sha256(path), 'bytes': path.stat().st_size} for path in sorted(stage.iterdir())},
            'promotion': 'candidate only; current app and catalogue remain active'}
        save_json(stage / 'manifest.json', manifest)
        os.rename(stage, destination)
    state.update(phase='published', published_directory=str(destination.resolve()))
    save_json(work / 'state.json', state)
    return destination, report
