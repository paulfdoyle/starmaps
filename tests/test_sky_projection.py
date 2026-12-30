import os
import unittest
import numpy as np
import pygame
os.environ["SDL_VIDEODRIVER"] = "dummy"
from starmaps import bco1

class SkyProjectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.display.init()
        pygame.display.set_mode((800, 600))

    @classmethod
    def tearDownClass(cls):
        bco1.VIEW_MODE = 'external'
        pygame.display.quit()

    def test_direction_not_distance(self):
        p = bco1.project_sky_direction
        self.assertEqual(p((0, 0, 10), 300, (400, 300)), (400, 300))
        self.assertEqual(p((1, -0.5, 1), 300, (400, 300)), (700, 150))
        self.assertEqual(p((1, -0.5, 1), 300, (400, 300)), p((100, -50, 100), 300, (400, 300)))

    def test_origin_back_and_horizon_are_clipped(self):
        for point in ((0, 0, 0), (1, 0, -1), (1, 0, 0), (1, 0, 0.001), (float('nan'), 0, 1)):
            self.assertEqual(bco1.project_sky_direction(point, 300, (400, 300)), (-100000, -100000))

    def test_rotation_can_bring_behind_star_forward(self):
        points = np.array([[0.0, 0.0, -1.0]])
        rotated = bco1.rotate_points_numba(points, np.array([0., 0., 1., 0.]))
        np.testing.assert_allclose(rotated, [[0, 0, 1]], atol=1e-12)
        self.assertEqual(bco1.project_sky_direction(rotated[0], 300, (400, 300)), (400, 300))

    def test_mode_dispatch_ignores_distance_scale(self):
        bco1.VIEW_MODE = 'sky'
        a = bco1.set_2d_position((1, 2, 10), 1, (400, 300))
        b = bco1.set_2d_position((1, 2, 10), 100, (400, 300))
        self.assertEqual(a, b)
        bco1.VIEW_MODE = 'external'
        self.assertNotEqual(bco1.set_2d_position((1, 2, 10), 1, (400, 300)), a)

if __name__ == '__main__':
    unittest.main()
