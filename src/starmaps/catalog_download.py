"""Acquire and verify candidate Bright Star Catalog snapshots; never promote them."""

from datetime import datetime, timezone
import gzip
import hashlib
from http.client import IncompleteRead
import io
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
import zlib

import astropy
from astropy.coordinates import SkyCoord
from astropy.table import MaskedColumn, Table
import astropy.units as u
import numpy as np

from starmaps.catalog import load_catalog
from starmaps.reference_catalog import DEFAULT_BSC_REFERENCE, read_heasarc_catalog


ROOT = Path(__file__).resolve().parents[2]
BSC_URL = 'https://heasarc.gsfc.nasa.gov/FTP/heasarc/dbase/tdat_files/heasarc_bsc5p.tdat.gz'
BSC_DOCUMENTATION = 'https://heasarc.gsfc.nasa.gov/W3Browse/star-catalog/bsc5p.html'
BSC_TABLE = 'heasarc_bsc5p'
BSC_BIBCODE = 'V/50/catalog'
EXPECTED_HR_IDS = frozenset(range(1, 9111))
# Historical HR entries explicitly identified as non-stellar by HEASARC.
NONSTELLAR_HR_IDS = frozenset([92, 95, 182, 1057, 1841, 2472, 2496, 3515,
                             3671, 6309, 6515, 7189, 7539, 8296])
DEFAULT_CURRENT_CATALOG = ROOT / 'data/processed/updated_merged_star_exo_data.json'
DEFAULT_OUTPUT_DIR = ROOT / 'data/raw/candidates/bsc5'
MAX_DOWNLOAD_BYTES = 8 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 32 * 1024 * 1024
RETRYABLE_HTTP_CODES = frozenset([408, 429, 500, 502, 503, 504])


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def fetch_bsc(*, timeout=30, retries=2, opener=urlopen, sleep=time.sleep):
    """Fetch one bounded, complete export, retrying only transient failures."""
    if not (np.isfinite(timeout) and 0 < timeout <= 120):
        raise ValueError('Timeout must be finite and between 0 and 120 seconds')
    if not isinstance(retries, int) or not 0 <= retries <= 5:
        raise ValueError('Retries must be an integer between 0 and 5')
    request = Request(BSC_URL, headers={'User-Agent': 'starmaps-catalog-downloader/1.0'})
    for attempt in range(retries + 1):
        try:
            with opener(request, timeout=timeout) as response:
                final_url = response.geturl()
                if not final_url.startswith('https://'):
                    raise ValueError('Catalog download redirected away from HTTPS')
                length = response.headers.get('Content-Length')
                if length is not None and (int(length) < 0 or int(length) > MAX_DOWNLOAD_BYTES):
                    raise ValueError('Catalog response exceeds the download size limit')
                data = response.read(MAX_DOWNLOAD_BYTES + 1)
                if len(data) > MAX_DOWNLOAD_BYTES:
                    raise ValueError('Catalog response exceeds the download size limit')
                if length is not None and len(data) != int(length):
                    raise IncompleteRead(data, max(0, int(length) - len(data)))
                return data, {
                    'mode': 'http_download', 'requested_url': BSC_URL,
                    'final_url': final_url, 'retrieved_utc': utc_now(),
                    'attempts': attempt + 1, 'timeout_seconds': timeout,
                    'http_status': response.status,
                    'response_headers': {key: response.headers[key] for key in
                                         ['Content-Type', 'Content-Length', 'Last-Modified', 'ETag']
                                         if key in response.headers},
                    'selection': 'Full HEASARC BSC5P export; no filters or row limit',
                }
        except HTTPError as error:
            retryable = error.code in RETRYABLE_HTTP_CODES
            error.close()
            if not retryable or attempt == retries:
                raise OSError(f'BSC download failed with HTTP {error.code}') from error
        except (URLError, TimeoutError, IncompleteRead, ConnectionError) as error:
            if attempt == retries:
                raise OSError(f'BSC download failed after {attempt + 1} attempt(s): {error}') from error
        sleep(min(2 ** attempt, 8))
    raise AssertionError('Unreachable retry state')


