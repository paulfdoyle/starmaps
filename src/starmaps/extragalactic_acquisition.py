"""Lossless native catalogue ingestion; no inferred positions or crossmatches."""
import csv
import gzip
import hashlib
import io
import json
from pathlib import Path
import re

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from astropy.io import fits
from astropy.table import Table

from starmaps.galactic_acquisition import array_native
from starmaps.starhorse_download import native_equal


def parse_tdat(data, expected_table, expected_rows):
    with gzip.GzipFile(fileobj=io.BytesIO(data)) as stream:
        text = stream.read(8 * 2**20 + 1).decode('utf-8')
    if len(text) > 8 * 2**20 or text.count('<DATA>\n') != 1:
        raise ValueError('Unusable TDAT boundary/size')
    header, body = text.split('<DATA>\n')
    if body.count('<END>') != 1 or body.split('<END>')[1].strip():
        raise ValueError('Truncated TDAT end marker')
    if not re.search(r'^table_name = ' + re.escape(expected_table) + r'$', header, re.M):
        raise ValueError('Wrong native TDAT catalogue')
    count = re.search(r'^#\s+TOTAL ROWS:\s+(\d+)', header, re.M)
    order = re.search(r'^line\[1\] = (.+)$', header, re.M)
    if count is None or int(count[1]) != expected_rows or order is None:
        raise ValueError('Changed native TDAT inventory')
    names = order[1].split()
    rows = []
    for line in body.split('<END>')[0].splitlines():
        if not line.strip():
            continue
        if not line.endswith('|') or len(line[:-1].split('|')) != len(names):
            raise ValueError('Truncated native TDAT row')
        rows.append(line[:-1].split('|'))
    if len(rows) != expected_rows:
        raise ValueError('Incomplete native TDAT rows')
    definitions = {}
    for line in header.splitlines():
        if line.startswith('field['):
            m = re.fullmatch(r'field\[(\w+)\] = (\S+)\s+\[([^]]*)\]\s*(.*?)\s*// (.*)', line)
            if m is None or m[1] in definitions:
                raise ValueError('Changed TDAT field declaration')
            definitions[m[1]] = dict(declaration=m[2], ucd=m[3], flags=m[4], description=m[5])
    if set(definitions) != set(names) or len(set(names)) != len(names):
        raise ValueError('Native TDAT schema mismatch')
    arrays, fields = [], []
    for i, name in enumerate(names):
        spec = definitions[name]
        kind = re.match(r'^(char|float|int)(\d+)', spec['declaration'])
        if kind is None:
            raise ValueError('Unreviewed native TDAT type')
        tokens = [r[i] for r in rows]
        mask = [not s.strip() for s in tokens]
        if kind[1] == 'char':
            array = pa.array(tokens, mask=mask)
        else:
            dtype = np.dtype(('f' if kind[1] == 'float' else 'i') + kind[2])
            values = np.array([s.strip() or '0' for s in tokens], dtype=dtype)
            array = pa.array(values, mask=np.asarray(mask, dtype=bool))
        unit = spec['declaration'].split('_', 1)[1] if '_' in spec['declaration'] else None
        spec['native_unit'] = unit
        arrays.append(array)
        fields.append(pa.field(name, array.type, metadata={'native_field_json': json.dumps(spec)}))
    return pa.Table.from_arrays(arrays, schema=pa.schema(fields, metadata={
        'native_TDAT_header': header, 'native_table': expected_table,
        'source_metadata_policy': 'Complete header retained, including repeated bibcodes/row types. Missing native unit declarations remain missing.',
        'distance_policy': 'No distance is supplied by Messier TDAT. No position/error/identity is invented.'}))


def write_exact(table, target):
    temporary = Path(target).with_suffix('.parquet.part')
    pq.write_table(table, temporary, compression='zstd')
    if not native_equal(table, pq.read_table(temporary)):
        raise ValueError('Native values/types/masks/metadata changed on read-back')
    temporary.replace(target)


