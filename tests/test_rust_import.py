"""Opt-in full-data rejection tests for the first Rust importer.

Set STARMAPS_NORMALIZED_FIXTURE to a verified normalized candidate and build
the Rust binary first. Inputs are copied before mutation; originals stay intact.
"""

import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
INPUT = os.environ.get('STARMAPS_NORMALIZED_FIXTURE')
BINARY = Path(os.environ.get('STARMAPS_RUST_BINARY', str(ROOT / 'target/debug/starmaps-catalog')))
HAS_ARROW = importlib.util.find_spec('pyarrow') is not None
if HAS_ARROW:
    import pyarrow as pa
    import pyarrow.parquet as pq
    from starmaps.hipparcos_download import file_sha256


@unittest.skipUnless(HAS_ARROW and INPUT and BINARY.is_file(),
                     'Set STARMAPS_NORMALIZED_FIXTURE and build the Rust importer')
class RustImportRejectionTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.input = self.root / 'input'
        shutil.copytree(INPUT, self.input)
        self.output = self.root / 'output'

    def manifest(self):
        return json.loads((self.input / 'manifest.json').read_text())

    def replace_table(self, name, table):
        manifest = self.manifest()
        info = manifest['tables'][name]
        path = self.input / info['file']
        pq.write_table(table, path, compression='snappy')
        info.update(rows=table.num_rows, bytes=path.stat().st_size, sha256=file_sha256(path))
        (self.input / 'manifest.json').write_text(json.dumps(manifest))

    def rejected(self, message):
        result = subprocess.run([str(BINARY.resolve()), 'import', '--input', str(self.input),
                                 '--output', str(self.output)], capture_output=True, text=True, timeout=120)
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn(message, result.stderr)
        self.assertFalse(self.output.exists(), 'A failed import must not publish a cache')
        self.assertFalse(list(self.root.glob('.staging-*')))

    def test_checksum_changes_are_rejected_before_import(self):
        path = self.input / self.manifest()['tables']['sources']['file']
        with path.open('ab') as stream:
            stream.write(b'changed after normalization')
        self.rejected('Checksum/size mismatch: sources')

    def test_wrong_units_are_rejected_even_with_updated_file_checksum(self):
        table = pq.read_table(self.input / 'astrometry.parquet')
        i = table.schema.get_field_index('parallax_mas')
        field = table.schema.field(i)
        metadata = dict(field.metadata)
        metadata[b'unit'] = b'arcsec'
        table = table.set_column(i, field.with_metadata(metadata), table.column(i))
        self.replace_table('astrometry', table)
        self.rejected('Wrong unit for parallax_mas')

    def test_missing_band_is_rejected_after_valid_parquet_rewrite(self):
        table = pq.read_table(self.input / 'photometry.parquet')
        self.replace_table('photometry', table.slice(1))
        self.rejected('Missing source band')

    def test_distance_policy_is_independently_recomputed(self):
        table = pq.read_table(self.input / 'distances.parquet')
        values = table['distance_pc'].to_pylist()
        i = next(i for i, value in enumerate(values) if value is not None)
        values[i] *= 2
        column = table.schema.get_field_index('distance_pc')
        self.replace_table('distances', table.set_column(column, table.schema.field(column),
                                                         pa.array(values, type=pa.float64())))
        self.rejected('Distance policy mismatch')


if __name__ == '__main__':
    unittest.main()