def parse_bsc_export(data):
    """Parse all TDAT fields with their types, null masks, units and source metadata."""
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(data)) as stream:
            unpacked = stream.read(MAX_UNCOMPRESSED_BYTES + 1)
        if len(unpacked) > MAX_UNCOMPRESSED_BYTES:
            raise ValueError('Uncompressed catalog exceeds the size limit')
        text = unpacked.decode('utf-8')
    except (OSError, EOFError, zlib.error, UnicodeError) as error:
        raise ValueError('Catalog is not a complete UTF-8 gzip export') from error
    if not text.startswith('<HEADER>\n') or text.count('<DATA>\n') != 1:
        raise ValueError('Missing or ambiguous TDAT header/data boundary')
    header, body = text.split('<DATA>\n', 1)
    if body.count('<END>') != 1 or body.split('<END>', 1)[1].strip():
        raise ValueError('Missing TDAT end marker or unexpected trailing content')
    body = body.split('<END>', 1)[0]
    declared = re.search(r'^#\s+TOTAL ROWS:\s+(\d+)\s*$', header, re.MULTILINE)
    order = re.search(r'^line\[1\] = (.+)$', header, re.MULTILINE)
    if declared is None or order is None:
        raise ValueError('TDAT export lacks row count or column order')
    names = order.group(1).split()
    if len(set(names)) != len(names):
        raise ValueError('Duplicate TDAT column names')
    metadata = dict(re.findall(r'^(\w+) = (.+)$', header, re.MULTILINE))
    metadata = {key: value.strip('"') for key, value in metadata.items()}
    if metadata.get('table_name') != BSC_TABLE or metadata.get('catalog_bibcode', '').strip('<>') != BSC_BIBCODE:
        raise ValueError('Export is not the expected HEASARC BSC5P table')
    fields = {}
    for line in header.splitlines():
        if not line.startswith('field['):
            continue
        match = re.fullmatch(r'field\[(\w+)\] = (\S+)\s+\[([^]]+)\]\s*(.*?)\s*// (.*)', line)
        if match is None or match[1] in fields:
            raise ValueError(f'Unsupported or duplicate field definition: {line}')
        name, declaration, ucd, flags, description = match.groups()
        kind = re.match(r'^(char|int|float)\d+', declaration)
        if kind is None:
            raise ValueError(f'Unsupported source type for {name}: {declaration}')
        source_unit = declaration.split('_', 1)[1] if '_' in declaration else None
        unit = None
        origin = None
        if source_unit is not None:
            unit = u.Unit({'degree': 'deg'}.get(source_unit, source_unit))
            origin = 'TDAT field declaration'
        elif kind[1] != 'char' and any(tag.startswith(('phot.mag', 'phot.color')) for tag in ucd.split(';')):
            unit = u.mag
            origin = 'Magnitude/color UCD in TDAT header'
        elif name == 'm_sep':
            unit = u.arcsec
            origin = 'BSC V/50 catalog Sep field (arcsec); TDAT header omits unit'
        fields[name] = dict(source_declaration=declaration, source_unit=source_unit,
                            ucd=ucd, source_flags=flags, description=description,
                            unit=str(unit) if unit is not None else None, unit_origin=origin,
                            kind=kind[1])
    if set(fields) != set(names):
        raise ValueError('TDAT field declarations and data column order disagree')
    rows = []
    for number, line in enumerate(body.splitlines(), start=1):
        if not line.strip():
            continue
        if not line.endswith('|'):
            raise ValueError(f'Truncated TDAT row {number}')
        row = line[:-1].split('|')
        if len(row) != len(names):
            raise ValueError(f'Wrong number of fields in TDAT row {number}')
        rows.append(row)
    if len(rows) != int(declared[1]):
        raise ValueError(f'Declared {declared[1]} rows but received {len(rows)}')
    table = Table(masked=True)
    for index, name in enumerate(names):
        field = fields[name]
        values = [row[index].strip() for row in rows]
        mask = [value == '' for value in values]
        try:
            if field['kind'] == 'int':
                values = np.array([int(value) if value else 0 for value in values], dtype=np.int64)
            elif field['kind'] == 'float':
                values = np.array([float(value) if value else 0. for value in values], dtype=np.float64)
                if not np.isfinite(values).all():
                    raise ValueError('Nonfinite numeric source value')
            else:
                values = np.array(values, dtype=str)
        except (ValueError, OverflowError) as error:
            raise ValueError(f'Invalid source values in column {name}') from error
        column = MaskedColumn(values, name=name, mask=mask,
                              unit=field['unit'], description=field['description'])
        column.meta = {key: value for key, value in field.items() if key != 'description'}
        table.add_column(column)
    dates = dict(re.findall(r'^#\s+(CREATION DATE|LAST MODIFIED|EXGEST DATE): (.+)$', header, re.MULTILINE))
    table.meta = {
        'catalog_id': BSC_BIBCODE, 'source_table': BSC_TABLE,
        'source_url': BSC_URL, 'documentation_url': BSC_DOCUMENTATION,
        'source_sha256': sha256(data), 'source_metadata': metadata, 'source_dates': dates,
        'declared_rows': int(declared[1]),
        'coordinates': {'ra_dec': 'Equatorial J2000 as supplied; no ICRS transformation applied',
                        'equinox': metadata.get('equinox'),
                        'proper_motion': 'FK5 J2000, per HEASARC documentation',
                        'other_epochs': 'Retained in separate native columns and descriptions'},
        'nonstellar_hr_ids': sorted(NONSTELLAR_HR_IDS),
        'processing': 'Preserve source values; no distance inference, selection, enrichment or runtime promotion',
    }
    return table, header + '<DATA>\n'


