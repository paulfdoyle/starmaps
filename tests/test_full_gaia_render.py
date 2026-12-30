"""Synthetic unit inputs only; no fixture coordinates enter scientific maps."""
from pathlib import Path
import sys
import unittest

import numpy as np
import pyarrow as pa

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from render_full_gaia import eligible_rows


def tables():
    base = 2**60
    source = {'source_id': list(range(base+1, base+10)),
              'ra': [10.]*9, 'dec': [0.]*9, 'ref_epoch': [2017.5]*9,
              'distance_gspphot': [1000.]*9,
              'classprob_dsc_combmod_star': [.95]*9}
    source['classprob_dsc_combmod_star'][0] = .89
    source['classprob_dsc_combmod_star'][7] = None
    source['distance_gspphot'][2] = None
    source['distance_gspphot'][3] = float('nan')
    source['ra'][3] = source['ra'][4] = float('nan')
    source['distance_gspphot'][8] = 50000.  # No inherited 30-kpc viewer cut.
    indices = [i for i in range(9) if i != 1]
    ap = {'source_id': [source['source_id'][i] for i in indices]+[base+12],
          'distance_gspphot': [source['distance_gspphot'][i] for i in indices]+[1000.],
          'distance_gspphot_lower': [900.]*9,
          'distance_gspphot_upper': [60000.]*9}
    ap['distance_gspphot_lower'][indices.index(4)] = 2000.
    ap['distance_gspphot_lower'][indices.index(5)] = 2000.
    return source, ap


class FullGaiaEligibilityTests(unittest.TestCase):
    def test_exact_native_hold_priority_and_no_viewer_radius_cut(self):
        source, ap = tables()
        rows, counts = eligible_rows(pa.table(source), pa.table(ap))
        np.testing.assert_array_equal(rows, [6, 8])
        self.assertEqual(dict(counts), {'source_rows': 9, 'not_star_candidate': 2,
            'ap_rows': 9, 'joined_rows': 8, 'ap_only_rows': 1, 'held_no_ap': 1,
            'held_no_distance': 2, 'held_direction': 1, 'held_interval': 1, 'valid_3d_rows': 2})

    def test_float32_threshold_matches_rust_promotion(self):
        source, ap = tables()
        source['classprob_dsc_combmod_star'] = pa.array(
            [np.float32(.9)]*8+[np.nextafter(np.float32(.9), np.float32(1.))], type=pa.float32())
        rows, counts = eligible_rows(pa.table(source), pa.table(ap))
        np.testing.assert_array_equal(rows, [8])
        self.assertEqual(counts['not_star_candidate'], 8)

    def test_measurement_conflict_and_null_nan_difference_fail(self):
        for field, index, value in [('distance_gspphot', 5, 1001.),
                                    ('distance_gspphot', 1, float('nan'))]:
            with self.subTest(index=index):
                source, ap = tables()
                ap[field][index] = value
                with self.assertRaises(AssertionError):
                    eligible_rows(pa.table(source), pa.table(ap))

    def test_missing_ap_cannot_create_a_3d_position(self):
        source, _ = tables()
        rows, counts = eligible_rows(pa.table(source), None)
        self.assertEqual(len(rows), 0)
        self.assertEqual(counts['held_no_ap'], 7)
        self.assertEqual(counts['not_star_candidate'], 2)


if __name__ == '__main__':
    unittest.main()
