"""Stream and verify the complete native Hipparcos main catalogue; never promote it."""

from datetime import datetime, timezone
import gzip
import hashlib
from http.client import IncompleteRead
import json
import os
from pathlib import Path
import platform
import re
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import uuid4

import astropy
from astropy.table import MaskedColumn, Table
import astropy.units as u
import numpy as np

from starmaps.catalog_download import (
    DEFAULT_CURRENT_CATALOG, RETRYABLE_HTTP_CODES, ROOT, assert_table_roundtrip, utc_now,
)


CATALOG_ID = 'I/239'
SOURCE_TABLE = 'hip_main.dat'
SOURCE_BASE_URL = 'https://vizier.cfa.harvard.edu/ftp/cats/I/239/'
DOCUMENTATION_URL = 'https://cdsarc.cds.unistra.fr/viz-bin/cat/I/239'
DEFAULT_OUTPUT_DIR = ROOT / 'data/raw/candidates/hipparcos'
EXPECTED_ROWS = 118218
RECORD_WIDTH = 450
EXPECTED_FIELDS = 78  # H0 through H77, including the repeated HIP identifier H31.
MAX_SOURCE_BYTES = 64 * 1024 * 1024
MAX_README_BYTES = 256 * 1024
CHUNK_BYTES = 1024 * 1024
MEMBERSHIP_REFERENCE_DIR = ROOT / 'data/raw/fixtures/hipparcos'
# Sorted HIP IDs obtained independently via the complete I/239/hip_main
# identifier-only VizieR selection. The original response and query are pinned.
EXPECTED_HIP_IDS_SHA256 = '28fe5260c7ccdfba96d1167aca50be76e617dfc8d6d6ba4f198a70c6c6cf2793'


def file_sha256(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(CHUNK_BYTES), b''):
            digest.update(chunk)
    return digest.hexdigest()


def reference_hip_ids():
    with gzip.open(MEMBERSHIP_REFERENCE_DIR / 'hip_ids.txt.gz', 'rb') as stream:
        canonical = stream.read(2 * 1024 * 1024 + 1)
    if hashlib.sha256(canonical).hexdigest() != EXPECTED_HIP_IDS_SHA256:
        raise ValueError('Pinned Hipparcos membership reference checksum mismatch')
    ids = list(map(int, canonical.splitlines()))
    if len(ids) != EXPECTED_ROWS or ids != sorted(set(ids)):
        raise ValueError('Invalid pinned Hipparcos membership reference')
    return frozenset(ids)


def fetch_file(url, destination, *, max_bytes, timeout=30, retries=2,
               opener=urlopen, sleep=time.sleep):
    """Stream a complete HTTP entity; retry a failed file from byte zero."""
    if not (np.isfinite(timeout) and 0 < timeout <= 120):
        raise ValueError('Timeout must be finite and between 0 and 120 seconds')
    if not isinstance(retries, int) or not 0 <= retries <= 5:
        raise ValueError('Retries must be an integer between 0 and 5')
    destination = Path(destination)
    if destination.exists():
        raise FileExistsError(destination)
    partial = destination.with_name(destination.name + '.part')
    if partial.exists():
        raise FileExistsError(partial)
    request = Request(url, headers={'User-Agent': 'starmaps-catalog-downloader/1.0',
                                    'Accept-Encoding': 'identity'})
    try:
        for attempt in range(retries + 1):
            try:
                with opener(request, timeout=timeout) as response:
                    if response.status != 200 or not response.geturl().startswith('https://'):
                        raise ValueError('Expected a complete HTTP 200 response over HTTPS')
                    if response.headers.get('Content-Encoding', 'identity').lower() != 'identity':
                        raise ValueError('Unexpected HTTP content encoding')
                    length = response.headers.get('Content-Length')
                    length = int(length) if length is not None else None
                    if length is not None and not 0 <= length <= max_bytes:
                        raise ValueError('Source exceeds the download size limit')
                    total = 0
                    with partial.open('wb') as stream:
                        while True:
                            chunk = response.read(min(CHUNK_BYTES, max_bytes - total + 1))
                            if not chunk:
                                break
                            total += len(chunk)
                            if total > max_bytes:
                                raise ValueError('Source exceeds the download size limit')
                            stream.write(chunk)
                    if length is not None and total != length:
                        raise IncompleteRead(b'', max(0, length - total))
                    if total == 0:
                        raise ValueError('Empty source response')
                    info = {
                        'mode': 'http_download', 'requested_url': url, 'final_url': response.geturl(),
                        'retrieved_utc': utc_now(), 'http_status': response.status,
                        'attempts': attempt + 1, 'timeout_seconds': timeout, 'bytes': total,
                        'sha256': file_sha256(partial),
                        'response_headers': {key: response.headers[key] for key in
                                             ['Content-Type', 'Content-Length', 'Last-Modified', 'ETag']
                                             if key in response.headers},
                    }
                os.rename(partial, destination)
                return info
            except HTTPError as error:
                code = error.code
                error.close()
                if code not in RETRYABLE_HTTP_CODES or attempt == retries:
                    raise OSError(f'Hipparcos download failed with HTTP {code}') from error
            except (URLError, TimeoutError, IncompleteRead, ConnectionError) as error:
                if attempt == retries:
                    raise OSError(f'Hipparcos download failed after {attempt + 1} attempt(s): {error}') from error
            partial.unlink(missing_ok=True)
            sleep(min(2 ** attempt, 8))
    finally:
        partial.unlink(missing_ok=True)


