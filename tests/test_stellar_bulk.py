"""Lossless native HDF5 scalar/vector/covariance handling and archive I/O checks."""
from pathlib import Path
import hashlib
import json
import sys
import tempfile
import unittest
from unittest.mock import patch

import h5py
import numpy as np
import pyarrow.parquet as pq
import duckdb

from starmaps.stellar_bulk import describe_hdf, convert_hdf, restore_array

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import download_stellar_bulk as worker
from download_stellar_bulk import verify_checksum
import run_catalogue_acquisition as supervisor


def worker_checksum(path, checksum):
    return verify_checksum(path, checksum, guard_fn=lambda: None)


class StellarBulkTests(unittest.TestCase):
    def test_interrupted_transfer_resumes_exact_bytes_and_requires_publisher_checksum(self):
        content = b'published-native-catalogue-bytes'
        job = {'family': 'test', 'name': 'native.h5', 'key': 'test-native',
               'role': 'parameters', 'url': 'https://example.invalid/native.h5',
               'bytes': len(content), 'checksum': 'md5:' + hashlib.md5(content).hexdigest()}

        class Response:
            status_code = 206
            def __init__(self, offset, truncated=False):
                self.offset, self.truncated = offset, truncated
                self.headers = {'Content-Range': f'bytes {offset}-{len(content)-1}/{len(content)}',
                                'Content-Length': str(len(content)-offset)}
            def __enter__(self):
                return self
            def __exit__(self, *args):
                pass
            def raise_for_status(self):
                pass
            def iter_content(self, size):
                yield content[self.offset:7] if self.truncated else content[self.offset:]

        with tempfile.TemporaryDirectory(dir=ROOT / 'datasets/stellar-bulk', prefix='test-') as directory:
            store = Path(directory)
            (store / 'test').mkdir()
            (store / 'transfers').mkdir()
            with patch.object(worker, 'STORE', store), patch.object(worker, 'WORK', store), patch.object(worker, 'ready', lambda: None):
                # The incomplete response is retained, never published or counted.
                with patch.object(worker.requests, 'get', return_value=Response(0, truncated=True)):
                    with self.assertRaisesRegex(OSError, 'Truncated'):
                        worker.download(job)
                self.assertEqual((store / 'test/native.h5.part').read_bytes(), content[:7])
                self.assertFalse((store / 'test/native.h5').exists())
                with patch.object(worker.requests, 'get', return_value=Response(7)) as request, patch.object(worker, 'verify_checksum', side_effect=lambda p,c: worker_checksum(p,c)):
                    target, receipt = worker.download(job)
                self.assertEqual(request.call_args.kwargs['headers']['Range'], 'bytes=7-')
                self.assertEqual(target.read_bytes(), content)
                self.assertEqual(receipt['sha256'], hashlib.sha256(content).hexdigest())
                self.assertTrue(receipt['publisher_checksum_verified'])
                with self.assertRaisesRegex(ValueError, 'publisher MD5'):
                    worker_checksum(target, 'md5:' + '0'*32)

    def test_changed_partial_source_and_changed_reviewed_plan_block_network_and_launch(self):
        with tempfile.TemporaryDirectory(dir=ROOT / 'datasets/stellar-bulk', prefix='test-') as directory:
            root = Path(directory)
            work = root / 'datasets/reviewed'
            work.mkdir(parents=True)
            (root / 'transfers').mkdir()
            partial = root / 'native.h5.part'
            partial.write_bytes(b'old')
            (root / 'native.h5.part.source.json').write_text(json.dumps({'url': 'old', 'bytes': 3, 'checksum': 'old'}))
            with patch.object(worker, 'STORE', root), patch.object(worker, 'WORK', root), patch.object(worker.requests, 'get') as request:
                with self.assertRaisesRegex(ValueError, 'immutable source'):
                    worker.download({'family': '', 'name': 'native.h5', 'key': 'test', 'url': 'changed', 'bytes': 8, 'checksum': 'changed'})
                request.assert_not_called()
            plan = work / 'plan.json'
            plan.write_text('{"selection":"all native rows"}')
            queue = root / 'queue.json'
            queue.write_text(json.dumps({'jobs': [{'id': 'reviewed', 'script': 'download_stellar_bulk.py',
                'work': 'datasets/reviewed', 'plan_sha256': supervisor.file_sha256(plan)}]}))
            with patch.object(supervisor, 'ROOT', root), patch.object(supervisor, 'QUEUE', queue):
                self.assertEqual(supervisor.load_jobs()[0]['id'], 'reviewed')
                plan.write_text('{"selection":"unreviewed different scope"}')
                with self.assertRaisesRegex(ValueError, 'plan changed'):
                    supervisor.load_jobs()

    def test_exact_native_ids_half_precision_nans_vectors_attrs_and_queryable_data(self):
        with tempfile.TemporaryDirectory(dir=ROOT / 'datasets/stellar-bulk', prefix='test-') as directory:
            path = Path(directory) / 'native.h5'
            with h5py.File(path, 'w') as f:
                f.attrs['source_note'] = 'Native model estimates, not posterior quantiles'
                f['gdr3_source_id'] = np.array([2**60+17, 2**60+19, 2**60+23], dtype=np.int64)
                f['quality_flags'] = np.array([0, 8, 63], dtype=np.uint8)
                f['confidence'] = np.array([.5, np.nan, 1.], dtype=np.float16)
                f['stellar_params_est'] = np.array([[5., 0., 4., .1, 1.], [6., -.3, 3., .2, .5], [7., .4, 2., np.nan, -1.]], dtype=np.float32)
                f['stellar_params_est'].attrs['units'] = 'kK,dex,dex,mag,mas'
            metadata = describe_hdf(path)
            target = Path(directory) / 'native.parquet'
            result = convert_hdf(path, target, metadata, {'catalogue_id': 'test-native-release'}, lambda: None, batch_rows=2)
            self.assertEqual(result['rows'], 3)
            self.assertTrue(result['native_ids_strictly_increasing'])
            table = pq.read_table(target)
            self.assertEqual(table['gdr3_source_id'].to_pylist(), [2**60+17, 2**60+19, 2**60+23])
            self.assertEqual(str(table['confidence'].type), 'halffloat')
            self.assertEqual(table['confidence'].null_count, 0)  # Native NaN is not a fabricated null mask.
            self.assertTrue(np.isnan(table['confidence'].to_numpy()[1]))
            self.assertEqual(table['quality_flags'].to_pylist(), [0, 8, 63])
            self.assertNotIn('distance', table.column_names)
            with duckdb.connect() as db:
                self.assertEqual(db.execute('SELECT count(*) FROM read_parquet(?)', [str(target)]).fetchone()[0], 3)
                self.assertEqual(db.execute('SELECT gdr3_source_id FROM read_parquet(?) ORDER BY gdr3_source_id LIMIT 1', [str(target)]).fetchone()[0], 2**60+17)

    def test_covariance_only_products_never_acquire_fabricated_source_ids(self):
        with tempfile.TemporaryDirectory(dir=ROOT / 'datasets/stellar-bulk', prefix='test-') as directory:
            path = Path(directory) / 'cov.h5'
            values = np.arange(45, dtype=np.float32).reshape(3, 15)
            with h5py.File(path, 'w') as f:
                f['stellar_params_cov_triu'] = values
            target = Path(directory) / 'cov.parquet'
            result = convert_hdf(path, target, describe_hdf(path), {}, lambda: None, batch_rows=2)
            self.assertIsNone(result['minimum_native_gaia_dr3_id'])
            table = pq.read_table(target)
            self.assertNotIn('gdr3_source_id', table.column_names)
            restored = restore_array(table['stellar_params_cov_triu'], values.shape, values.dtype)
            np.testing.assert_array_equal(restored, values)

    def test_misaligned_native_dataset_row_counts_block_publication(self):
        with tempfile.TemporaryDirectory(dir=ROOT / 'datasets/stellar-bulk', prefix='test-') as directory:
            path = Path(directory) / 'bad.h5'
            with h5py.File(path, 'w') as f:
                f['gdr3_source_id'] = np.array([1, 2], dtype=np.int64)
                f['stellar_params_err'] = np.ones((3, 5), dtype=np.float32)
            with self.assertRaisesRegex(ValueError, 'different row counts'):
                convert_hdf(path, Path(directory) / 'bad.parquet', describe_hdf(path), {}, lambda: None)


if __name__ == '__main__':
    unittest.main()
