import os
os.environ['SDL_VIDEODRIVER'] = 'dummy'

import unittest
from unittest.mock import patch

import numpy as np
import pygame
from pyquaternion import Quaternion

from starmaps import bco1
from starmaps.catalog import sky_view_rotation


class RenderingTests(unittest.TestCase):
    def setUp(self):
        bco1.UI_FONTS.clear()
        bco1.UI_LAYOUT.clear()
        pygame.init()
        pygame.display.set_mode((1280, 800))
        bco1.refresh_ui_layout(1280, 800)
        bco1.VIEW_MODE = 'external'
        bco1.SKY_FOV_DEG = bco1.DEFAULT_SKY_FOV_DEG

    def tearDown(self):
        bco1.VIEW_MODE = 'external'
        bco1.SKY_FOV_DEG = bco1.DEFAULT_SKY_FOV_DEG
        pygame.quit()

    def test_guide_points_all_have_sprites_and_share_boundary_with_stars(self):
        controls = bco1.initialise_control_varaiables()
        controls['scale'] = 1  # guide scale must not depend on selected parsecs
        points, sprites = bco1.generate_frame_sprites(controls, pygame.display.get_surface())
        self.assertEqual(len(points), len(sprites))
        radius = 800 * bco1.ScreenScaler / 2
        self.assertTrue(all(sprite.scale == radius for sprite in sprites))
        for parsecs in (2, 100, 1500):
            star = bco1.set_2d_position((parsecs, 0, 0), radius / parsecs, (640, 400))
            guide = bco1.set_2d_position((1, 0, 0), radius, (640, 400))
            np.testing.assert_allclose(star, guide)

    def test_sun_apparent_brightness_uses_catalog_photometry(self):
        result = bco1.compute_magindices_for_indices(
            np.array([0]), np.array([np.nan]), np.array([np.nan]), np.array([np.nan]),
            (0, 0, 200), np.array([[np.nan, np.nan, np.nan]]), 0,
            brightness_from_sun=True, apparent_mags=np.array([1.5]))
        self.assertEqual(result[0], bco1.get_index_from_magnitude(1.5))

    def test_rotation_key_does_not_change_photometry_and_sky_locks_apparent_mode(self):
        controls = bco1.initialise_control_varaiables()
        rect = pygame.Rect(0, 0, 1, 1)

        def press(key):
            pygame.event.clear()
            pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=key))
            return bco1.handle_events(
                control_vars=controls, key_to_scale=bco1.key_to_scale, parsecs=100,
                current_orientation=Quaternion(), rotate=False, x_offset=0, y_offset=0,
                canvas_scale=1, parsecs_changed=False, brightness_dec_rect=rect,
                brightness_inc_rect=rect, constellation_prev_rect=rect,
                constellation_next_rect=rect, mouse_held=False, last_repeat_time=0,
                quit_button_rect=rect, menu_rects=[], mode_button_rect=rect, sun_toggle_rect=rect)

        result = press(pygame.K_i)
        self.assertEqual(controls['brightness_mode'], 'sun')
        self.assertNotEqual(result[2], Quaternion())
        press(pygame.K_a)
        self.assertEqual(controls['brightness_mode'], 'absolute_clamp')
        press(pygame.K_n)
        self.assertEqual(controls['view_mode'], 'sky')
        self.assertEqual(controls['brightness_mode'], 'sun')
        press(pygame.K_a)
        self.assertEqual(controls['brightness_mode'], 'sun')

    def test_orion_is_rendered_in_expected_screen_quadrants(self):
        stars = bco1.load_custom_star_data(bco1.DEFAULT_DATA_FILE)
        by_hip = {int(star[bco1.SIndex.HIP]): star for star in stars}
        q = Quaternion(matrix=sky_view_rotation(84, -2))
        quat = np.array([q.w, q.x, q.y, q.z])
        positions = {}
        for hip in [27989, 24436, 25336, 27366]:
            point = np.array([by_hip[hip][12:15]], dtype=float)
            view = bco1.rotate_points_numba(point, quat)[0]
            positions[hip] = bco1.project_sky_direction(view, 360, (800, 400))
            # Independent analytic gnomonic reference in equatorial coordinates.
            ra, dec = np.radians([by_hip[hip][2], by_hip[hip][3]])
            ra0, dec0 = np.radians([84., -2.])
            depth = np.sin(dec0) * np.sin(dec) + np.cos(dec0) * np.cos(dec) * np.cos(ra - ra0)
            expected = (800 - 360 * np.cos(dec) * np.sin(ra - ra0) / depth,
                        400 - 360 * (np.cos(dec0) * np.sin(dec)
                                     - np.sin(dec0) * np.cos(dec) * np.cos(ra - ra0)) / depth)
            np.testing.assert_allclose(positions[hip], expected, atol=1e-8)
        # Betelgeuse and Bellatrix above; Rigel and Saiph below.
        self.assertLess(positions[27989][1], 400)
        self.assertLess(positions[25336][1], 400)
        self.assertGreater(positions[24436][1], 400)
        self.assertGreater(positions[27366][1], 400)
        self.assertLess(positions[27989][0], positions[25336][0])
        self.assertGreater(positions[24436][0], positions[27366][0])

    def test_actual_main_loop_switches_views_and_quits_cleanly(self):
        captures = []
        drawn = []
        clips = []
        fields = []
        original_draw = bco1.CustomSpriteGroup.draw

        def draw(group, surface):
            drawn.append({int(sprite.HIP): tuple(sprite.pos_2d) for sprite in group})
            clips.append(surface.get_clip().copy())
            original_draw(group, surface)

        def initialize():
            screen = pygame.display.get_surface()
            pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_9))
            return screen, pygame.time.Clock(), 800

        def flip():
            captures.append((bco1.VIEW_MODE, pygame.surfarray.array3d(pygame.display.get_surface())))
            fields.append(bco1.SKY_FOV_DEG)
            if len(captures) == 1:
                for key in (pygame.K_n, pygame.K_h):
                    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=key))
            elif len(captures) == 2:
                pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_0))
            elif len(captures) == 3:
                pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_LEFTBRACKET))
            elif len(captures) == 4:
                pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RIGHT))
            elif len(captures) == 5:
                cx, cy = bco1.UI_LAYOUT['sky_viewport'].center
                for event in [pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(cx, cy)),
                              pygame.event.Event(pygame.MOUSEMOTION, pos=(cx + 60, cy), buttons=(1, 0, 0)),
                              pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=(cx + 60, cy))]:
                    pygame.event.post(event)
            elif len(captures) == 6:
                pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_n))
            else:
                pygame.event.post(pygame.event.Event(pygame.QUIT))

        with patch.object(bco1, 'initialize_pygame', initialize), \
             patch.object(pygame.display, 'flip', flip), patch.object(bco1, 'PROFILE_UI', False), \
             patch.object(bco1.CustomSpriteGroup, 'draw', draw), \
             patch.object(bco1, 'find_star_by_position', wraps=bco1.find_star_by_position) as find_star:
            bco1.main()
        self.assertEqual([mode for mode, _ in captures], ['external', 'sky', 'sky', 'sky', 'sky', 'sky', 'external'])
        self.assertEqual(fields, [60, 60, 60, 54, 54, 54, 54])
        find_star.assert_not_called()  # a look gesture must never select a star
        self.assertEqual(clips[1], bco1.UI_LAYOUT['sky_viewport'])
        self.assertEqual(clips[-1], pygame.Rect(0, 0, 1280, 800))
        self.assertEqual(len(drawn[1]), 8390)
        sky_only_hips = {-int(star[bco1.SIndex.HR]) for star in
                         bco1.load_custom_star_data(bco1.DEFAULT_DATA_FILE)
                         if not np.isfinite(star[bco1.SIndex.DISTANCE_PARSECS])}
        self.assertEqual(len(sky_only_hips), 51)
        self.assertTrue(sky_only_hips <= drawn[1].keys())
        self.assertTrue(sky_only_hips.isdisjoint(drawn[0]))
        self.assertTrue(sky_only_hips.isdisjoint(drawn[-1]))
        # Recovered HR 1880 is near Orion: verify a real, on-screen sky glyph.
        x, y = drawn[1][-1880]
        self.assertTrue(0 < x < 1280 and 0 < y < 800)
        self.assertTrue(np.any(captures[1][1][round(x), round(y)] > bco1.UI_STYLE['bg']))
        self.assertNotIn(99998, drawn[1])
        self.assertNotIn(99999, drawn[1])
        self.assertEqual(drawn[1], drawn[2])  # distance selection cannot alter the sky
        self.assertEqual(drawn[1].keys(), drawn[3].keys())  # FOV does not change catalog eligibility
        center = np.array(bco1.UI_LAYOUT['sky_viewport'].center)
        scale_ratio = np.tan(np.radians(30)) / np.tan(np.radians(27))
        np.testing.assert_allclose(drawn[3][-1880], center + (np.array(drawn[2][-1880]) - center) * scale_ratio)
        focal = bco1.sky_focal_length(bco1.UI_LAYOUT['sky_viewport'].size, 54)
        u, v = (np.array(drawn[3][-1880]) - center) / focal
        angle = np.radians(1)
        depth = np.sin(angle) * u + np.cos(angle)
        expected = center + focal * np.array([(np.cos(angle) * u - np.sin(angle)) / depth, v / depth])
        np.testing.assert_allclose(drawn[4][-1880], expected, atol=1e-8)
        u, v = (np.array(drawn[4][-1880]) - center) / focal
        drag_angle = 60 / focal
        depth = np.sin(drag_angle) * u + np.cos(drag_angle)
        expected = center + focal * np.array([(np.cos(drag_angle) * u - np.sin(drag_angle)) / depth, v / depth])
        np.testing.assert_allclose(drawn[5][-1880], expected, atol=1e-8)
        self.assertEqual(drawn[4].keys(), drawn[5].keys())
        self.assertEqual(bco1.observerPOS, (0, 0, 0))
        self.assertGreater(np.count_nonzero(captures[1][1] != captures[0][1]), 1000)
        self.assertFalse(pygame.get_init())

    def test_unknown_distances_stay_out_of_external_even_at_infinite_radius(self):
        stars = bco1.load_custom_star_data(bco1.DEFAULT_DATA_FILE)
        controls = bco1.initialise_control_varaiables()
        controls['scale'] = 1
        surface = pygame.Surface((3, 3))
        images = [[[surface] for _ in range(21)] for _ in range(7)]
        points, sprites, _ = bco1.generate_star_sprites(controls, pygame.display.get_surface(), images, stars)
        sprite_list = list(sprites)
        dist_sq = np.einsum('ij,ij->i', points, points)
        masks = {name: np.ones(len(stars), dtype=bool) for name in ['exo', 'giant', 'sun']}
        for mode, expected_count in [('external', 9028), ('sky', 9079)]:
            for option in range(4):
                group, indices = bco1.update_visibility(
                    sprites, float('inf'), bco1.CustomSpriteGroup(), option,
                    masks, dist_sq, sprite_list, view_mode=mode)
                self.assertEqual(len(group), expected_count)
                if mode == 'external':
                    self.assertTrue(all(sprite.DistanceKnown for sprite in group))
        # Check the fallback path too, independent of the accelerated arrays.
        group, _ = bco1.update_visibility(sprites, float('inf'), bco1.CustomSpriteGroup(), 3)
        self.assertEqual(len(group), 9028)
        self.assertTrue(all(sprite.DistanceKnown for sprite in group))

    def test_unknown_distance_card_and_projection_do_not_invent_physical_values(self):
        surface = pygame.Surface((3, 3))
        sprite = bco1.StarSprite(
            [[surface] for _ in range(21)], (np.nan, np.nan, np.nan), True,
            0, 0, 1, (640, 400), np.nan, np.nan, 2, 0, 283, -283, 0, 100,
            'HR 283', '', 'A-type', apparent_mag=6.04,
            magnitude_source='HEASARC BSC5P (V/50/catalog)')
        self.assertFalse(sprite.DistanceKnown)
        self.assertIn('Unknown (sky only)', sprite.info)
        self.assertEqual(sprite.pos_2d, (-100000, -100000))
        sprite.create_info_surface()
        self.assertIsNotNone(sprite.info_surface)
        np.testing.assert_array_equal(sprite.pos_world, [np.nan, np.nan, np.nan])


if __name__ == '__main__':
    unittest.main()
