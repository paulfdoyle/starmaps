"""Versioned measurement tables for verified Hipparcos snapshots, never app inputs."""

from collections import Counter
import json
import os
from pathlib import Path
import platform
import shutil
import tempfile
from uuid import uuid4

from astropy.table import Table
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from starmaps.catalog_download import DEFAULT_CURRENT_CATALOG, ROOT, utc_now
from starmaps.hipparcos_download import (
    EXPECTED_HIP_IDS_SHA256, file_sha256, validate_hipparcos_table,
)


FORMAT = 'starmaps.normalized'
VERSION = 1
DISTANCE_POLICY = 'inverse_parallax_snr10_v1'
DEFAULT_OUTPUT_DIR = ROOT / 'data/processed/candidates/hipparcos-normalized'
TABLE_NAMES = ('sources', 'identifiers', 'astrometry', 'photometry', 'distances', 'source_measurements')


def field(name, dtype, unit='1', nullable=True, **metadata):
    return pa.field(name, dtype, nullable=nullable,
                    metadata={key: str(value) for key, value in {'unit': unit, **metadata}.items()})


def schema(name, fields, **metadata):
    return pa.schema(fields, metadata={key: str(value) for key, value in {
        'format': FORMAT, 'schema_version': VERSION, 'table': name, **metadata}.items()})


def native_values(stars, column):
    values = np.asarray(stars[column])
    mask = np.ma.getmaskarray(stars[column])
    return pa.array(values.tolist() if values.dtype.kind in 'US' else values, mask=mask)


def distance_policy(parallax, error):
    """Return a nullable estimate and an explicit reason, never a placeholder."""
    if parallax is None:
        return None, None, 'missing_parallax'
    if not np.isfinite(parallax) or parallax <= 0:
        return None, None, 'nonpositive_parallax'
    if error is None or not np.isfinite(error) or error <= 0:
        return None, None, 'missing_or_invalid_error'
    if parallax / error < 10:
        return None, None, 'low_snr'
    return 1000 / parallax, 1000 * error / parallax ** 2, 'accepted_snr10'


def photometric_scope(flag):
    if flag == '*':
        return 'combined', None
    if flag == '-':
        return 'multiple_uncorrected', None
    if flag and len(flag) == 1 and 'A' <= flag <= 'Z':
        return 'component', flag
    return 'unspecified', None


