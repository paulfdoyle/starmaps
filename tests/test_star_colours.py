import unittest
import numpy as np
from starmaps.star_colours import colour_bin, spectral_class, PALETTE


class StarColourTests(unittest.TestCase):
    def test_native_spectrum_restores_red_betelgeuse_and_blue_rigel(self):
        self.assertEqual(spectral_class('M2Ib'), 6)
        self.assertEqual(spectral_class('B8Ia'), 1)
        self.assertGreater(PALETTE[6][0], PALETTE[6][2])
        self.assertLess(PALETTE[1][0], PALETTE[1][2])

    def test_unknown_classes_and_colours_stay_unknown(self):
        for value in ('sdB', 'carbon', '', None, 'Wolf-Rayet'):
            self.assertEqual(spectral_class(value), -1)
        for value in (None, np.nan, np.inf, 90):
            self.assertFalse(colour_bin(value)[1])

    def test_photometric_bins_are_monotonic_without_inventing_a_spectrum(self):
        result = [colour_bin(value)[0] for value in (-.5, 0, .4, .8, 1, 1.5, 2.5)]
        self.assertEqual(result, list(range(7)))
        self.assertEqual(colour_bin(-.2)[0], 1)
