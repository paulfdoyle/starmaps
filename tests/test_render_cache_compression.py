import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

import pyarrow as pa
import pyarrow.ipc as ipc

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import compress_galaxy_render_cache as migration


class CompressionTests(unittest.TestCase):
    def test_lossless_generation_atomic_activation_and_original_preservation(self):
        with tempfile.TemporaryDirectory(dir=ROOT / 'datasets', prefix='compression-test-') as temp:
            root = Path(temp)
            original = root / 'original.arrow'
            batch = pa.record_batch([pa.array([1., None, float('nan'), -0.]),
                                     pa.array(['NGC1', None, 'Étoile', '星'])], names=['value', 'name'])
            batch = batch.replace_schema_metadata({'native_source': 'test'})
            with ipc.new_file(original, batch.schema) as writer:
                writer.write_batch(batch)
            digest = migration.publisher.file_sha256(original)
            active = root / 'index.json'
            active.write_text(json.dumps({'format': 'starmaps.galaxy-render-index.v1', 'collections': [
                {'source': 'test', 'records': 4, 'parts': [{'path': str(original),
                 'sha256': digest, 'bytes': original.stat().st_size, 'rows': 4,
                 'source_parquet_sha256': 'fixture'}]}]}))
            before = active.read_bytes()
            report = migration.prepare(active, root / 'zstd')
            self.assertEqual(active.read_bytes(), before)
            prepared = Path(report['prepared_index'])
            proof = root / 'rust-report.json'
            proof.write_text(json.dumps({'equivalent_counts_indices_and_gpu_bytes': True,
                'prepared_index_sha256': 'wrong'}))
            with self.assertRaises(ValueError):
                migration.activate(active, prepared, proof)
            self.assertEqual(active.read_bytes(), before)
            proof.write_text(json.dumps({'equivalent_counts_indices_and_gpu_bytes': True,
                'prepared_index_sha256': hashlib.sha256(prepared.read_bytes()).hexdigest()}))
            part = json.loads(prepared.read_text())['collections'][0]['parts'][0]
            target = Path(part['path'])
            correct = target.read_bytes()
            target.write_bytes(correct + b'corrupt')
            with self.assertRaises(ValueError):
                migration.activate(active, prepared, proof)
            self.assertEqual(active.read_bytes(), before)
            target.write_bytes(correct)
            activated = migration.activate(active, prepared, proof)
            self.assertTrue(activated['activated'])
            self.assertEqual(migration.publisher.file_sha256(original), digest)
            self.assertTrue(Path(activated['rollback_index']).exists())
            part = json.loads(active.read_text())['collections'][0]['parts'][0]
            restored = ipc.open_file(part['path']).get_batch(0)
            self.assertEqual(migration.batch_hash(batch), migration.batch_hash(restored))


if __name__ == '__main__':
    unittest.main()