def validate_bsc_table(table):
    """Enforce full HR membership and usable photometry/positions for every star."""
    required_units = {'hr': None, 'hd': None, 'ra': u.deg, 'dec': u.deg,
                      'vmag': u.mag, 'parallax': u.arcsec,
                      'pmra': u.arcsec / u.yr, 'pmdec': u.arcsec / u.yr}
    for name, unit in required_units.items():
        if name not in table.colnames or table[name].unit != unit:
            raise ValueError(f'Missing column or unexpected units for {name}; expected {unit}')
    if table['hr'].dtype.kind not in 'iu' or np.any(np.ma.getmaskarray(table['hr'])):
        raise ValueError('HR identifiers must be unmasked integers')
    hr = np.asarray(table['hr'])
    if len(set(hr)) != len(hr):
        raise ValueError('Duplicate HR identifiers')
    missing, extra = EXPECTED_HR_IDS - set(hr), set(hr) - EXPECTED_HR_IDS
    if missing or extra:
        raise ValueError(f'Incomplete BSC membership: missing HR {sorted(missing)}, unexpected HR {sorted(extra)}')
    stellar = ~np.isin(hr, list(NONSTELLAR_HR_IDS))
    for name, lower, upper in [('ra', 0, 360), ('dec', -90, 90)]:
        column = table[name]
        mask = np.ma.getmaskarray(column)
        values = np.asarray(column)
        invalid = (~np.isfinite(values) | (values < lower) | (values > upper)
                   | ((values == 360) if name == 'ra' else False)) & ~mask
        if np.any(invalid) or np.any(mask & stellar):
            raise ValueError(f'Invalid or missing stellar coordinates in {name}')
    magnitude_mask = np.ma.getmaskarray(table['vmag'])
    if (np.any(magnitude_mask & stellar)
            or not np.isfinite(np.asarray(table['vmag'])[~magnitude_mask]).all()):
        raise ValueError('Missing or nonfinite stellar V magnitudes')
    bright = stellar & ~magnitude_mask & (np.asarray(table['vmag']) <= 6.5)
    return {'status': 'passed', 'expected_hr_rows': len(EXPECTED_HR_IDS),
            'rows': len(table), 'stellar_rows': int(stellar.sum()),
            'nonstellar_rows': int((~stellar).sum()), 'bright_limit_vmag': 6.5,
            'bright_stellar_rows': int(bright.sum()), 'bright_hr_ids': sorted(map(int, hr[bright])),
            'missing_hr_ids': [], 'unexpected_hr_ids': [],
            'masked_values': {name: int(np.ma.getmaskarray(table[name]).sum()) for name in table.colnames}}


