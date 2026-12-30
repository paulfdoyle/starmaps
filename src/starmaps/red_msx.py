"""Lossless import of the publisher-linked RMS table, without distance inference."""
import json
from pathlib import Path
import re

import numpy as np
import pyarrow as pa
from astropy.coordinates import Angle
from astropy.table import Table

from starmaps.galactic_acquisition import array_native


NAME = re.compile(r'^(G\d{3}\.\d{4}[+-]\d{2}\.\d{4})([A-Z]?)$')
FIELDS = ['Name', 'RAh', 'RAm', 'RAs', 'DE-', 'DEd', 'DEm', 'DEs',
          'Type', 'CCut', 'vLSR', 'Near', 'Far', 'Dis', 'Rgc', 'Lbol', 'IRAS']
UNITS = ['---', 'h', 'min', 's', '---', 'deg', 'arcmin', 'arcsec',
         '---', '---', 'km/s', 'kpc', 'kpc', 'kpc', 'kpc', 'solLum', '---']


def parse_native(path, source_metadata):
    """Independently slice every original byte field and compare with Astropy.

    Empty numeric fields alone become null. Native negative/zero values and the
    documented literal IRAS 'NULL' stay intact. Full records preserve padding.
    """
    content = Path(path).read_bytes().decode('ascii')
    lines = content.splitlines()
    definitions = []
    pattern = re.compile(r'^\s*(\d+)-\s*(\d+)\s+([AIFE]\d+(?:\.\d+)?)\s+(\S+)\s+(\S+)\s+(.*)')
    for line in lines:
        match = pattern.match(line)
        if match:
            start, end, kind, unit, name, description = match.groups()
            definitions.append({'start_byte': int(start), 'end_byte': int(end),
                                'native_format': kind, 'native_unit': unit,
                                'name': name, 'description': description})
    if [f['name'] for f in definitions] != FIELDS or [f['native_unit'] for f in definitions] != UNITS:
        raise ValueError('Changed native field inventory or units')
    boundary = max(i for i, line in enumerate(lines) if len(line) > 20 and set(line) == {'-'})
    body = [(i + 1, line) for i, line in enumerate(lines) if i > boundary and line.strip()]
    original = Table.read(path, format='ascii.cds')
    if original.colnames != FIELDS or len(original) != len(body):
        raise ValueError('Independent native record count/fields disagree')
    covered = {i for f in definitions for i in range(f['start_byte'] - 1, f['end_byte'])}
    for row_index, (_, line) in enumerate(body):
        if len(line) < definitions[-1]['end_byte'] or any(c != ' ' for i, c in enumerate(line) if i not in covered):
            raise ValueError('Truncated record or unexpected data outside defined fields')
        for field in definitions:
            cell = line[field['start_byte'] - 1:field['end_byte']].strip()
            kind = field['native_format'][0]
            value = None if not cell else cell if kind == 'A' else int(cell) if kind == 'I' else float(cell)
            actual = original[field['name']][row_index]
            actual = None if np.ma.is_masked(actual) else actual.item() if hasattr(actual, 'item') else actual
            if value != actual:
                raise ValueError(f'Independent native decode differs at row {row_index}, field {field["name"]}')
    arrays = [array_native(original[name]) for name in FIELDS]
    fields = [pa.field(f['name'], array.type, metadata={
        'native_field_json': json.dumps(f, sort_keys=True),
        'native_unit': f['native_unit'], 'native_format': f['native_format'],
        'astropy_unit': str(original[f['name']].unit)}) for f, array in zip(definitions, arrays)]
    fields += [pa.field('native_line_number', pa.int32()), pa.field('raw_record', pa.string())]
    arrays += [pa.array([n for n, _ in body], type=pa.int32()), pa.array([line for _, line in body])]
    schema = pa.schema(fields, metadata={
        'publication_doi': '10.1088/0067-0049/208/1/11', 'dataset_doi': '10.26131/IRSA582',
        'native_header': '\n'.join(lines[:boundary + 1]),
        'source_metadata_json': json.dumps(source_metadata, sort_keys=True),
        'coordinate_label': 'Native J2000 label; no observing epoch supplied or proper-motion propagation performed.',
        'distance': 'Near/Far are alternatives, not posterior quantiles. Dis is native adopted kpc; missing/nonpositive values remain native and cannot supply positions.',
        'uncertainties': 'No individual distance error or method field in this table. Unknown is never replaced by a global typical error.',
        'classification': 'Mixed stellar/nebular/ambiguous source classifications, not all individual confirmed young stars.',
        'CCut': 'Native flag/description retained without interpreting pass/fail polarity or applying a cut.'})
    return pa.Table.from_arrays(arrays, schema=schema)


