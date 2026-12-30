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
from starmaps.sky_camera import mouse_look_rotation_vector, sky_focal_length


class SkyMouseTests(unittest.TestCase):
    def setUp(self):
        bco1.UI_FONTS.clear()
        bco1.UI_LAYOUT.clear()
        bco1.INFO_HIT_ZONES = []
        pygame.init()
        pygame.display.set_mode((1280, 800))
        bco1.refresh_ui_layout(1280, 800)
        bco1.VIEW_MODE = 'sky'
        self.controls = bco1.initialise_control_varaiables()
        self.controls['view_mode'] = 'sky'
        self.controls['Position'] = (0, 0, 0)
        bco1.observerPOS = (0, 0, 0)
        self.start = Quaternion(matrix=sky_view_rotation(84, -2))
        self.orientation = self.start
        self.held = False
        self.center = bco1.UI_LAYOUT['sky_viewport'].center
        self.rect = pygame.Rect(0, 0, 1, 1)

    def tearDown(self):
        bco1.VIEW_MODE = 'external'
        bco1.INFO_HIT_ZONES = []
        bco1.UI_FONTS.clear()
        bco1.UI_LAYOUT.clear()
        pygame.quit()

    def events(self, *events, wheel_position=None):
        pygame.event.clear()
        for event in events:
            pygame.event.post(event)
        with patch.object(pygame.mouse, 'get_pos', return_value=wheel_position or self.center):
            result = bco1.handle_events(
                self.controls, bco1.key_to_scale, 100, self.orientation, False,
                0, 0, 1, False, self.rect, self.rect, self.rect, self.rect,
                self.held, 0, self.rect, [], self.rect, self.rect)
        self.orientation = result[2]
        self.held = result[8]
        return result

    @staticmethod
    def down(position):
        return pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=position)

    @staticmethod
    def move(position, buttons=(1, 0, 0)):
        return pygame.event.Event(pygame.MOUSEMOTION, pos=position, buttons=buttons)

    @staticmethod
    def up(position):
        return pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=position)

    def assert_fixed_observer(self):
        self.assertEqual(self.controls['Position'], (0, 0, 0))
        self.assertEqual(bco1.observerPOS, (0, 0, 0))
        self.assertEqual(self.controls['sky_fov_deg'], 60)
        self.assertEqual(self.controls['MagOffset'], 2)

    def test_drag_turns_camera_from_fixed_position_and_does_not_click(self):
        x, y = self.center
        result = self.events(self.down((x, y)))
        self.assertEqual(result[4:6], (None, None))
        np.testing.assert_allclose(self.orientation.rotation_matrix, self.start.rotation_matrix)
        result = self.events(self.move((x + 80, y)), self.up((x + 80, y)))
        focal = sky_focal_length(bco1.UI_LAYOUT['sky_viewport'].size, 60)
        angle = 80 / focal
        world_forward = self.start.rotation_matrix.T @ np.array([0., 0., 1.])
        viewed = self.orientation.rotation_matrix @ world_forward
        np.testing.assert_allclose(viewed, [-math.sin(angle), 0, math.cos(angle)], atol=1e-12)
        self.assertEqual(result[4:6], (None, None))
        self.assertFalse(self.held)
        self.assertIsNone(self.controls['sky_drag_start'])
        self.assertAlmostEqual(self.orientation.norm, 1)
        self.assertEqual(result[1], 100)
        self.assert_fixed_observer()

    def test_upward_drag_looks_up(self):
        x, y = self.center
        self.events(self.down((x, y)), self.move((x, y - 70)), self.up((x, y - 70)))
        angle = 70 / sky_focal_length(bco1.UI_LAYOUT['sky_viewport'].size, 60)
        world_forward = self.start.rotation_matrix.T @ np.array([0., 0., 1.])
        np.testing.assert_allclose(self.orientation.rotation_matrix @ world_forward,
                                   [0, math.sin(angle), math.cos(angle)], atol=1e-12)
        self.assert_fixed_observer()

    def test_zoom_scales_drag_sensitivity_and_diagonal_events_do_not_add_roll_input(self):
        wide = np.array(mouse_look_rotation_vector((60, -30), (1000, 700), 60))
        narrow = np.array(mouse_look_rotation_vector((60, -30), (1000, 700), 20))
        self.assertLess(np.linalg.norm(narrow), np.linalg.norm(wide))
        self.assertEqual(wide[2], 0)
        np.testing.assert_allclose(wide, mouse_look_rotation_vector((120, -60), (2000, 1400), 60))
        x, y = self.center
        self.events(self.down((x, y)), self.move((x + 60, y - 30)), self.up((x + 60, y - 30)))
        one_step = self.orientation.rotation_matrix.copy()
        self.orientation = self.start
        self.events(self.down((x, y)),
                    *[self.move((x + 6 * step, y - 3 * step)) for step in range(1, 11)],
                    self.up((x + 60, y - 30)))
        np.testing.assert_allclose(self.orientation.rotation_matrix, one_step, atol=1e-12)
        self.assert_fixed_observer()

    def test_click_waits_for_release_and_small_jitter_is_not_a_drag(self):
        x, y = self.center
        self.assertEqual(self.events(self.down((x, y)))[4:6], (None, None))
        self.assertEqual(self.events(self.move((x + 1, y + 1)))[4:6], (None, None))
        self.assertEqual(self.events(self.up((x + 1, y + 1)))[4:6], (x + 1, y + 1))
        np.testing.assert_allclose(self.orientation.rotation_matrix, self.start.rotation_matrix)
        self.assertFalse(self.held)

    def test_drag_returning_to_origin_never_selects_a_star(self):
        x, y = self.center
        result = self.events(self.down((x, y)), self.move((x + 40, y)),
                             self.move((x, y)), self.up((x, y)))
        self.assertEqual(result[4:6], (None, None))
        np.testing.assert_allclose(self.orientation.rotation_matrix, self.start.rotation_matrix, atol=1e-12)

    def test_release_consumes_final_motion_without_a_motion_event(self):
        x, y = self.center
        result = self.events(self.down((x, y)), self.up((x + 60, y)))
        self.assertEqual(result[4:6], (None, None))
        self.assertFalse(np.allclose(self.orientation.rotation_matrix, self.start.rotation_matrix))

    def test_hud_and_external_drags_do_not_turn_the_camera(self):
        self.events(self.down((50, 100)), self.move(self.center), self.up(self.center))
        np.testing.assert_allclose(self.orientation.rotation_matrix, self.start.rotation_matrix)
        self.controls['view_mode'] = 'external'
        x, y = self.center
        self.events(self.down((x, y)), self.move((x + 60, y)), self.up((x + 60, y)))
        np.testing.assert_allclose(self.orientation.rotation_matrix, self.start.rotation_matrix)

    def test_drag_cancels_at_hud_focus_loss_release_loss_and_view_switch(self):
        x, y = self.center
        endings = [self.move((50, 100)),
                   pygame.event.Event(pygame.WINDOWFOCUSLOST),
                   pygame.event.Event(pygame.WINDOWLEAVE),
                   self.move((x, y), buttons=(0, 0, 0)),
                   pygame.event.Event(pygame.KEYDOWN, key=pygame.K_n)]
        for ending in endings:
            with self.subTest(event=ending):
                self.controls['view_mode'] = 'sky'
                self.orientation = self.start
                self.events(self.down((x, y)), self.move((x + 20, y)))
                before = self.orientation.rotation_matrix.copy()
                self.events(ending)
                self.assertIsNone(self.controls['sky_drag_start'])
                self.assertFalse(self.held)
                self.events(self.move((x + 70, y)), self.up((x + 70, y)))
                np.testing.assert_allclose(self.orientation.rotation_matrix, before)
                self.assert_fixed_observer()

    def test_wheel_zoom_while_held_does_not_turn_or_select(self):
        self.events(self.down(self.center), pygame.event.Event(pygame.MOUSEWHEEL, y=1, x=0))
        np.testing.assert_allclose(self.orientation.rotation_matrix, self.start.rotation_matrix)
        self.assertEqual(self.controls['sky_fov_deg'], 54)
        self.assertEqual(self.controls['Position'], (0, 0, 0))
        self.assertEqual(bco1.observerPOS, (0, 0, 0))
        result = self.events(self.up(self.center))
        self.assertEqual(result[4:6], (None, None))

    def test_information_card_click_is_consumed_before_starting_a_drag(self):
        class Card:
            visible = True

            def setInfoVisible(self, visible):
                self.visible = visible

        card = Card()
        x, y = self.center
        bco1.INFO_HIT_ZONES = [(pygame.Rect(x - 10, y - 10, 20, 20), card)]
        result = self.events(self.down((x, y)), self.move((x + 60, y)), self.up((x + 60, y)))
        self.assertFalse(card.visible)
        self.assertEqual(result[4:6], (None, None))
        self.assertIsNone(self.controls['sky_drag_start'])
        np.testing.assert_allclose(self.orientation.rotation_matrix, self.start.rotation_matrix)


if __name__ == '__main__':
    unittest.main()