def assert_table_roundtrip(original, restored):
    if original.colnames != restored.colnames or original.meta != restored.meta:
        raise ValueError('ECSV round trip lost table metadata or columns')
    for name in original.colnames:
        left, right = original[name], restored[name]
        if (left.unit != right.unit or left.description != right.description or left.meta != right.meta
                or left.dtype.kind != right.dtype.kind
                or not np.array_equal(np.ma.getmaskarray(left), np.ma.getmaskarray(right))
                or not np.array_equal(np.asarray(left)[~np.ma.getmaskarray(left)],
                                      np.asarray(right)[~np.ma.getmaskarray(right)])):
            raise ValueError(f'ECSV round trip changed values, masks, types or metadata in {name}')


def compare_pinned_reference(table, data, reference_path):
    reference = read_heasarc_catalog(reference_path).set_index('hr')
    hr = np.asarray(table['hr'])
    if set(reference.index) != EXPECTED_HR_IDS:
        raise ValueError('Pinned reference has incomplete HR membership')
    differences = {}
    for name in ['ra', 'dec', 'vmag', 'parallax']:
        baseline = reference.loc[hr, name].to_numpy(float)
        values = np.asarray(table[name])
        mask = np.ma.getmaskarray(table[name])
        changed = mask != np.isnan(baseline)
        changed |= ~mask & ~np.isnan(baseline) & ~np.isclose(values, baseline, rtol=0, atol=1e-10)
        differences[name] = sorted(map(int, hr[changed]))
    reference_sha = sha256(Path(reference_path).read_bytes())
    return {'file': Path(reference_path).name, 'sha256': reference_sha,
            'raw_bytes_match': sha256(data) == reference_sha,
            'changed_hr_ids_by_field': differences,
            'core_fields_match': not any(differences.values())}


def compare_current_catalog(table, current_path, reference_path):
    current_path = Path(current_path)
    raw_bytes = current_path.read_bytes()
    raw = json.loads(raw_bytes)
    by_hr = {int(row['hr']): row for row in raw if row.get('hip') not in (99998, 99999)}
    runtime = load_catalog(current_path, reference_path=reference_path)
    runtime_bright = set(runtime.loc[runtime.mag <= 6.5, 'hr'].astype(int))
    native_hr = np.asarray(table['hr'])
    bright = (~np.isin(native_hr, list(NONSTELLAR_HR_IDS)) & ~table['vmag'].mask
              & (np.asarray(table['vmag']) <= 6.5))
    new_bright = set(map(int, native_hr[bright]))
    magnitude_changes, separations = [], []
    for row in table:
        old = by_hr.get(int(row['hr']))
        if old is None:
            continue
        try:
            old_mag = float(old['mag'])
            if not np.ma.is_masked(row['vmag']) and abs(old_mag - float(row['vmag'])) > 0.100001:
                magnitude_changes.append(int(row['hr']))
            ra, dec = float(old['ra_decdeg']), float(old['dec_decdeg'])
        except (ValueError, TypeError, KeyError):
            continue
        if not (np.ma.is_masked(row['ra']) or np.ma.is_masked(row['dec'])):
            separations.append((ra, dec, float(row['ra']), float(row['dec'])))
    max_separation = None
    if separations:
        coords = np.array(separations)
        left = SkyCoord(ra=coords[:, 0] * u.deg, dec=coords[:, 1] * u.deg)
        right = SkyCoord(ra=coords[:, 2] * u.deg, dec=coords[:, 3] * u.deg)
        max_separation = float(np.nanmax(left.separation(right).arcsec))
    return {'file': current_path.name, 'sha256': sha256(raw_bytes),
            'current_runtime_bright_rows': len(runtime_bright),
            'candidate_bright_rows': len(new_bright),
            'candidate_bright_not_in_current_sky_hr_ids': sorted(new_bright - runtime_bright),
            'current_sky_not_in_candidate_bright_hr_ids': sorted(runtime_bright - new_bright),
            'hr_ids_absent_from_original_json': sorted(EXPECTED_HR_IDS - set(by_hr)),
            'magnitude_difference_gt_0_1_hr_ids': sorted(magnitude_changes),
            'maximum_position_separation_arcsec': max_separation,
            'interpretation': 'Differences are review items, not corrections applied to the active catalog'}


