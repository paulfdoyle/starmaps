"""Native published HDF5 measurements, with bounded I/O and exact read-back."""
import io
import json
import math
from pathlib import Path

import h5py
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import requests


def json_native(value):
    if isinstance(value, bytes):
        return {'native_bytes_hex': value.hex()}
    if isinstance(value, np.ndarray):
        return {'native_dtype': value.dtype.str, 'shape': list(value.shape), 'values': json_native(value.tolist())}
    if isinstance(value, np.generic):
        return {'native_dtype': value.dtype.str, 'value': json_native(value.item())}
    if isinstance(value, list):
        return [json_native(v) for v in value]
    if isinstance(value, tuple):
        return [json_native(v) for v in value]
    return value


class RemoteHeader(io.RawIOBase):
    """Read only requested public HDF5 metadata blocks; never count as acquired."""
    def __init__(self, url, size, block=65536):
        self.url, self.size, self.block = url, size, block
        self.position = 0
        self.cache = {}
        self.requests = 0
        self.bytes_received = 0

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.position

    def seek(self, offset, whence=0):
        self.position = offset if whence == 0 else self.position + offset if whence == 1 else self.size + offset
        if self.position < 0:
            raise OSError('Negative native file offset')
        return self.position

    def read(self, size=-1):
        if size < 0 or size > 2**20:
            raise ValueError('Metadata probe attempted an unbounded data read')
        end = min(self.size, self.position + size)
        blocks = []
        while self.position < end:
            start = self.position // self.block * self.block
            stop = min(self.size, start + self.block) - 1
            if start not in self.cache:
                if self.requests >= 40:
                    raise ValueError('Metadata request budget exhausted')
                with requests.get(self.url, headers={'Range': f'bytes={start}-{stop}', 'Accept-Encoding': 'identity'},
                                  stream=True, timeout=(10, 40)) as response:
                    if response.status_code != 206 or response.headers.get('Content-Range') != f'bytes {start}-{stop}/{self.size}':
                        raise ValueError('Exact bounded native range response required')
                    data = response.raw.read(stop - start + 2)
                    if len(data) != stop - start + 1:
                        raise ValueError('Truncated/oversized metadata range')
                self.requests += 1
                self.bytes_received += len(data)
                self.cache[start] = data
            take = min(end, stop + 1) - self.position
            blocks.append(self.cache[start][self.position - start:self.position - start + take])
            self.position += take
        return b''.join(blocks)

    def readinto(self, buffer):
        data = self.read(len(buffer))
        buffer[:len(data)] = data
        return len(data)


def describe_hdf(source):
    with h5py.File(source, 'r') as handle:
        datasets = {}
        groups = {}

        def visitor(name, obj):
            attrs = {k: json_native(v) for k, v in obj.attrs.items()}
            if isinstance(obj, h5py.Dataset):
                datasets[name] = {'shape': list(obj.shape), 'dtype': obj.dtype.str,
                    'attrs': attrs, 'compression': obj.compression, 'compression_opts': obj.compression_opts,
                    'shuffle': obj.shuffle, 'fletcher32': obj.fletcher32,
                    'scaleoffset': obj.scaleoffset, 'fillvalue': json_native(obj.fillvalue),
                    'nbytes': obj.nbytes}
            else:
                groups[name] = attrs
        handle.visititems(visitor)
        return {'datasets': datasets, 'group_attributes': groups,
                'file_attributes': {k: json_native(v) for k, v in handle.attrs.items()}}


def native_array(values):
    """Keep numeric widths and NaNs, with original vector/matrix dimensions."""
    values = np.asarray(values)
    if values.dtype.kind not in 'biuf':
        raise ValueError('Unreviewed native HDF5 data type: ' + str(values.dtype))
    if values.dtype.byteorder not in ['=', '|']:
        values = values.astype(values.dtype.newbyteorder('='))
    array = pa.array(values.reshape(-1), from_pandas=False)
    for width in reversed(values.shape[1:]):
        # Match Parquet's standard nested child name before writing, so even
        # nested schema/metadata comparisons remain exact on read-back.
        array = pa.FixedSizeListArray.from_arrays(array,
            type=pa.list_(pa.field('element', array.type), int(width)))
    return array


