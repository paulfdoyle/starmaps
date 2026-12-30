"""Numerical checks for the compiled full-catalogue posterior sampler."""
import unittest
import numpy as np
from starmaps.galaxy_distance import DEFAULT_PRIOR, distance_posterior, source_quantiles, stellar_density
from starmaps.galaxy_distance_stream import posterior_draws, _parameters, _log_density


class StreamingDistanceTests(unittest.TestCase):
    def test_draws_match_reference_across_directions_and_precision(self):
        rng = np.random.default_rng(42)
        direction = rng.normal(size=(3, 384))
        direction /= np.linalg.norm(direction, axis=0)
        error = 10**rng.uniform(-3, 1, 384)
        p = rng.normal(.2, 1, 384)*error
        p[:16] = np.geomspace(.01, 100, 16)
        error[:16] = p[:16]/1e5
        u = source_quantiles(np.arange(384, dtype=np.int64)+10**17)
        reference = distance_posterior(p, error, direction, u, resolution=2, maximum_kpc=960)
        draws, status, _, boundary = posterior_draws(p, error, direction, u, maximum_kpc=960)
        np.testing.assert_array_equal(status, 0)
        np.testing.assert_allclose(draws, reference['draw'], rtol=.001, atol=1e-8)
        self.assertTrue(np.all(boundary<1e-5))
        # Partitioning or thread scheduling never changes the source-ID draw.
        chunks = [posterior_draws(p[a:b], error[a:b], direction[:, a:b], u[a:b], maximum_kpc=960)[0]
                  for a, b in [(0, 170), (170, 384)]]
        np.testing.assert_array_equal(draws, np.concatenate(chunks))

    def test_density_table_accuracy_and_exact_outside_fallback(self):
        rng = np.random.default_rng(123)
        radius = np.concatenate((rng.uniform(0, 300, 2048), rng.uniform(0, .2, 2048), [0, 2, 30, 300, 400]))
        height = np.concatenate((rng.uniform(-300, 300, 2048), rng.uniform(-.1, .1, 2048), [0, 2, 30, 300, 0]))
        parameters = _parameters(DEFAULT_PRIOR, True)
        actual = np.array([_log_density(r, z, parameters) for r, z in zip(radius, height)])
        expected = np.log(stellar_density(radius, height))
        self.assertLess(float(np.max(abs(actual-expected))), .001)
        self.assertAlmostEqual(actual[-1], expected[-1], places=12)


if __name__ == '__main__':
    unittest.main()
