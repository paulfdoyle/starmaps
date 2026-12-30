import unittest
import numpy as np

from starmaps.cloud_beams import cone_box, intersects_box, angular_separation, baseline_origin


class CloudBeamTests(unittest.TestCase):
    def test_bounds_cover_caps_at_ra_seam_and_pole(self):
        rng = np.random.default_rng(42)
        ra = rng.uniform(0, 360, 200000)
        dec = np.rad2deg(np.arcsin(rng.uniform(-1, 1, len(ra))))
        for a, d, radius in [(81., -70., 12.), (13., -73., 7.5), (359., 0., 8.), (5., 86., 10.)]:
            inside = angular_separation(ra, dec, a, d) <= radius
            intervals, (lo, hi) = cone_box(a, d, radius)
            selected = (dec >= lo)&(dec <= hi)
            longitude = np.zeros(len(ra), dtype=bool)
            for left, right in intervals:
                longitude |= (ra >= left)&(ra <= right)
            self.assertTrue(np.all(selected[inside]&longitude[inside]))
        self.assertTrue(intersects_box(350, 360, -1, 1, cone_box(359, 0, 8)))
        self.assertTrue(intersects_box(0, 3, -1, 1, cone_box(359, 0, 8)))
        self.assertFalse(intersects_box(100, 110, -1, 1, cone_box(359, 0, 8)))

    def test_saved_strong_positions_are_identified_as_posterior_draws(self):
        p = np.array([1., .01, -.2, np.nan, np.nan, .8])
        e = np.array([.01, .1, .2, np.nan, np.nan, .01])
        native = np.array([3., 40., np.nan, 2., np.nan, 4.])
        clear = np.array([True, True, True, True, True, False])
        origin, snr = baseline_origin(p, e, native, clear, np.ones(6))
        np.testing.assert_array_equal(origin, [1, 0, 2, 0, 6, 0])
        self.assertEqual(snr[0], 100)


if __name__ == '__main__':
    unittest.main()
