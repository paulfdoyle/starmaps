"""Numerical checks for the full archive diagnostic (synthetic test coordinates only)."""
import importlib.util
from pathlib import Path
import unittest

import numpy as np

spec = importlib.util.spec_from_file_location('feasibility', Path(__file__).resolve().parents[1]/'scripts/audit_gaia_galaxy_feasibility.py')
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


class FullMapTests(unittest.TestCase):
    def test_exact_int64_join_with_gaps_and_large_ids(self):
        base = 2**60
        source = np.array([base+1, base+2, base+4, base+8], dtype=np.int64)
        ap = np.array([base, base+2, base+3, base+4], dtype=np.int64)
        s, a = audit.matched_indices(source, ap)
        np.testing.assert_array_equal(s, [1, 2])
        np.testing.assert_array_equal(a, [1, 3])
        np.testing.assert_array_equal(source[s], ap[a])

    def test_empty_join(self):
        s, a = audit.matched_indices(np.array([1, 2], dtype=np.int64), np.array([], dtype=np.int64))
        self.assertEqual(len(s), 0)
        self.assertEqual(len(a), 0)

    def test_bins_match_independent_histogram_and_half_open_bounds(self):
        x = np.array([-3, -2, -1.99, -.1, 0, 1.99, 2, np.nan])
        y = np.array([0, -2, -1, 0, .1, 1.99, 0, 1])
        keep = np.isfinite(x) & (x >= -2) & (x < 2) & (y >= -2) & (y < 2)
        expected = np.histogram2d(x[keep], y[keep], bins=[np.linspace(-2, 2, 5)]*2)[0]
        result = audit.bin_points(x, y, (-2, 2, -2, 2), (4, 4))
        np.testing.assert_array_equal(result, expected)
        self.assertEqual(result.sum(), keep.sum())

    def test_streamed_histograms_equal_single_pass(self):
        x = np.linspace(-10, 10, 901)
        y = np.sin(x)
        full = audit.bin_points(x, y, (-5, 5, -2, 2), (100, 40))
        streamed = sum(audit.bin_points(a, b, (-5, 5, -2, 2), (100, 40))
                       for a, b in zip(np.array_split(x, 17), np.array_split(y, 17)))
        np.testing.assert_array_equal(full, streamed)


if __name__ == '__main__':
    unittest.main()
