"""Run: PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -p test_galaxy_distance.py"""
import unittest

import numpy as np
from scipy.integrate import quad
from scipy.optimize import brentq
from scipy.special import gammaincinv

from starmaps.galaxy_distance import (
    DEFAULT_PRIOR, distance_posterior, log_distance_prior,
    source_quantiles, stellar_density,
)


class GalaxyDistanceTests(unittest.TestCase):
    def test_isotropic_control_matches_analytic_gamma_distribution(self):
        u = np.array([.01, .16, .5, .84, .99])
        dirs = np.tile([[1.], [0.], [0.]], (1, len(u)))
        result = distance_posterior(np.zeros(len(u)), np.full(len(u), 1e6), dirs, u, model=None)
        np.testing.assert_allclose(result['draw'], 5*gammaincinv(3, u), rtol=2e-4)
        np.testing.assert_allclose(result['mode'], 10, rtol=1e-6)
        self.assertTrue(np.all(np.diff(result['draw'])>0))

    def test_quantiles_match_independent_adaptive_integration(self):
        # Check both signs of parallax, across the centre, anticentre and pole.
        directions = np.array([[1., -1., 0.], [0., 0., 0.], [0., 0., 1.]])
        p = np.array([.08, -.2, .3]); e = np.array([.3, .4, .2])
        u = np.array([.23, .79, .61])
        result = distance_posterior(p, e, directions, u)
        for i in range(len(p)):
            direction = directions[:, i]
            def pdf(r):
                # Direct scalar quadrature uses independent adaptive nodes.
                return float(np.exp(log_distance_prior(r, direction)
                                    -.5*((p[i]-1/r)/e[i])**2))
            total = quad(pdf, 1e-5, 240, points=[.1, 1, 4, 8.2, 15, 50],
                         epsabs=1e-8, epsrel=1e-8, limit=300)[0]
            def cdf(r):
                return quad(pdf, 1e-5, r, points=[v for v in [.1, 1, 4, 8.2, 15, 50] if v<r],
                            epsabs=1e-8, epsrel=1e-8, limit=300)[0]/total
            expected = brentq(lambda r: cdf(r)-u[i], 1e-5, 240)
            self.assertAlmostEqual(result['draw'][i]/expected, 1, delta=6e-4)
            self.assertAlmostEqual(cdf(result['median'][i]), .5, delta=4e-4)

    def test_precise_likelihood_not_lost_on_broad_grid(self):
        p = np.array([.2, 1., 100.])
        e = p/1e5
        dirs = np.tile([[-1.], [0.], [0.]], (1, len(p)))
        result = distance_posterior(p, e, dirs, [.2, .5, .8])
        np.testing.assert_allclose(result['mode'], 1/p, rtol=1e-7)
        np.testing.assert_allclose(result['median'], 1/p, rtol=1e-7)
        self.assertTrue(np.all(result['q16']<result['median']))
        self.assertTrue(np.all(result['median']<result['q84']))

    def test_prior_is_direction_dependent_and_azimuthally_symmetric(self):
        r = np.linspace(.1, 25, 100)
        gc = log_distance_prior(r, np.array([1., 0., 0.])[:, None])
        anti = log_distance_prior(r, np.array([-1., 0., 0.])[:, None])
        self.assertGreater(gc.max(), anti.max())
        self.assertGreater(abs(r[np.argmax(gc)]-r[np.argmax(anti)]), 2)
        self.assertGreater(stellar_density(0, 0), stellar_density(8.2, 0))
        np.testing.assert_array_equal(stellar_density(r, .2), stellar_density(r, -.2))
        self.assertGreater(DEFAULT_PRIOR.halo_taper, 10)

    def test_source_draws_are_stable_across_order_and_partition(self):
        ids = np.array([1, 72057594037927937, 72057594037927938, 6917529027641081855], dtype=np.int64)
        u = source_quantiles(ids)
        np.testing.assert_array_equal(u[::-1], source_quantiles(ids[::-1]))
        np.testing.assert_array_equal(u, np.concatenate([source_quantiles(ids[:2]), source_quantiles(ids[2:])]))
        self.assertEqual(len(np.unique(u)), len(ids))
        self.assertTrue(np.all((u>0)&(u<1)))
        self.assertTrue(np.all(u != source_quantiles(ids, seed=2)))
        with self.assertRaises(ValueError):
            source_quantiles(ids.astype(float))

    def test_invalid_inputs_are_rejected(self):
        for p, e, d, u in [([np.nan], [1], [[1], [0], [0]], [.5]),
                           ([1], [0], [[1], [0], [0]], [.5]),
                           ([1], [1], [[2], [0], [0]], [.5]),
                           ([1], [1], [[1], [0], [0]], [1])]:
            with self.assertRaises(ValueError):
                distance_posterior(p, e, d, u)


if __name__ == '__main__':
    unittest.main()