def copy_source(source, destination, max_bytes):
    """Bound local imports as well as network responses, without changing inputs."""
    total = 0
    with Path(source).open('rb') as src, Path(destination).open('xb') as dest:
        for chunk in iter(lambda: src.read(CHUNK_BYTES), b''):
            total += len(chunk)
            if total > max_bytes:
                raise ValueError('Source exceeds the import size limit')
            dest.write(chunk)
    return {'mode': 'local_import', 'input_file': Path(source).name,
            'imported_utc': utc_now(), 'bytes': total, 'sha256': file_sha256(destination)}


def read_source_schema(readme_path):
    """Read the source's native byte layout and retain each original declaration."""
    if Path(readme_path).stat().st_size > MAX_README_BYTES:
        raise ValueError('ReadMe exceeds the size limit')
    try:
        text = Path(readme_path).read_text(encoding='ascii')
    except UnicodeError as error:
        raise ValueError('Hipparcos ReadMe is not ASCII') from error
    if not re.match(r'^I/239\s', text):
        raise ValueError('ReadMe is not CDS catalogue I/239')
    summary = re.search(r'^hip_main\.dat\s+(\d+)\s+(\d+)\s', text, re.MULTILINE)
    if summary is None or tuple(map(int, summary.groups())) != (RECORD_WIDTH, EXPECTED_ROWS):
        raise ValueError('Unexpected main-catalogue record width or declared completeness')
    marker = 'Byte-by-byte Description of file: hip_main.dat'
    if text.count(marker) != 1:
        raise ValueError('Missing or ambiguous hip_main.dat byte description')
    section = text.split(marker)[1].split('Note on ', 1)[0]
    pattern = (r'^\s*(\d+)(?:-\s*(\d+))?\s+([AIF]\d+(?:\.\d+)?)\s+'
               r'(\S+)\s+(\S+)\s+(.*?)\s*\(H(\d+)\)\s*$')
    fields = []
    for line in section.splitlines():
        match = re.match(pattern, line)
        if match is None:
            if re.match(r'^\s*\d', line):
                raise ValueError(f'Unsupported field declaration: {line}')
            continue
        start, end, fmt, unit, label, description, field_id = match.groups()
        start, end, field_id = int(start), int(end or start), int(field_id)
        name = 'HIP_repeat' if label == '---' and field_id == 31 else label
        if end - start + 1 != int(re.match(r'[AIF](\d+)', fmt)[1]) or not 1 <= start <= end <= RECORD_WIDTH:
            raise ValueError(f'Invalid source field width: {line}')
        fields.append({'name': name, 'start_byte': start, 'end_byte': end,
                       'source_format': fmt, 'source_unit': unit, 'source_label': label,
                       'unit': None if unit == '---' else str(u.Unit(unit)),
                       'description': description, 'source_field': f'H{field_id}',
                       'source_declaration': line})
    if ([field['source_field'] for field in fields] != [f'H{i}' for i in range(EXPECTED_FIELDS)]
            or len({field['name'] for field in fields}) != EXPECTED_FIELDS):
        raise ValueError('Expected all 78 unique main-catalogue fields H0–H77')
    occupied = [i for field in fields for i in range(field['start_byte'], field['end_byte'] + 1)]
    if len(occupied) != len(set(occupied)):
        raise ValueError('Overlapping source fields')
    return fields


