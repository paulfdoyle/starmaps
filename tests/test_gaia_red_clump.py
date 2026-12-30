"""Exact release-aware IDs and catalogue-completeness transport boundaries."""
from pathlib import Path
import sys
import unittest

import numpy as np
from astropy.table import Table
from astropy.io.votable import parse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from download_gaia_red_clump import validate_rows


class RedClumpTests(unittest.TestCase):
    def test_large_native_ids_are_exact_and_unique_with_complete_record_interval(self):
        table = Table({'recno': [2, 1], 'GaiaDR3': np.array([2**60 + 17, 2**60 + 19], dtype=np.int64)})
        validate_rows(table, 1, 2)
        self.assertEqual(int(table['GaiaDR3'][0]), 2**60 + 17)
        table['recno'][0] = 1
        with self.assertRaisesRegex(ValueError, 'interval'):
            validate_rows(table, 1, 2)

    def test_float_or_duplicate_source_ids_never_publish(self):
        table = Table({'recno': [1, 2], 'GaiaDR3': [float(2**60), float(2**60 + 17)]})
        with self.assertRaisesRegex(ValueError, 'int64'):
            validate_rows(table, 1, 2)
        table['GaiaDR3'] = np.array([2**60 + 17, 2**60 + 17], dtype=np.int64)
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            validate_rows(table, 1, 2)

    def test_native_probe_preserves_kpc_error_units_and_distinct_photometry_widths(self):
        source = parse(ROOT / 'datasets/gaia-red-clump/raw/catalog-probe.vot').get_first_table()
        fields = {f.name: f for f in source.fields}
        self.assertEqual(str(fields['distw1'].unit), 'kpc')
        self.assertEqual(str(fields['e_distw1'].unit), 'kpc')
        self.assertEqual(fields['GaiaDR3'].datatype, 'long')
        self.assertEqual(fields['W1mag'].datatype, 'float')
        self.assertEqual(fields['Gmag'].datatype, 'double')
        self.assertNotIn('distance_lower', fields)


if __name__ == '__main__':
    unittest.main()
