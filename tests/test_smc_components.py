import unittest
import numpy as np
from starmaps.smc_components import classify


class SMCComponentTests(unittest.TestCase):
    def test_quality_and_positive_evidence_are_required(self):
        valid = np.array([False, True, True, True, True, True])
        parallax = np.array([True, False, False, False, True, False])
        cluster = np.array([False, False, False, False, False, True])
        p = np.array([0., .01, .01, .9, .9, .9])
        bf = np.array([-100., 0., -10., -10., 0., 0.])
        group, _ = classify(valid, parallax, cluster, p, bf, np.zeros(6, dtype=bool))
        # A low membership posterior with neutral kinematic evidence stays
        # ambiguous; unusable data stays unusable even with apparent evidence.
        np.testing.assert_array_equal(group, [2, 1, 0, 1, 0, 0])


if __name__ == '__main__':
    unittest.main()