def normalized_tables(stars):
    """Map every source record without crossmatching or identifying physical stars."""
    n = len(stars)
    ids = np.asarray(stars['HIP'], dtype=np.uint64)
    keys = [f'hipparcos/1997/HIP/{int(value)}' for value in ids]
    text = pa.string()
    key_field = field('source_key', text, nullable=False)
    sources = pa.Table.from_arrays([
        pa.array(keys), pa.array(['I/239'] * n), pa.array(['ESA1997'] * n),
        pa.array(['hip_main.dat'] * n), pa.array([str(int(i)) for i in ids]), pa.array(ids)],
        schema=schema('sources', [key_field, field('catalogue', text, nullable=False),
            field('release', text, nullable=False), field('source_table', text, nullable=False),
            field('source_id', text, nullable=False), field('source_numeric_id', pa.uint64(), nullable=False)]))
    identifiers = {'source_key': [], 'namespace': [], 'value': []}
    for column in ('HIP', 'HD', 'BD', 'CoD', 'CPD'):
        for key, value in zip(keys, native_values(stars, column).to_pylist()):
            if value is not None:
                identifiers['source_key'].append(key)
                identifiers['namespace'].append(column)
                identifiers['value'].append(str(value))
    identifiers = pa.Table.from_pydict(identifiers, schema=schema('identifiers', [key_field,
        field('namespace', text, nullable=False), field('value', text, nullable=False)]))
    astrometric = {
        'ra_deg': ('RAdeg', 'deg'), 'dec_deg': ('DEdeg', 'deg'),
        'parallax_mas': ('Plx', 'mas'), 'parallax_error_mas': ('e_Plx', 'mas'),
        'pm_ra_cosdec_mas_per_year': ('pmRA', 'mas/yr'), 'pm_dec_mas_per_year': ('pmDE', 'mas/yr'),
        'ra_cosdec_error_mas': ('e_RAdeg', 'mas'), 'dec_error_mas': ('e_DEdeg', 'mas'),
        'pm_ra_error_mas_per_year': ('e_pmRA', 'mas/yr'), 'pm_dec_error_mas_per_year': ('e_pmDE', 'mas/yr'),
    }
    astrometry = pa.Table.from_arrays([pa.array(keys), pa.array([1991.25] * n)] +
        [native_values(stars, source).cast(pa.float64()) for source, _ in astrometric.values()],
        schema=schema('astrometry', [key_field, field('reference_epoch_jyear', pa.float64(), 'yr', False)] +
            [field(name, pa.float64(), unit, source_field=source) for name, (source, unit) in astrometric.items()],
            frame='ICRS', epoch_scale='TT', propagation='none'))
    photometry = {name: [] for name in ('source_key', 'band', 'magnitude', 'error_mag', 'statistic',
        'source_field', 'scope', 'component_label', 'scope_flag', 'magnitude_source_code')}
    for band, source, error, statistic, flag_name in [
        ('JohnsonV', 'Vmag', None, 'catalogue_value', 'CombMag'),
        ('HipparcosHp', 'Hpmag', 'e_Hpmag', 'median', 'm_Hpmag'),
        ('TychoBT', 'BTmag', 'e_BTmag', 'mean', 'm_BTmag'),
        ('TychoVT', 'VTmag', 'e_VTmag', 'mean', 'm_BTmag'),
    ]:
        values = native_values(stars, source).to_pylist()
        errors = native_values(stars, error).to_pylist() if error else [None] * n
        flags = native_values(stars, flag_name).to_pylist()
        codes = native_values(stars, 'r_Vmag').to_pylist() if source == 'Vmag' else [None] * n
        scopes = [photometric_scope(flag) for flag in flags]
        additions = [keys, [band] * n, values, errors, [statistic] * n, [source] * n,
                     [scope[0] for scope in scopes], [scope[1] for scope in scopes], flags, codes]
        for name, values in zip(photometry, additions):
            photometry[name].extend(values)
    photometry = pa.Table.from_pydict(photometry, schema=schema('photometry', [key_field,
        field('band', text, nullable=False), field('magnitude', pa.float64(), 'mag'),
        field('error_mag', pa.float64(), 'mag'), field('statistic', text, nullable=False),
        field('source_field', text, nullable=False), field('scope', text, nullable=False),
        field('component_label', text), field('scope_flag', text), field('magnitude_source_code', text)],
        measurement_epoch='not supplied; native astrometric epoch is not a photometric observation date',
        policy='No band conversion or choice of representative display brightness'))
    estimates = [distance_policy(p, e) for p, e in zip(astrometry['parallax_mas'].to_pylist(),
                                                      astrometry['parallax_error_mas'].to_pylist())]
    distances = pa.Table.from_arrays([pa.array(keys),
        pa.array([row[0] for row in estimates], type=pa.float64()),
        pa.array([row[1] for row in estimates], type=pa.float64()),
        pa.array([row[2] for row in estimates])], schema=schema('distances', [key_field,
            field('distance_pc', pa.float64(), 'pc'), field('linearized_error_pc', pa.float64(), 'pc'),
            field('status', text, nullable=False)], policy=DISTANCE_POLICY,
            limitations='SNR screening only; no zero-point correction, prior, extinction or binary-quality claim'))
    raw_fields = [key_field] + [field(name, native_values(stars, name).type,
        str(stars[name].unit) if stars[name].unit is not None else '1',
        source_metadata_json=json.dumps(stars[name].meta, sort_keys=True),
        description=stars[name].description or '') for name in stars.colnames]
    raw = pa.Table.from_arrays([pa.array(keys)] + [native_values(stars, name) for name in stars.colnames],
        schema=schema('source_measurements', raw_fields,
                      source_metadata_json=json.dumps(stars.meta, sort_keys=True)))
    return dict(zip(TABLE_NAMES, [sources, identifiers, astrometry, photometry, distances, raw]))


def verify_tables(tables):
    """Enforce cross-table keys, source coverage and measurement fidelity."""
    sources = tables['sources']
    keys = sources['source_key'].to_pylist()
    if len(set(keys)) != len(keys):
        raise ValueError('Duplicate source keys')
    expected = set(keys)
    for name in ('astrometry', 'distances', 'source_measurements'):
        actual = tables[name]['source_key'].to_pylist()
        if len(actual) != len(keys) or len(set(actual)) != len(keys) or set(actual) != expected:
            raise ValueError(f'Incomplete or duplicate cross-table keys in {name}')
    for name in ('identifiers', 'photometry'):
        if not set(tables[name]['source_key'].to_pylist()) <= expected:
            raise ValueError(f'Orphan source keys in {name}')
    photos = tables['photometry'].to_pydict()
    pairs = list(zip(photos['source_key'], photos['band']))
    if len(set(pairs)) != len(keys) * 4 or len(pairs) != len(keys) * 4:
        raise ValueError('Missing or duplicate band measurements')
    raw = tables['source_measurements']
    ids = raw['HIP'].to_pylist()
    if (sources['source_numeric_id'].to_pylist() != ids
            or sources['source_id'].to_pylist() != [str(value) for value in ids]):
        raise ValueError('Source identity changed during normalization')
    for column in tables['astrometry'].schema:
        original = (column.metadata or {}).get(b'source_field')
        if original and tables['astrometry'][column.name].to_pylist() != raw[original.decode()].to_pylist():
            raise ValueError(f'Source astrometry mismatch for {column.name}')
    for band, column, flag in [('JohnsonV', 'Vmag', 'CombMag'), ('HipparcosHp', 'Hpmag', 'm_Hpmag'),
                               ('TychoBT', 'BTmag', 'm_BTmag'), ('TychoVT', 'VTmag', 'm_BTmag')]:
        selected = [(key, value, scope_flag) for key, b, value, scope_flag in zip(
            photos['source_key'], photos['band'], photos['magnitude'], photos['scope_flag']) if b == band]
        if selected != list(zip(keys, raw[column].to_pylist(), raw[flag].to_pylist())):
            raise ValueError(f'Source photometry mismatch for {band}')
    return {'source_records': len(keys), 'photometric_records': len(pairs),
            'distance_status_counts': dict(Counter(tables['distances']['status'].to_pylist())),
            'all_native_fields_retained': raw.num_columns - 1,
            'cross_table_keys': 'passed', 'source_band_values_and_scope_flags': 'passed'}


