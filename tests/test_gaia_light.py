import unittest
import numpy as np
from scipy.special import gammaincinv
from starmaps.gaia_light import edsd_mode, sky_pixels, accumulate_projection


class GaiaLightTests(unittest.TestCase):
    def test_distance_modes_match_independent_polynomial_roots(self):
        for length in (1.35, 5.):
            for p in (-20., -1., 0., .01, .1, .5, 1., 100.):
                for e in (.001, .1, 1., 10.):
                    roots = np.roots([1/length, -2, p/e**2, -1/e**2])
                    roots = roots[(abs(roots.imag) < 1e-8) & (roots.real > 0)].real
                    score = 2*np.log(roots)-roots/length-.5*((p-1/roots)/e)**2
                    expected = roots[np.argmax(score)]
                    actual = edsd_mode([p], [e], length)[0]
                    self.assertAlmostEqual(actual/expected, 1., places=7)

    def test_negative_missing_and_precise_parallax(self):
        self.assertTrue(edsd_mode([-1.], [1.], 5.)[0] > 0)
        self.assertAlmostEqual(edsd_mode([10.], [.001], 5.)[0], .1, places=7)
        for p, e in ((np.nan, 1), (1, 0), (1, -1)):
            with self.assertRaises(ValueError):
                edsd_mode([p], [e], 5.)

    def test_equal_area_seam_poles_and_count_conservation(self):
        np.testing.assert_array_equal(sky_pixels(np.array([0,360,180]), np.array([-90,90,0]), 8,4), [0,24,20])
        image = np.zeros((4,4))
        direction = np.array([[1.,1.,-1.],[0,0,0],[0,0,0]])
        outside = accumulate_projection(image,direction,np.array([8.2,100.,100.]),1,10.)
        self.assertEqual(image.sum()+outside,3.)
        self.assertEqual(image.sum(),1.)
        image[:] = 0
        outside = accumulate_projection(image,direction,np.array([8.2,100.,100.]),1,10.,np.array([.5,.25,.25]))
        self.assertEqual(image.sum()+outside,1.)

    def test_prior_only_quadrature_is_normalized_and_spread(self):
        radii = gammaincinv(3, (np.arange(128)+.5)/128)*5
        self.assertTrue(np.all(np.diff(radii)>0))
        self.assertAlmostEqual(radii.mean(),15.,delta=.1)


if __name__ == '__main__': unittest.main()
