import os
import unittest
import numpy as np
import pygame

os.environ["SDL_VIDEODRIVER"] = "dummy"
from starmaps.bco1 import ScreenScaler, rotate_points_numba, set_2d_position


class ExternalProjectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.display.init()
        pygame.display.set_mode((800, 600))
        cls.radius = 600 * ScreenScaler / 2.0

    @classmethod
    def tearDownClass(cls):
        pygame.display.quit()

    def test_origin_and_near_far(self):
        r = self.radius
        center = (400, 300)
        self.assertEqual(set_2d_position((0, 0, 0), r, center), center)
        near = set_2d_position((0.5, 0, -0.5), r, center)
        far = set_2d_position((0.5, 0, 0.5), r, center)
        self.assertAlmostEqual(near[0], 400 + 0.5 * r * 3 / 2.5)
        self.assertAlmostEqual(far[0], 400 + 0.5 * r * 3 / 3.5)
        self.assertGreater(near[0], far[0])

    def test_near_plane_and_behind_are_clipped(self):
        for z in (-2.995, -3.0, -4.0):
            self.assertEqual(set_2d_position((1, 0, z), self.radius, (0, 0)), (-100000, -100000))

    def test_guide_and_star_share_projection(self):
        guide = set_2d_position((0.2, -0.3, 0.4), self.radius, (400, 300))
        star = set_2d_position((18, -27, 36), self.radius / 90, (400, 300))
        np.testing.assert_allclose(guide, star)

    def test_rotation_preserves_position_and_round_trips(self):
        points = np.array([[1.0, 0.0, 0.0]])
        q = np.array([2 ** -0.5, 0.0, 2 ** -0.5, 0.0])
        rotated = rotate_points_numba(points, q)
        np.testing.assert_allclose(rotated, [[0, 0, -1]], atol=1e-12)
        inverse = q * np.array([1, -1, -1, -1])
        np.testing.assert_allclose(rotate_points_numba(rotated, inverse), points, atol=1e-12)


if __name__ == "__main__":
    unittest.main()

