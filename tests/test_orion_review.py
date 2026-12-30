"""Independent comparison helpers; no live service or large catalogue required."""

import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

from starmaps.hipparcos_download import file_sha256
from starmaps.orion_review import (LookupParser, analytic_projection, angular_arcsec,
                                   nearest_candidates, propagate_hipparcos,
                                   read_reference, require, unit_vectors)


class OrionReviewTests(unittest.TestCase):
    def test_equatorial_projection_centers_target_with_north_up_and_east_left(self):
        xy, depth = analytic_projection([84, 85, 84], [-2, -2, -1], 84, -2, 400, (800, 400))
        np.testing.assert_allclose(xy[0], [800, 400], atol=1e-12)
        self.assertLess(xy[1, 0], 800)
        self.assertLess(xy[2, 1], 400)
        self.assertTrue(np.all(depth > 0))
        _, depth = analytic_projection([264], [2], 84, -2, 400, (800, 400))
        self.assertLess(depth[0], 0)

    def test_nearest_position_is_not_automatically_an_identity_match(self):
        # A nearby companion must not substitute for an absent bright primary.
        (indices, separations), = nearest_candidates([0], [0], [10/3600, 1], [0, 0])
        self.assertEqual(indices.tolist(), [0, 1])
        self.assertAlmostEqual(separations[0], 10, places=10)
        self.assertGreater(separations[0], 2)

    def test_spherical_distance_handles_ra_wrap_and_small_separations(self):
        a = unit_vectors([359.999], [60])[0]
        b = unit_vectors([.001], [60])[0]
        self.assertAlmostEqual(float(angular_arcsec(a, b)), 3.6, places=8)

    def test_epoch_propagation_uses_pm_ra_cosdec_in_mas_per_year(self):
        astrometry = {'ra_deg': [0.], 'dec_deg': [60.],
                      'pm_ra_cosdec_mas_per_year': [1000.], 'pm_dec_mas_per_year': [0.]}
        ra, dec = propagate_hipparcos(astrometry, 2001.25, 'tt')
        self.assertAlmostEqual(float(angular_arcsec(unit_vectors([0], [60])[0], unit_vectors(ra, dec)[0])),
                               10, places=6)
        self.assertAlmostEqual(ra[0], 20/3600, places=8)

    def test_bright_lookup_keeps_exact_integer_ids_and_solution_labels(self):
        parser = LookupParser()
        parser.feed('<table><tr><td>alpha Ori</td><td>27989</td><td>Betelgeuse</td>'
                    '<td>M2</td><td>-0.59</td><td>3322962514118973952</td><td>2p</td></tr></table>')
        self.assertEqual(int(parser.rows[0][5]), 3322962514118973952)
        self.assertEqual(parser.rows[0][6], '2p')

    def test_reference_overflow_and_corruption_fail_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root/'bad.vot'
            path.write_text('<VOTABLE><RESOURCE><INFO name="QUERY_STATUS" value="OVERFLOW"/></RESOURCE></VOTABLE>')
            (root/'bad.source.json').write_text(json.dumps({'http': {'sha256': file_sha256(path)}}))
            with self.assertRaisesRegex(ValueError, 'Incomplete Orion TAP'):
                read_reference('bad.vot', root)
            path.write_text('changed')
            with self.assertRaisesRegex(ValueError, 'Changed Orion reference'):
                read_reference('bad.vot', root)

    def test_data_checks_are_explicit_even_with_python_optimization(self):
        with self.assertRaisesRegex(ValueError, 'invalid measurement'):
            require(False, 'invalid measurement')


if __name__ == '__main__':
    unittest.main()