def sky_measurements(native, catalogue_id):
    """Convert sexagesimal units only; do not assume J2000 equals Gaia ICRS."""
    names = native['Name'].to_pylist()
    if len(set(names)) != len(names) or not all(n is not None and NAME.fullmatch(n) for n in names):
        raise ValueError('Missing, duplicate or invalid native RMS identities')
    if not set(native['CCut'].to_pylist()) <= {'Y', 'N'}:
        raise ValueError('Changed native colour flag domain')
    result = []
    for row in native.to_pylist():
        hour, minute, second = [row[c] for c in ['RAh', 'RAm', 'RAs']]
        degree, arcminute, arcsecond = [row[c] for c in ['DEd', 'DEm', 'DEs']]
        if any(v is None or not np.isfinite(v) for v in [hour, minute, second, degree, arcminute, arcsecond]):
            raise ValueError('Missing or non-finite native angle components')
        if not (0 <= hour < 24 and 0 <= minute < 60 and 0 <= second < 60 and
                0 <= degree <= 90 and 0 <= arcminute < 60 and 0 <= arcsecond < 60 and row['DE-'] in ['+', '-']):
            raise ValueError('Invalid native sexagesimal direction')
        if degree == 90 and (arcminute != 0 or arcsecond != 0):
            raise ValueError('Declination exceeds the pole')
        ra = (hour + minute / 60 + second / 3600) * 15
        dec = (degree + arcminute / 60 + arcsecond / 3600) * (-1 if row['DE-'] == '-' else 1)
        # A separate parser checks the arithmetic, including negative zero degrees.
        reference_ra = Angle(f'{hour}h{minute}m{second}s').degree
        reference_dec = Angle(f"{row['DE-']}{degree}d{arcminute}m{arcsecond}s").degree
        if not np.allclose([ra, dec], [reference_ra, reference_dec], atol=1e-10, rtol=0):
            raise ValueError('Independent sexagesimal unit conversion disagrees')
        result.append({'catalogue_id': catalogue_id, 'native_object_id': row['Name'],
                       'ra_j2000_deg': ra, 'dec_j2000_deg': dec})
    schema = pa.schema([
        pa.field('catalogue_id', pa.string()), pa.field('native_object_id', pa.string()),
        pa.field('ra_j2000_deg', pa.float64(), metadata={'unit': 'deg'}),
        pa.field('dec_j2000_deg', pa.float64(), metadata={'unit': 'deg'})], metadata={
            'conversion': 'Sexagesimal arithmetic only, independently checked with Astropy Angle.',
            'reference_frame': 'Native J2000 label, no ICRS/FK5 equivalence or observing epoch assumed.',
            'no_XYZ_or_epoch_propagation': 'true'})
    return pa.Table.from_pylist(result, schema=schema)


def create_registry_views(db, native_path, sky_path, catalogue_id):
    from starmaps.galactic_acquisition import literal
    db.execute(f'CREATE VIEW native_rms AS SELECT * FROM read_parquet({literal(native_path)})')
    db.execute(f'CREATE VIEW sky_measurements AS SELECT * FROM read_parquet({literal(sky_path)})')
    db.execute(f"""CREATE VIEW catalogue_objects AS SELECT {literal(catalogue_id)} catalogue_id,
        Name native_object_id, Type native_source_type, CCut native_colour_flag,
        TRUE distance_uncertainty_unknown FROM native_rms""")
    db.execute(f"""CREATE VIEW distance_measurements AS SELECT {literal(catalogue_id)} catalogue_id, Name native_object_id,
        Dis native_adopted_distance_kpc, Near native_near_kpc, Far native_far_kpc,
        CASE WHEN Dis IS NULL THEN 'native_distance_missing'
             WHEN NOT isfinite(Dis) OR Dis<=0 THEN 'native_distance_nonpositive_or_invalid'
             ELSE 'native_positive_distance_uncertainty_unknown' END distance_status,
        CASE WHEN isfinite(Dis) AND Dis>0 THEN Dis ELSE NULL END positive_distance_kpc,
        CAST(NULL AS DOUBLE) individual_distance_error_kpc,
        'not_reported_per_source' distance_method FROM native_rms""")
    # There is deliberately no positional inference from Near/Far, encoded names,
    # region sizes or a cluster/region mean. The native snapshot has no XYZ.