def parse_hipparcos_file(source_path, readme_path):
    """Parse native fixed-width rows into masked, typed, unit-bearing columns.

    This parser permits small fixtures; full selection completeness is enforced
    separately by validate_hipparcos_table before any snapshot is published.
    """
    fields = read_source_schema(readme_path)
    size = Path(source_path).stat().st_size
    if size > MAX_SOURCE_BYTES or size == 0 or size % (RECORD_WIDTH + 1):
        raise ValueError('Truncated or oversized hip_main.dat; expected 450-byte records with LF terminators')
    count = size // (RECORD_WIDTH + 1)
    arrays, masks = {}, {}
    for field in fields:
        fmt = field['source_format']
        dtype = f"U{field['end_byte'] - field['start_byte'] + 1}" if fmt[0] == 'A' else np.int64 if fmt[0] == 'I' else np.float64
        arrays[field['name']] = np.zeros(count, dtype=dtype)
        masks[field['name']] = np.ones(count, dtype=bool)
    with Path(source_path).open('rb') as stream:
        for number in range(count):
            raw = stream.read(RECORD_WIDTH + 1)
            if len(raw) != RECORD_WIDTH + 1 or raw[-1:] != b'\n' or b'\n' in raw[:-1]:
                raise ValueError(f'Truncated or malformed record {number + 1}')
            try:
                line = raw[:-1].decode('ascii')
            except UnicodeError as error:
                raise ValueError(f'Non-ASCII record {number + 1}') from error
            if len(line.split('|')) != EXPECTED_FIELDS:
                raise ValueError(f'Wrong field separators in record {number + 1}')
            for field in fields:
                name = field['name']
                value = line[field['start_byte'] - 1:field['end_byte']].strip()
                if not value:
                    continue
                try:
                    kind = field['source_format'][0]
                    converted = value if kind == 'A' else int(value) if kind == 'I' else float(value)
                    if kind == 'F' and not np.isfinite(converted):
                        raise ValueError('Nonfinite value')
                    arrays[name][number] = converted
                except (ValueError, OverflowError) as error:
                    raise ValueError(f'Invalid {name} in record {number + 1}: {value!r}') from error
                masks[name][number] = False
        if stream.read(1):
            raise ValueError('Unexpected trailing data')
    table = Table(masked=True)
    for field in fields:
        name = field['name']
        column = MaskedColumn(arrays[name], name=name, mask=masks[name],
                              unit=field['unit'], description=field['description'])
        column.meta = {key: value for key, value in field.items() if key not in ('description', 'name', 'unit')}
        table.add_column(column, copy=False)
    table.meta = {
        'catalog_id': CATALOG_ID, 'source_table': SOURCE_TABLE, 'source_release': 'ESA 1997',
        'source_url': SOURCE_BASE_URL + SOURCE_TABLE, 'documentation_url': DOCUMENTATION_URL,
        'source_sha256': file_sha256(source_path), 'readme_sha256': file_sha256(readme_path),
        'declared_rows': EXPECTED_ROWS, 'record_width_bytes': RECORD_WIDTH,
        'coordinates': {'frame': 'ICRS', 'reference_epoch_jyear': 1991.25,
                        'reference_epoch_scale': 'TT',
                        'proper_motion': 'pmRA is mu_alpha*cos(delta); pmDE is mu_delta; native mas/yr',
                        'processing': 'Native coordinates retained; no epoch propagation or precession'},
        'photometry': {'Vmag': 'Johnson V', 'Hpmag': 'Hipparcos Hp median',
                       'BTmag': 'Tycho BT', 'VTmag': 'Tycho VT',
                       'policy': 'Separate source bands, flags and component scopes retained; no display choice'},
        'processing': 'Full main table, no row filters, distance inference, crossmatch or runtime promotion',
        'null_policy': 'Blank native fields masked; zero and negative measurements retained',
        'scope': 'hip_main.dat H0–H77 only; annex tables and epoch photometry are separate products',
    }
    return table


