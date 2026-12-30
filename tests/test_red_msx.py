"""Native completeness, unit fidelity and explicit missing-distance semantics."""
import json
from pathlib import Path
import tempfile
import unittest

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from starmaps.red_msx import parse_native, sky_measurements, create_registry_views
from starmaps.starhorse_download import native_equal

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / 'datasets/red-msx'
RAW = WORK / 'raw/apjs482377t1_mrt.txt'


class RedMsxTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.native = parse_native(RAW, {'source': 'pinned real MRT fixture'})

    def temporary(self):
        return tempfile.TemporaryDirectory(dir=WORK, prefix='test-')

    def test_complete_native_catalogue_has_component_identities_and_all_fields(self):
        self.assertEqual(len(self.native), 2798)
        self.assertEqual(self.native.num_columns, 19)
        self.assertEqual(len(set(self.native['Name'].to_pylist())), 2798)
        names = self.native['Name'].to_pylist()
        self.assertIn('G010.3208-00.1570A', names)
        self.assertIn('G010.3208-00.1570B', names)
        self.assertEqual(self.native['Dis'].null_count, 912)
        self.assertEqual(self.native['Dis'].to_pylist().count(-1.), 11)
        self.assertEqual(self.native['Dis'].to_pylist().count(0.), 1)
        self.assertNotIn('GaiaDR3', self.native.column_names)

    def test_native_values_units_nulls_and_literal_NULL_survive_readback(self):
        field = self.native.schema.field('Dis')
        self.assertEqual(field.metadata[b'native_unit'], b'kpc')
        self.assertEqual(json.loads(field.metadata[b'native_field_json'])['native_format'], 'F4.1')
        self.assertEqual(self.native['IRAS'][0].as_py(), 'NULL')
        self.assertTrue(self.native['Dis'][0].is_valid is False)
        with self.temporary() as directory:
            path = Path(directory) / 'native.parquet'
            pq.write_table(self.native, path)
            self.assertTrue(native_equal(self.native, pq.read_table(path)))
        original_lines = RAW.read_text().splitlines()
        first = self.native['native_line_number'][0].as_py()
        self.assertEqual(self.native['raw_record'][0].as_py(), original_lines[first - 1])

    def test_changed_units_or_record_tail_block_import(self):
        text = RAW.read_text()
        with self.temporary() as directory:
            path = Path(directory) / 'bad.txt'
            path.write_text(text.replace('kpc      Dis', 'pc       Dis', 1))
            with self.assertRaisesRegex(ValueError, 'units'):
                parse_native(path, {})
            lines = text.splitlines()
            index = self.native['native_line_number'][0].as_py() - 1
            lines[index] += 'unexpected'
            path.write_text('\n'.join(lines) + '\n')
            with self.assertRaisesRegex(ValueError, 'outside defined fields'):
                parse_native(path, {})

    def test_negative_zero_declination_and_component_coordinates(self):
        table = self.native.slice(5, 2)
        result = sky_measurements(table, 'test-release')
        self.assertEqual(len(result), 2)
        self.assertNotEqual(result['ra_j2000_deg'][0].as_py(), result['ra_j2000_deg'][1].as_py())
        for column, values in [('DEd', [0, 0]), ('DEm', [1, 0]), ('DEs', [0., 0.])]:
            table = table.set_column(table.column_names.index(column), table.schema.field(column), pa.array(values, type=table[column].type))
        result = sky_measurements(table, 'test-release')
        self.assertAlmostEqual(result['dec_j2000_deg'][0].as_py(), -1 / 60)
        self.assertNotIn('x', result.column_names)
        repeated = pa.concat_tables([table.slice(0, 1), table.slice(0, 1)])
        with self.assertRaisesRegex(ValueError, 'identities'):
            sky_measurements(repeated, 'test-release')

    def test_missing_and_nonpositive_distances_never_use_near_far_or_fake_errors(self):
        table = self.native.slice(0, 4)
        table = table.set_column(table.column_names.index('Dis'), table.schema.field('Dis'), pa.array([None, 7.2, 0., -1.]))
        table = table.set_column(table.column_names.index('Near'), table.schema.field('Near'), pa.array([2., 2., 2., 2.]))
        sky = sky_measurements(table, 'test-release')
        with self.temporary() as directory:
            native_path = Path(directory) / 'native.parquet'
            sky_path = Path(directory) / 'sky.parquet'
            pq.write_table(table, native_path)
            pq.write_table(sky, sky_path)
            with duckdb.connect() as db:
                create_registry_views(db, native_path, sky_path, 'test-release')
                self.assertEqual(db.execute('SELECT count(*) FROM catalogue_objects').fetchone()[0], 4)
                rows = db.execute('SELECT native_adopted_distance_kpc,positive_distance_kpc,individual_distance_error_kpc,distance_method FROM distance_measurements ORDER BY native_object_id').fetchall()
                self.assertEqual(rows, [(None, None, None, 'not_reported_per_source'), (7.2, 7.2, None, 'not_reported_per_source'), (0., None, None, 'not_reported_per_source'), (-1., None, None, 'not_reported_per_source')])


if __name__ == '__main__':
    unittest.main()
