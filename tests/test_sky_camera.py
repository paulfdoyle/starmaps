import math
import os
os.environ['SDL_VIDEODRIVER'] = 'dummy'

import unittest
from unittest.mock import patch

import numpy as np
import pygame
from pyquaternion import Quaternion

from starmaps import bco1
from starmaps.catalog import sky_view_rotation
from starmaps.sky_camera import (
    DEFAULT_SKY_FOV_DEG, MAX_SKY_FOV_DEG, MIN_SKY_FOV_DEG,
    sky_field_of_view, sky_focal_length, zoom_sky_fov,
)


class SkyCameraTests(unittest.TestCase):
    def setUp(self):
        # SDL_ttf fonts cannot be reused after another test calls pygame.quit().
        bco1.UI_FONTS.clear()
        bco1.UI_LAYOUT.clear()
        pygame.init()
        pygame.display.set_mode((1280, 800))
        bco1.refresh_ui_layout(1280, 800)
        bco1.VIEW_MODE = 'sky'
        bco1.SKY_FOV_DEG = DEFAULT_SKY_FOV_DEG

    def tearDown(self):
        bco1.VIEW_MODE = 'external'
        bco1.SKY_FOV_DEG = DEFAULT_SKY_FOV_DEG
        bco1.UI_FONTS.clear()
        bco1.UI_LAYOUT.clear()
        pygame.quit()

    def test_sixty_degree_field_has_thirty_degree_edge_rays(self):
        focal = sky_focal_length((1200, 900), 60)
        for sign, expected_x in [(-1, 0), (1, 1200)]:
            ray = (sign * 0.5, 0, math.sqrt(3) / 2)
            x, y = bco1.project_sky_direction(ray, focal, (600, 450))
            self.assertAlmostEqual(x, expected_x)
            self.assertAlmostEqual(y, 450)
        # A square pixel must have the same angular scale along either axis.
        x, y = bco1.project_sky_direction((0.1, 0.1, 1), focal, (600, 450))
        self.assertAlmostEqual(x - 600, y - 450)

    def test_wide_and_portrait_displays_cannot_expand_the_default_field(self):
        for size in [(1280, 800), (1600, 1000), (3440, 1440), (5120, 1440), (1000, 2000)]:
            bco1.refresh_ui_layout(*size)
            viewport = bco1.UI_LAYOUT['sky_viewport']
            horizontal, vertical = sky_field_of_view(viewport.size, DEFAULT_SKY_FOV_DEG)
            self.assertAlmostEqual(max(horizontal, vertical), 60)
            self.assertLessEqual(min(horizontal, vertical), 60)
            self.assertGreater(viewport.left, bco1.UI_LAYOUT['panel_rect'].right)
            self.assertGreater(viewport.top, 24 + bco1.UI_FONTS['header'].get_height())
            self.assertLessEqual(viewport.right, size[0])
            self.assertLessEqual(viewport.bottom, size[1])

    def test_turning_is_relative_to_current_camera_axes(self):
        start = Quaternion(matrix=sky_view_rotation(84, -2))
        world_forward = start.rotation_matrix.T @ np.array([0., 0., 1.])
        yaw = bco1.rotate_object(start, 'y', -15, 'sky')
        viewed = yaw.rotation_matrix @ world_forward
        np.testing.assert_allclose(viewed, [-math.sin(math.radians(15)), 0,
                                          math.cos(math.radians(15))], atol=1e-12)
        pitch = bco1.rotate_object(start, 'x', -15, 'sky')
        viewed = pitch.rotation_matrix @ world_forward
        np.testing.assert_allclose(viewed, [0, math.sin(math.radians(15)),
                                          math.cos(math.radians(15))], atol=1e-12)
        # External map rotation keeps its original world-axis convention.
        external = bco1.rotate_object(start, 'y', -15, 'external')
        np.testing.assert_allclose(external.rotation_matrix,
                                  (start * Quaternion(axis=[0, 1, 0], degrees=-15)).rotation_matrix)

    def test_rectilinear_projection_keeps_a_great_circle_straight_during_turns(self):
        # Directions on a plane through the observer lie on a great circle.
        x = np.linspace(-0.3, 0.3, 9)
        rays = np.column_stack((x, 0.25 * x + 0.1, np.ones_like(x)))
        for degrees in [-15, 0, 15]:
            q = Quaternion(axis=[0, 1, 0], degrees=degrees)
            rotated = rays @ q.rotation_matrix.T
            pixels = np.array([bco1.project_sky_direction(ray, 1000, (0, 0)) for ray in rotated])
            line = pixels[-1] - pixels[0]
            offsets = pixels - pixels[0]
            np.testing.assert_allclose(line[0] * offsets[:, 1] - line[1] * offsets[:, 0], 0, atol=1e-8)

    def test_full_turn_and_inverse_turn_do_not_change_angular_separations(self):
        start = Quaternion(matrix=sky_view_rotation(84, -2))
        q = start
        for _ in range(360):
            q = bco1.rotate_object(q, 'y', -1, 'sky')
        np.testing.assert_allclose(q.rotation_matrix, start.rotation_matrix, atol=1e-12)
        self.assertAlmostEqual(q.norm, 1)

    def test_zoom_bounds_and_camera_controls_do_not_change_distance_or_brightness(self):
        self.assertEqual(zoom_sky_fov(60, 100), MIN_SKY_FOV_DEG)
        self.assertEqual(zoom_sky_fov(60, -100), MAX_SKY_FOV_DEG)
        controls = bco1.initialise_control_varaiables()
        controls['view_mode'] = 'sky'
        rect = pygame.Rect(0, 0, 1, 1)
        orientation = Quaternion(matrix=sky_view_rotation(84, -2))

        def event(event, mouse_position=(800, 400)):
            nonlocal orientation
            pygame.event.clear()
            pygame.event.post(event)
            with patch.object(pygame.mouse, 'get_pos', return_value=mouse_position):
                result = bco1.handle_events(
                    controls, bco1.key_to_scale, 100, orientation, False, 0, 0, 1, False,
                    rect, rect, rect, rect, False, 0, rect, [], rect, rect)
            orientation = result[2]
            self.assertEqual(result[1], 100)
            self.assertEqual(controls['MagOffset'], 2)

        initial = orientation.rotation_matrix.copy()
        event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RIGHT))
        expected = Quaternion(axis=[0, 1, 0], degrees=-1).rotation_matrix @ initial
        np.testing.assert_allclose(orientation.rotation_matrix, expected, atol=1e-12)
        event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_LEFTBRACKET))
        self.assertEqual(controls['sky_fov_deg'], 54)
        event(pygame.event.Event(pygame.MOUSEWHEEL, y=1, x=0))
        self.assertAlmostEqual(controls['sky_fov_deg'], 48.6)
        event(pygame.event.Event(pygame.MOUSEWHEEL, y=1, x=0), mouse_position=(50, 100))
        self.assertAlmostEqual(controls['sky_fov_deg'], 48.6)  # HUD wheel does not zoom
        event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_BACKSLASH))
        self.assertEqual(controls['sky_fov_deg'], 60)
        controls['view_mode'] = 'external'
        event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_LEFTBRACKET))
        event(pygame.event.Event(pygame.MOUSEWHEEL, y=1, x=0))
        self.assertEqual(controls['sky_fov_deg'], 60)


if __name__ == '__main__':
    unittest.main()
