"""Candidate classifications and fitted moduli must not become invented stars/errors."""
from pathlib import Path
import sys
import tempfile
import unittest

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from download_ps1_rrlyrae import create_registry
from starmaps.starhorse_download import read_asu


class Ps1RrlyraeTests(unittest.TestCase):
    def test_native_multiplicity_negative_moduli_and_rounded_scores_are_retained(self):
        with tempfile.TemporaryDirectory(dir=ROOT / 'datasets/ps1-rrlyrae', prefix='test-') as directory:
            path = Path(directory) / 'candidates.parquet'
            table = pa.table({'RAJ2000': [20., 20., 25.], 'DEJ2000': [1., 1., 2.],
                'Per': [.4, .5, .6], 'DM': [-999., 16., 17.],
                'S3ab': pa.array([.8, .81, .3], type=pa.float32()),
                'S3c': pa.array([.1, .1, .9], type=pa.float32())})
            pq.write_table(table, path)
            with duckdb.connect() as db:
                self.assertEqual(create_registry(db, {'table5': path}), (1, 1, 1))
                self.assertEqual(db.execute('SELECT count(*) FROM catalogue_entries').fetchone()[0], 3)
                self.assertEqual(db.execute('SELECT count(individual_DM_error_mag) FROM catalogue_entries').fetchone()[0], 0)
                self.assertEqual(db.execute('SELECT min(native_distance_modulus_mag) FROM catalogue_entries').fetchone()[0], -999.)
                names = [c[0] for c in db.execute('DESCRIBE catalogue_entries').fetchall()]
                self.assertNotIn('source_id', names)
                self.assertNotIn('distance_pc', names)
                self.assertNotIn('catalogue_objects', [r[0] for r in db.execute('SHOW TABLES').fetchall()])

    def test_inconsistent_all_column_source_response_cannot_count_as_complete(self):
        with self.assertRaises(ValueError):
            read_asu(ROOT / 'datasets/ps1-rrlyrae/raw/table5-probe.vot',
                catalogue='J/AJ/153/204/table5', ivoid='ivo://cds.vizier/j/aj/153/204')


if __name__ == '__main__':
    unittest.main()