def convert_csv(source, target, job, guard):
    """Retain every source CSV token as text: no dtype or sentinel guessing."""
    schema, writer, count = None, None, 0
    temporary = Path(target).with_suffix('.parquet.part')
    try:
        with Path(source).open(newline='', encoding='utf-8-sig') as stream:
            reader = csv.reader(stream, delimiter=job.get('delimiter', ','))
            names = next(reader)
            if names != job['columns'] or len(set(names)) != len(names):
                raise ValueError('Native CSV column inventory changed')
            block = []
            for row in reader:
                if len(row) != len(names):
                    raise ValueError('Native CSV row width changed')
                block.append(row)
                if len(block) < 32768:
                    continue
                guard()
                table = pa.table({n: [r[i] for r in block] for i, n in enumerate(names)})
                if writer is None:
                    schema = table.schema.with_metadata({'source_context_json': json.dumps(job, sort_keys=True),
                        'native_csv_policy': 'Every lexical field, empty string and sentinel remains unchanged. Numeric values/units are not guessed.'})
                    writer = pq.ParquetWriter(temporary, schema, compression='zstd')
                writer.write_table(table.cast(schema)); count += len(block); block = []
            if block:
                table = pa.table({n: [r[i] for r in block] for i, n in enumerate(names)})
                if writer is None:
                    schema = table.schema.with_metadata({'source_context_json': json.dumps(job, sort_keys=True),
                        'native_csv_policy': 'Every lexical field, empty string and sentinel remains unchanged. Numeric values/units are not guessed.'})
                    writer = pq.ParquetWriter(temporary, schema, compression='zstd')
                writer.write_table(table.cast(schema)); count += len(block)
    finally:
        if writer:
            writer.close()
    if count != job['rows']:
        raise ValueError('Incomplete native CSV record inventory')
    with Path(source).open(newline='', encoding='utf-8-sig') as stream:
        reader = csv.reader(stream, delimiter=job.get('delimiter', ',')); next(reader)
        for batch in pq.ParquetFile(temporary).iter_batches(batch_size=32768):
            guard()
            expected = [next(reader) for _ in range(batch.num_rows)]
            for i, column in enumerate(batch.columns):
                if column.to_pylist() != [r[i] for r in expected]:
                    raise ValueError('Native CSV lexical value changed')
        if next(reader, None) is not None:
            raise ValueError('Native CSV rows lost')
    temporary.replace(target)
    return count


def convert_ned(source, target, job, guard):
    """Preserve all FITS measurements, source headers, widths, units and nulls."""
    with fits.open(source, memmap=True) as hdus:
        if str(hdus[0].header['VERSION']) != job['version']:
            raise ValueError('NED release changed')
        primary = hdus[0].header.tostring(sep='\n', padding=False)
        header = hdus[1].header
        if header['NAXIS2'] != job['rows'] or header['TFIELDS'] != job['fields']:
            raise ValueError('NED native FITS inventory changed')
        if header.tostring(sep='\n', padding=False) != job['native_table_header']:
            raise ValueError('NED native FITS field/header metadata changed')
        # Inspect native logical bytes independently: undefined values must not
        # silently become False in the FITS boolean decoder.
        offsets = [hdus[1].data.dtype.fields[c.name][1] for c in hdus[1].columns if c.format == 'L']
        raw = np.memmap(source, mode='r', dtype=np.uint8, offset=hdus[1]._data_offset,
                        shape=(header['NAXIS2'], header['NAXIS1']))
        for start in range(0, job['rows'], 65536):
            guard()
            for offset in offsets:
                if not np.isin(raw[start:start+65536, offset], [ord('T'), ord('F')]).all():
                    raise ValueError('Unreviewed undefined native FITS logical values; retain original and review masks')
        del raw
    table = Table.read(source, format='fits', memmap=True)
    writer, schema = None, None
    temporary = Path(target).with_suffix('.parquet.part')
    try:
        for start in range(0, len(table), 32768):
            guard(); chunk = table[start:start+32768]
            arrays = [array_native(chunk[n]) for n in table.colnames]
            if schema is None:
                schema = pa.schema([pa.field(n, a.type, metadata={
                    'native_unit_json': json.dumps(str(table[n].unit) if table[n].unit is not None else None),
                    'native_description': table[n].description or ''}) for n, a in zip(table.colnames, arrays)],
                    metadata={'native_primary_header': primary, 'native_table_header': job['native_table_header'],
                              'source_context_json': json.dumps(job, sort_keys=True)})
                writer = pq.ParquetWriter(temporary, schema, compression='zstd')
            writer.write_table(pa.Table.from_arrays(arrays, schema=schema))
    finally:
        if writer:
            writer.close()
    parquet = pq.ParquetFile(temporary)
    if parquet.metadata.num_rows != job['rows'] or not parquet.schema_arrow.equals(schema, check_metadata=True):
        raise ValueError('NED schema or row loss')
    for i, batch in enumerate(parquet.iter_batches(batch_size=32768)):
        guard(); chunk = table[i*32768:i*32768+batch.num_rows]
        original = pa.Table.from_arrays([array_native(chunk[n]) for n in table.colnames], schema=schema)
        if not native_equal(original, pa.Table.from_batches([batch])):
            raise ValueError('NED native values/types/masks/units/metadata changed')
    temporary.replace(target)
    return len(table)


def verify_git_blob(path, expected):
    content = Path(path).read_bytes()
    actual = hashlib.sha1(f'blob {len(content)}\0'.encode() + content).hexdigest()
    if actual != expected:
        raise ValueError('Published Git blob identity differs')