def create_bsc_snapshot(*, output_dir=DEFAULT_OUTPUT_DIR, input_file=None,
                        reference_path=DEFAULT_BSC_REFERENCE,
                        current_path=DEFAULT_CURRENT_CATALOG, timeout=30, retries=2,
                        fetcher=fetch_bsc):
    """Stage and atomically publish a new candidate bundle. Never overwrite inputs."""
    if input_file is None:
        data, acquisition = fetcher(timeout=timeout, retries=retries)
    else:
        with Path(input_file).open('rb') as stream:
            data = stream.read(MAX_DOWNLOAD_BYTES + 1)
        acquisition = {'mode': 'local_import', 'input_file': Path(input_file).name,
                       'imported_utc': utc_now(), 'requested_url': BSC_URL,
                       'selection': 'Full supplied export; no filters or row limit'}
    if len(data) > MAX_DOWNLOAD_BYTES:
        raise ValueError('Catalog input exceeds the download size limit')
    table, header = parse_bsc_export(data)
    completeness = validate_bsc_table(table)
    reference = compare_pinned_reference(table, data, reference_path)
    current = compare_current_catalog(table, current_path, reference_path)
    status = ('verified_against_pinned_reference' if reference['raw_bytes_match'] and reference['core_fields_match']
              else 'requires_review')
    report = {'status': status, 'runtime_catalog_changed': False,
              'completeness': completeness, 'pinned_reference': reference,
              'current_catalog_comparison': current,
              'limitations': ['Verification is against the pinned source, not a new independent measurement.',
                              'Source photometry, variability and multiple-star treatment still need scientific review.',
                              'Candidate snapshots never change the renderer input, even when verification passes.']}
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    name = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '-' + sha256(data)[:12] + '-' + uuid4().hex[:8]
    destination = output_dir / name
    with tempfile.TemporaryDirectory(prefix='.staging-', dir=output_dir) as temporary:
        staging = Path(temporary)
        raw_path = staging / 'source.tdat.gz'
        raw_path.write_bytes(data)
        (staging / 'source-header.txt').write_text(header, encoding='utf-8')
        table.meta['acquisition'] = acquisition
        table.write(staging / 'catalog.ecsv', format='ascii.ecsv')
        restored = Table.read(staging / 'catalog.ecsv', format='ascii.ecsv')
        assert_table_roundtrip(table, restored)
        report['ecsv_roundtrip'] = 'passed: all values, masks, column metadata and units preserved'
        (staging / 'verification.json').write_text(json.dumps(report, indent=2, allow_nan=False) + '\n')
        manifest = {
            'schema_version': 1, 'catalog_id': BSC_BIBCODE, 'table': BSC_TABLE,
            'title': 'Bright Star Catalog, 5th Revised Edition (preliminary)',
            'authors': 'D. Hoffleit and W. H. Warren Jr. (1991)',
            'documentation_url': BSC_DOCUMENTATION, 'acquisition': acquisition,
            'rows': len(table), 'columns': len(table.colnames), 'status': status,
            'source_dates': table.meta['source_dates'], 'coordinates': table.meta['coordinates'],
            'software': {'python': platform.python_version(), 'astropy': astropy.__version__,
                         'numpy': np.__version__, 'pipeline_sha256': sha256(Path(__file__).read_bytes())},
            'files': {path.name: {'sha256': sha256(path.read_bytes()), 'bytes': path.stat().st_size}
                      for path in sorted(staging.iterdir())},
            'promotion': 'candidate only; no automatic runtime activation',
        }
        (staging / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
        if destination.exists():
            raise FileExistsError(destination)
        os.rename(staging, destination)
    return destination, report