def normalize_hipparcos(snapshot, *, output_dir=DEFAULT_OUTPUT_DIR,
                       current_path=DEFAULT_CURRENT_CATALOG):
    snapshot = Path(snapshot).resolve()
    source_manifest = json.loads((snapshot / 'manifest.json').read_text())
    if (source_manifest.get('catalog_id'), source_manifest.get('table'), source_manifest.get('status')) != (
            'I/239', 'hip_main.dat', 'verified_source_complete_candidate_only'):
        raise ValueError('Expected a verified complete Hipparcos main-table snapshot')
    for name, info in source_manifest['files'].items():
        if Path(name).name != name or file_sha256(snapshot / name) != info['sha256']:
            raise ValueError(f'Source snapshot checksum/path mismatch: {name}')
    current_checksum = file_sha256(current_path)
    stars = Table.read(snapshot / 'catalog.ecsv.gz', format='ascii.ecsv')
    completeness = validate_hipparcos_table(stars)
    tables = normalized_tables(stars)
    checks = verify_tables(tables)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.staging-', dir=output_dir) as temporary:
        stage = Path(temporary)
        files = {}
        for name, table in tables.items():
            path = stage / f'{name}.parquet'
            pq.write_table(table, path, compression='snappy', row_group_size=8192, version='2.6')
            restored = pq.read_table(path)
            if not table.equals(restored, check_metadata=True):
                raise ValueError(f'Parquet round trip changed {name}')
            files[name] = {'file': path.name, 'rows': table.num_rows,
                           'bytes': path.stat().st_size, 'sha256': file_sha256(path)}
        for original, target in [('manifest.json', 'source_manifest.json'), ('ReadMe', 'source_ReadMe')]:
            shutil.copyfile(snapshot / original, stage / target)
        if file_sha256(current_path) != current_checksum:
            raise ValueError('Current app catalogue changed during normalization')
        report = {'status': 'verified_normalized_candidate_only', 'runtime_catalog_changed': False,
                  'checks': checks, 'parquet_roundtrip': 'all values, masks, types and metadata passed',
                  'source_completeness': completeness,
                  'current_catalogue_sha256': current_checksum}
        (stage / 'verification.json').write_text(json.dumps(report, indent=2) + '\n')
        manifest = {'format': FORMAT, 'schema_version': VERSION, 'status': report['status'],
            'catalogue': 'I/239', 'release': 'ESA1997', 'rows': len(stars),
            'membership_sha256': EXPECTED_HIP_IDS_SHA256, 'coordinate_frame': 'ICRS',
            'reference_epoch_jyear': 1991.25, 'distance_policy': DISTANCE_POLICY,
            'created_utc': utc_now(), 'source_snapshot': str(snapshot),
            'source_snapshot_manifest_sha256': file_sha256(snapshot / 'manifest.json'),
            'current_catalogue_sha256': current_checksum, 'tables': files,
            'ancillary_files': {name: file_sha256(stage / name) for name in
                                ('source_manifest.json', 'source_ReadMe', 'verification.json')},
            'software': {'python': platform.python_version(), 'pyarrow': pa.__version__,
                         'normalizer_sha256': file_sha256(__file__)},
            'limitations': ['Source records, not deduplicated physical stars.',
                'Native J1991.25 epoch, no epoch propagation or band conversion.',
                'Inverse-parallax SNR>=10 is a processing policy, not validated distance posteriors.',
                'No component flux combination, current-app promotion or source crossmatch.']}
        (stage / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
        name = 'hipparcos-v1-' + uuid4().hex[:12]
        destination = output_dir / name
        if destination.exists():
            raise FileExistsError(destination)
        os.rename(stage, destination)
    return destination, report
