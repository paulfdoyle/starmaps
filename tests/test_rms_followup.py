"""Keep spectral/region multiplicity, unknown errors and native units explicit."""
from pathlib import Path
import sys
import tempfile
import unittest

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from astropy.table import Table

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from download_rms_followup import create_registry, verify_locators
from starmaps.starhorse_download import read_asu


class RmsFollowupTests(unittest.TestCase):
    def test_native_record_coverage_rejects_duplicates_and_missing_rows(self):
        table = Table({'recno': [3, 1, 2]})
        verify_locators(table, 3)
        table['recno'][0] = 2
        with self.assertRaisesRegex(ValueError, 'transport'):
            verify_locators(table, 3)

    def test_spectral_multiplicity_regions_and_held_distances_do_not_create_stars(self):
        work = ROOT / 'datasets/rms-followup'
        with tempfile.TemporaryDirectory(dir=work, prefix='test-') as directory:
            tables = {
                'table1': pa.table({'MSX': ['source-A', 'source-A', 'source-B'], 'Trans': ['CO', 'NH3', 'CO']}),
                'table2': pa.table({'Gname': ['complex'], 'N': [999], 'Dist': [8.4], 'Z': [34.], 'logL': [6.67]}),
                'table3': pa.table({'MSX': ['source-A', 'source-B'], 'Dist': pa.array([None, 10.]),
                    'Dnear': [2., 2.], 'Dfar': [10., 10.], 'n_Dist': ['N?', 'F '], 'Z': [0., 34.], 'Rgc': [8.4, 9.]})}
            paths = {}
            for name, table in tables.items():
                paths[name] = Path(directory) / (name + '.parquet')
                pq.write_table(table, paths[name])
            with duckdb.connect() as db:
                create_registry(db, paths)
                self.assertEqual(db.execute('SELECT count(*) FROM catalogue_objects').fetchone()[0], 3)
                self.assertEqual(db.execute('SELECT count(*) FROM spectral_line_measurements').fetchone()[0], 3)
                self.assertEqual(db.execute('SELECT positive_distance_kpc,individual_distance_error_kpc,lower_confidence_flag FROM distance_measurements ORDER BY native_object_id').fetchall(), [(None, None, True), (10., None, False)])
                self.assertEqual(db.execute('SELECT N,Dist,Z,logL FROM complex_measurements').fetchone(), (999, 8.4, 34., 6.67))

    def test_limited_native_probe_is_not_a_complete_export(self):
        path = ROOT / 'datasets/rms-followup/raw/table3-probe.vot'
        with self.assertRaisesRegex(ValueError, 'overflow'):
            read_asu(path, catalogue='J/MNRAS/437/1791/table3', ivoid='ivo://cds.vizier/j/mnras/437/1791')


if __name__ == '__main__':
    unittest.main()