def validate_hipparcos_table(table, *, expected_rows=EXPECTED_ROWS, expected_hip_ids=None):
    """Check selection completeness without discarding missing measurements."""
    if len(table) != expected_rows:
        raise ValueError(f'Incomplete Hipparcos main catalogue: expected {expected_rows} rows, received {len(table)}')
    if (len(table.colnames) != EXPECTED_FIELDS
            or [table[name].meta.get('source_field') for name in table.colnames] != [f'H{i}' for i in range(EXPECTED_FIELDS)]):
        raise ValueError('Missing or reordered Hipparcos source fields')
    units = {'HIP': None, 'HIP_repeat': None, 'RAdeg': u.deg, 'DEdeg': u.deg,
             'Plx': u.mas, 'pmRA': u.mas / u.yr, 'pmDE': u.mas / u.yr,
             'Vmag': u.mag, 'Hpmag': u.mag, 'BTmag': u.mag, 'VTmag': u.mag,
             'rho': u.arcsec, 'Period': u.d, 'F1': u.percent}
    for name, unit in units.items():
        if name not in table.colnames or table[name].unit != unit:
            raise ValueError(f'Missing column or unexpected units for {name}')
    for name in ('HIP', 'HIP_repeat'):
        if table[name].dtype.kind not in 'iu' or np.any(np.ma.getmaskarray(table[name])):
            raise ValueError(f'{name} must contain unmasked integer identifiers')
    ids = np.asarray(table['HIP'])
    if np.any(ids <= 0) or len(np.unique(ids)) != len(ids):
        raise ValueError('Duplicate or invalid HIP identifiers')
    if not np.array_equal(ids, np.asarray(table['HIP_repeat'])):
        raise ValueError('Repeated HIP identifier H31 disagrees with H1')
    expected = reference_hip_ids() if expected_hip_ids is None else frozenset(expected_hip_ids)
    missing, extra = expected - set(map(int, ids)), set(map(int, ids)) - expected
    if len(expected) != expected_rows or missing or extra:
        raise ValueError(f'Hipparcos membership mismatch: missing {sorted(missing)[:20]}, '
                         f'unexpected {sorted(extra)[:20]} (first 20 shown)')
    if ('Catalog' not in table.colnames or np.any(np.ma.getmaskarray(table['Catalog']))
            or not np.all(np.asarray(table['Catalog']) == 'H')):
        raise ValueError('Rows are not all Hipparcos (H) catalogue records')
    for name in table.colnames:
        values = np.asarray(table[name])
        present = ~np.ma.getmaskarray(table[name])
        if values.dtype.kind in 'if' and not np.isfinite(values[present]).all():
            raise ValueError(f'Nonfinite values in {name}')
    for name, lo, hi in [('RAdeg', 0, 360), ('DEdeg', -90, 90)]:
        values = np.asarray(table[name])
        present = ~np.ma.getmaskarray(table[name])
        invalid = (values < lo) | (values > hi) | ((values == 360) if name == 'RAdeg' else False)
        if np.any(invalid & present):
            raise ValueError(f'Invalid coordinates in {name}')
    ra_missing, dec_missing = (np.ma.getmaskarray(table[name]) for name in ('RAdeg', 'DEdeg'))
    if not np.array_equal(ra_missing, dec_missing):
        raise ValueError('Inconsistent missing RA/Dec pair')
    v_missing = np.ma.getmaskarray(table['Vmag'])
    plx_missing = np.ma.getmaskarray(table['Plx'])
    direction = ~ra_missing & ~dec_missing
    positive = ~plx_missing & (np.asarray(table['Plx']) > 0)
    membership = ''.join(f'{int(hip)}\n' for hip in sorted(ids)).encode('ascii')
    return {
        'status': 'passed', 'expected_rows': expected_rows, 'rows': len(table),
        'source_fields': len(table.colnames), 'unique_hip_ids': len(np.unique(ids)),
        'hip_min': int(ids.min()), 'hip_max': int(ids.max()),
        'hip_ids_sha256': hashlib.sha256(membership).hexdigest(),
        'missing_hip_ids': [], 'unexpected_hip_ids': [],
        'valid_direction_rows': int(direction.sum()),
        'missing_direction_rows': int((~direction).sum()),
        'direction_and_vmag_rows': int((direction & ~v_missing).sum()),
        'direction_and_vmag_le_6_5_rows': int((direction & ~v_missing & (np.asarray(table['Vmag']) <= 6.5)).sum()),
        'positive_parallax_rows': int(positive.sum()),
        'nonpositive_parallax_rows': int((~plx_missing & ~positive).sum()),
        'masked_values': {name: int(np.ma.getmaskarray(table[name]).sum()) for name in table.colnames},
        'interpretation': 'Source-selection completeness; not astronomical completeness, distance quality or runtime eligibility',
    }