def restore_array(column, shape, dtype):
    values = column.combine_chunks() if isinstance(column, pa.ChunkedArray) else column
    while pa.types.is_fixed_size_list(values.type):
        values = values.values
    return np.asarray(values.to_numpy(zero_copy_only=False), dtype=np.dtype(dtype)).reshape(shape)


def convert_hdf(source, target, metadata, source_context, guard, batch_rows=32768):
    """Every dataset is read in bounded slices and compared to Parquet read-back.

    Masks are not invented: HDF5 NaNs and fill/sentinel values remain values.
    Native HDF5 files and every attribute/dtype/dimension remain authoritative.
    """
    descriptions = metadata['datasets']
    names = list(descriptions)
    if not names or any(len(d['shape']) == 0 for d in descriptions.values()):
        raise ValueError('Unreviewed scalar/empty HDF5 catalogue layout')
    counts = {d['shape'][0] for d in descriptions.values()}
    if len(counts) != 1 or 0 in counts:
        raise ValueError('Native HDF5 catalogue datasets have different row counts')
    rows = counts.pop()
    temporary = Path(target).with_suffix('.parquet.part')
    writer = None
    schema = None
    ids_ordered = True
    previous_id = None
    minimum_id = None
    maximum_id = None
    try:
        with h5py.File(source, 'r') as handle:
            for offset in range(0, rows, batch_rows):
                guard()
                stop = min(rows, offset + batch_rows)
                raw = [handle[n][offset:stop] for n in names]
                arrays = [native_array(v) for v in raw]
                if schema is None:
                    fields = [pa.field(n, a.type, metadata={'native_hdf5_dataset_json': json.dumps(descriptions[n], sort_keys=True),
                        'native_unit_attributes_only': 'Missing native unit attributes remain missing; publisher README component units are preserved separately.'})
                        for n, a in zip(names, arrays)]
                    schema = pa.schema(fields, metadata={
                        'source_context_json': json.dumps(source_context, sort_keys=True),
                        'native_hdf5_metadata_json': json.dumps(metadata, sort_keys=True),
                        'NaN_and_fill_values': 'Native values preserved without inventing null masks or uncertainty intervals.',
                        'row_identity': 'Parameter source IDs are exact native Gaia DR3 IDs. Covariance-only files have no IDs and remain separate native row-order products; no guessed stellar association.'})
                    writer = pq.ParquetWriter(temporary, schema, compression='zstd', version='2.6')
                if 'gdr3_source_id' in handle:
                    ids = np.asarray(raw[names.index('gdr3_source_id')])
                    if ids.dtype.kind not in 'iu' or ids.dtype.itemsize != 8 or np.any(ids <= 0):
                        raise ValueError('Exact positive native Gaia DR3 int64/uint64 source IDs required')
                    if previous_id is not None and int(ids[0]) <= previous_id:
                        ids_ordered = False
                    if np.any(ids[1:] <= ids[:-1]):
                        ids_ordered = False
                    previous_id = int(ids[-1])
                    lo, hi = int(ids.min()), int(ids.max())
                    minimum_id = lo if minimum_id is None else min(minimum_id, lo)
                    maximum_id = hi if maximum_id is None else max(maximum_id, hi)
                writer.write_table(pa.Table.from_arrays(arrays, schema=schema))
    finally:
        if writer:
            writer.close()
    parquet = pq.ParquetFile(temporary)
    if parquet.metadata.num_rows != rows or not parquet.schema_arrow.equals(schema, check_metadata=True):
        raise ValueError('HDF5/Parquet row count or schema metadata changed')
    with h5py.File(source, 'r') as handle:
        offset = 0
        for batch in parquet.iter_batches(batch_size=batch_rows):
            guard()
            for name in names:
                original = handle[name][offset:offset + batch.num_rows]
                restored = restore_array(batch.column(batch.schema.get_field_index(name)), original.shape, original.dtype)
                if restored.dtype != original.dtype or not np.array_equal(original, restored, equal_nan=True):
                    raise ValueError('Native HDF5 values/dtypes/dimensions changed on read-back: ' + name)
            offset += batch.num_rows
    temporary.replace(target)
    return {'rows': rows, 'datasets': names, 'all_values_types_dimensions_metadata_roundtrip_exact': True,
            'native_ids_strictly_increasing': ids_ordered if minimum_id is not None else None,
            'minimum_native_gaia_dr3_id': minimum_id, 'maximum_native_gaia_dr3_id': maximum_id}