def create_hipparcos_snapshot(*, output_dir=DEFAULT_OUTPUT_DIR, input_file=None, readme_file=None,
                              current_path=DEFAULT_CURRENT_CATALOG, timeout=30, retries=2,
                              fetcher=fetch_file):
    """Publish an immutable verified main-table candidate; never write app inputs."""
    if (input_file is None) != (readme_file is None):
        raise ValueError('Local Hipparcos import requires both --input-file and --readme')
    current_checksum = file_sha256(current_path)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.staging-', dir=output_dir) as temporary:
        staging = Path(temporary)
        acquisition = {}
        for name, local, limit in [('ReadMe', readme_file, MAX_README_BYTES),
                                   (SOURCE_TABLE, input_file, MAX_SOURCE_BYTES)]:
            target = staging / name
            acquisition[name] = (copy_source(local, target, limit) if local is not None else
                                 fetcher(SOURCE_BASE_URL + name, target, max_bytes=limit,
                                         timeout=timeout, retries=retries))
        table = parse_hipparcos_file(staging / SOURCE_TABLE, staging / 'ReadMe')
        completeness = validate_hipparcos_table(table)
        for name in ('hip_ids.txt.gz', 'membership.vot.gz', 'membership.source.json'):
            copy_source(MEMBERSHIP_REFERENCE_DIR / name, staging / name, 2 * 1024 * 1024)
        table.meta['membership_reference'] = {
            'canonical_ids_sha256': EXPECTED_HIP_IDS_SHA256,
            'provenance_file': 'membership.source.json',
            'scope': 'Exact identity set, independent identifier-only VizieR representation of the same catalogue',
        }
        acquisition['selection'] = 'Complete I/239 hip_main.dat, H0–H77; no filters or row limits'
        table.meta['acquisition'] = acquisition
        catalog_path = staging / 'catalog.ecsv.gz'
        # Astropy's ASCII writer does not compress just because a path ends in
        # .gz. Supply an explicit gzip text stream and verify the actual bytes.
        with gzip.open(catalog_path, 'wt', encoding='utf-8', newline='') as stream:
            table.write(stream, format='ascii.ecsv')
        with catalog_path.open('rb') as stream:
            if stream.read(2) != b'\x1f\x8b':
                raise ValueError('Candidate ECSV is not gzip encoded')
        restored = Table.read(catalog_path, format='ascii.ecsv')
        assert_table_roundtrip(table, restored)
        del restored
        if file_sha256(current_path) != current_checksum:
            raise ValueError('Current catalogue changed during acquisition; refusing to publish this verification')
        report = {
            'status': 'verified_source_complete_candidate_only', 'runtime_catalog_changed': False,
            'completeness': completeness,
            'ecsv_roundtrip': 'passed: all values, masks, types, units, descriptions and metadata',
            'current_catalog': {'file': Path(current_path).name, 'sha256_before': current_checksum,
                                'sha256_after': file_sha256(current_path), 'modified_by_downloader': False},
            'limitations': ['Complete main catalogue only; annexes and epoch photometry not acquired.',
                            'No crossmatch, scientific photometry decision or distance inference performed.',
                            'Missing astrometry and photometry and nonpositive parallaxes are preserved.',
                            'Source completeness and ECSV fidelity do not authorize runtime promotion.'],
        }
        (staging / 'verification.json').write_text(json.dumps(report, indent=2, allow_nan=False) + '\n')
        manifest = {
            'schema_version': 1, 'catalog_id': CATALOG_ID, 'table': SOURCE_TABLE,
            'title': 'The Hipparcos Main Catalogue', 'release': 'ESA 1997',
            'citation': 'ESA, 1997, The Hipparcos and Tycho Catalogues, ESA SP-1200; 1997HIP...C......0E',
            'documentation_url': DOCUMENTATION_URL, 'source_base_url': SOURCE_BASE_URL,
            'rows': len(table), 'columns': len(table.colnames), 'status': report['status'],
            'acquisition': acquisition, 'coordinates': table.meta['coordinates'],
            'photometry': table.meta['photometry'], 'scope': table.meta['scope'],
            'software': {'python': platform.python_version(), 'astropy': astropy.__version__,
                         'numpy': np.__version__, 'pipeline_sha256': file_sha256(__file__),
                         'roundtrip_module_sha256': file_sha256(ROOT / 'src/starmaps/catalog_download.py')},
            'files': {path.name: {'sha256': file_sha256(path), 'bytes': path.stat().st_size}
                      for path in sorted(staging.iterdir())},
            'promotion': 'candidate only; no automatic runtime activation',
        }
        (staging / 'manifest.json').write_text(json.dumps(manifest, indent=2, allow_nan=False) + '\n')
        name = (datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '-'
                + table.meta['source_sha256'][:12] + '-' + uuid4().hex[:8])
        destination = output_dir / name
        if destination.exists():
            raise FileExistsError(destination)
        os.rename(staging, destination)
    return destination, report
