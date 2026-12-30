"""Catalogue scene completeness, coordinate interoperability and real UI switching."""

import json
import os
os.environ['SDL_VIDEODRIVER'] = 'dummy'
os.environ['SDL_AUDIODRIVER'] = 'dummy'

from concurrent.futures import Future
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import pyarrow as pa
import pyarrow.ipc as ipc
import pygame
from pyquaternion import Quaternion

from starmaps import bco1
from starmaps.catalog import sky_view_rotation
from starmaps.hipparcos_download import file_sha256
from starmaps.viewer_catalogues import SIndex, ViewerCatalogues, load_imported_catalogue


def cache_fixture(root, name='gaia-dr4', bad_unit=False):
    """Two batches; nearby faint rows, bright held rows, IDs beyond float precision."""
    gaia = name == 'gaia-dr4'
    ids = np.array([99998, 9007199254740993, 9007199254740995, 6, 7, 8], dtype=np.uint64)
    ra = np.radians([84., 86., 88., 90., 92., 94.])
    dec = np.radians([-2., 1., 3., 4., 5., 6.])
    directions = np.column_stack((np.cos(dec)*np.cos(ra), np.cos(dec)*np.sin(ra), np.sin(dec)))
    distance = np.array([2., 3., np.nan, 40., 4., np.nan])
    position = directions * distance[:, None]
    fields = {'source_numeric_id': pa.array(ids),
              'sky_eligible': pa.array([True]*6), 'external_eligible': pa.array([True, True, False, True, True, False]),
              'distance_pc': pa.array(distance, from_pandas=True),
              'phot_g_mean_mag' if gaia else 'v_mag': pa.array([10., 6.5, 1., -1., 12., 6.6]),
              'absolute_g_mag' if gaia else 'absolute_v_mag': pa.array([13., 9., None, -4., 15., None])}
    for i, axis in enumerate('xyz'):
        fields[f'direction_{axis}'] = pa.array(directions[:, i])
        fields[f'position_{axis}_pc'] = pa.array(position[:, i], from_pandas=True)
    if gaia:
        fields['parallax'] = pa.array([500., 333., -2., 25., 250., None])
    table = pa.table(fields)
    unit_fields = []
    for f in table.schema:
        unit = 'pc' if f.name == 'distance_pc' or f.name.startswith('position_') else 'mag' if 'mag' in f.name else '1'
        if bad_unit and f.name == 'position_x_pc':
            unit = 'lyr'
        unit_fields.append(f.with_metadata({b'unit': unit.encode()}))
    epoch = 2017.5 if gaia else 1991.25
    table = table.cast(pa.schema(unit_fields, metadata={b'frame': b'ICRS', b'reference_epoch_jyear': str(epoch).encode(),
                                                        b'distance_policy': b'test-reviewed-policy'}))
    cache = root/name
    cache.mkdir()
    with ipc.new_file(cache/'stars.arrow', table.schema) as writer:
        writer.write_table(table, max_chunksize=3)
    (cache/'manifest.json').write_text('{}')
    (cache/'verified.json').write_text('{}')
    source = {'id': name, 'kind': 'arrow-cache', 'catalogue': 'Gaia' if gaia else 'I/239',
              'cache': str(cache), 'normalized': str(cache), 'verification': str(cache/'verified.json'),
              'normalized_manifest_sha256': file_sha256(cache/'manifest.json'),
              'cache_sha256': file_sha256(cache/'stars.arrow'), 'verification_sha256': file_sha256(cache/'verified.json'),
              'frame': 'ICRS', 'reference_epoch_jyear': epoch, 'epoch_scale': 'TCB' if gaia else 'TT',
              'distance_policy': 'test-reviewed-policy', 'rows': 6, 'sky_eligible_rows': 6, 'external_eligible_rows': 4,
              'default_band': 'GaiaG' if gaia else 'JohnsonV',
              'cache_magnitude_columns': {'GaiaG': 'phot_g_mean_mag'} if gaia else {'JohnsonV': 'v_mag'},
              'cache_absolute_magnitude_columns': {'GaiaG': 'absolute_g_mag'} if gaia else {'JohnsonV': 'absolute_v_mag'}}
    return source, directions


class ViewerCatalogueTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.source, self.directions = cache_fixture(self.root)
        hip, _ = cache_fixture(self.root, 'hipparcos-1997')
        self.collection = self.root/'catalogues.json'
        self.sources = {'legacy': {'kind': 'legacy-json'}, 'gaia-dr4': self.source, 'hipparcos-1997': hip}
        self.write_collection()

    def tearDown(self):
        self.temporary.cleanup()
        bco1.VIEW_MODE = 'external'
        bco1.INFO_HIT_ZONES = []
        bco1.UI_FONTS.clear()
        bco1.UI_LAYOUT.clear()
        pygame.quit()

    def write_collection(self):
        self.collection.write_text(json.dumps({'format': 'starmaps.catalogue-collection', 'version': 1,
                                               'active_app_default': 'legacy', 'sources': self.sources}))

    def test_sky_is_complete_uncapped_and_keeps_held_distances_missing(self):
        c = load_imported_catalogue('gaia-dr4', self.collection)
        scene = c.scene('sky', .01, 1)
        self.assertEqual(list(scene.rows[:, SIndex.HIP]), [9007199254740993, 9007199254740995, 6])
        self.assertEqual(scene.eligible, 3)
        self.assertFalse(scene.capped)
        self.assertTrue(np.isnan(scene.rows[1, SIndex.DISTANCE_PARSECS]))
        self.assertTrue(np.all(np.isnan(scene.rows[1, SIndex.Dx:SIndex.Dz+1].astype(float))))
        self.assertEqual(scene.rows[1, SIndex.PARALLAX_MAS], -2.)
        self.assertEqual(scene.rows[1, SIndex.SOURCE_REFERENCE], 'Gaia DR4 9007199254740995')
        self.assertTrue(np.all(scene.rows[:, SIndex.STAR_TYPE] == -1))
        self.assertTrue(np.all(np.isnan(scene.rows[:, SIndex.NUM_EXOs].astype(float))))
        self.assertEqual((scene.band, scene.epoch), ('G', 'J2017.5 TCB'))
        self.assertIs(c.scene('sky', 1000, 1000), scene)

    def test_external_radius_precedes_budget_and_sky_only_never_enters(self):
        c = load_imported_catalogue('gaia-dr4', self.collection)
        scene = c.scene('external', 5, 2)
        self.assertEqual(scene.eligible, 3)
        self.assertTrue(scene.capped)
        self.assertEqual(list(scene.rows[:, SIndex.HIP]), [9007199254740993, 99998])
        self.assertEqual(set(c.scene('external', float('inf'), 100).rows[:, SIndex.HIP]),
                         {99998, 9007199254740993, 6, 7})
        self.assertEqual(c.scene('external', 1, 100).rows.shape, (0, SIndex.SPECTRAL_NOTE + 1))
        positions = scene.rows[:, SIndex.Dx:SIndex.Dz+1].astype(float)
        directions = scene.rows[:, SIndex.SKY_X:SIndex.SKY_Z+1].astype(float)
        np.testing.assert_allclose(positions, directions * scene.rows[:, SIndex.DISTANCE_PARSECS].astype(float)[:, None], atol=1e-13)

    def test_projection_matches_independent_equatorial_gnomonic_coordinates(self):
        rows = load_imported_catalogue('gaia-dr4', self.collection).scene('sky', 2, 1).rows
        rotation = sky_view_rotation(84, -2)
        for row in rows:
            rotated = rotation @ row[SIndex.SKY_X:SIndex.SKY_Z+1].astype(float)
            actual = bco1.project_sky_direction(rotated, 400, (800, 400))
            ra, dec = np.radians([float(row[SIndex.RA_DEGREES]), float(row[SIndex.DEC_DEGREES])])
            ra0, dec0 = np.radians([84, -2])
            depth = np.sin(dec0)*np.sin(dec) + np.cos(dec0)*np.cos(dec)*np.cos(ra-ra0)
            expected = (800-400*np.cos(dec)*np.sin(ra-ra0)/depth,
                        400-400*(np.cos(dec0)*np.sin(dec)-np.sin(dec0)*np.cos(dec)*np.cos(ra-ra0))/depth)
            np.testing.assert_allclose(actual, expected, atol=1e-10)

    def test_hipparcos_keeps_native_v_epoch_and_does_not_invent_raw_parallax(self):
        c = load_imported_catalogue('hipparcos-1997', self.collection)
        scene = c.scene('external', 5, 10)
        self.assertEqual((scene.band, scene.epoch), ('V', 'J1991.25 TT'))
        self.assertTrue(np.all(np.isnan(scene.rows[:, SIndex.PARALLAX_MAS].astype(float))))
        self.assertEqual(scene.rows[0, SIndex.SOURCE_REFERENCE], 'HIP 99998')

    def test_incomplete_or_corrupted_cache_is_rejected(self):
        self.source['rows'] += 1
        self.write_collection()
        with self.assertRaisesRegex(ValueError, 'Incomplete cache'):
            load_imported_catalogue('gaia-dr4', self.collection)
        with (Path(self.source['cache'])/'stars.arrow').open('ab') as stream:
            stream.write(b'corrupted')
        with self.assertRaisesRegex(ValueError, 'integrity check'):
            load_imported_catalogue('gaia-dr4', self.collection)

    def test_wrong_units_are_rejected(self):
        other = self.root/'bad'
        other.mkdir()
        source, _ = cache_fixture(other, bad_unit=True)
        self.sources['gaia-dr4'] = source
        self.write_collection()
        with self.assertRaisesRegex(ValueError, 'unit for position_x_pc'):
            load_imported_catalogue('gaia-dr4', self.collection)

    def test_external_boundary_membership_uses_native_distance_without_rotation_roundoff(self):
        pygame.init()
        canvas = pygame.display.set_mode((1280, 800))
        bco1.UI_LAYOUT.clear()
        bco1.refresh_ui_layout(1280, 800)
        rows = load_imported_catalogue('hipparcos-1997', self.collection).scene('external', 2, 100).rows
        # Deliberately move XYZ by less than a floating-point rounding error at this radius.
        rows[:, SIndex.Dx:SIndex.Dz+1] = rows[:, SIndex.Dx:SIndex.Dz+1].astype(float) * (1 + 1e-14)
        atlas = [[pygame.Surface((3, 3))] for _ in range(int(np.max(bco1.indices)) + 1)]
        controls = bco1.initialise_control_varaiables()
        scene = bco1.build_star_scene(controls, canvas, [atlas]*7, rows)
        _, group, sprites, sun, _, _, dist_sq, *rest = scene
        visible, _ = bco1.update_visibility(group, 2, bco1.CustomSpriteGroup(), 3,
                                            scene[-1], dist_sq, sprites)
        fallback, _ = bco1.update_visibility(group, 2, bco1.CustomSpriteGroup(), 3)
        self.assertEqual(len(visible), 1)
        self.assertEqual(len(fallback), 1)
        self.assertEqual(sprites[0].HIP, 99998)
        self.assertFalse(sprites[0].is_reference_sun)
        self.assertEqual(sprites[0].StarType, -1)
        self.assertTrue(sun.is_reference_sun)

    def test_failed_or_pending_load_keeps_current_catalogue(self):
        rows = np.empty((0, 30), dtype=object)
        library = ViewerCatalogues(rows, self.collection)
        try:
            self.assertEqual(library.active, 'legacy')
            future = Future()
            with patch.object(library.executor, 'submit', return_value=future):
                library.request('gaia-dr4')
            library.poll()
            self.assertEqual(library.active, 'legacy')
            future.set_exception(ValueError('bad checksum'))
            library.poll()
            self.assertEqual(library.active, 'legacy')
            self.assertIn('bad checksum', library.error)
            self.assertIs(library.scene('sky', 2).rows, rows)
        finally:
            library.close()

    def test_actual_viewer_switches_all_sources_in_both_views_without_moving_camera(self):
        pygame.init()
        pygame.display.set_mode((1280, 800))
        bco1.UI_LAYOUT.clear()
        bco1.refresh_ui_layout(1280, 800)
        gaia = load_imported_catalogue('gaia-dr4', self.collection)
        hip = load_imported_catalogue('hipparcos-1997', self.collection)
        legacy = bco1.load_custom_star_data(bco1.DEFAULT_DATA_FILE)
        library = ViewerCatalogues(legacy, self.collection, max_stars=2)
        library.loaded.update({'gaia-dr4': gaia, 'hipparcos-1997': hip})
        captures, draws, orientations = [], [], []
        original_rotate = bco1.rotate_points_numba
        original_draw = bco1.CustomSpriteGroup.draw

        def initialize():
            for key in (pygame.K_1, pygame.K_h):
                pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=key))
            return pygame.display.get_surface(), pygame.time.Clock(), 800

        def rotate(points, quaternion):
            orientations.append(quaternion.copy())
            return original_rotate(points, quaternion)

        def draw(group, surface):
            draws.append([s for s in group if not s.is_reference_sun])
            original_draw(group, surface)

        def flip():
            captures.append((library.active, bco1.VIEW_MODE, bco1.SKY_FOV_DEG, bco1.observerPOS))
            sequence = [pygame.K_F2, pygame.K_F3, pygame.K_n, pygame.K_F2, pygame.K_F1]
            if len(captures) <= len(sequence):
                key = sequence[len(captures)-1]
                if key == pygame.K_F2 and len(captures) == 1:
                    # Exercise the actual on-screen selector as well as function keys.
                    pos = bco1.UI_LAYOUT['catalogue_rects']['hipparcos-1997'].center
                    pygame.event.post(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=pos))
                else:
                    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=key))
                # Re-centering Orion must also preserve the comparison direction,
                # even when the new catalogue lacks the bright outline members.
                pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_h))
            else:
                pygame.event.post(pygame.event.Event(pygame.QUIT))

        with patch.object(bco1, 'ViewerCatalogues', return_value=library), \
             patch.object(bco1, 'initialize_pygame', initialize), \
             patch.object(bco1, 'load_custom_star_data', return_value=legacy), \
             patch.object(bco1, 'rotate_points_numba', rotate), \
             patch.object(bco1.CustomSpriteGroup, 'draw', draw), \
             patch.object(pygame.display, 'flip', flip), patch.object(bco1, 'PROFILE_UI', False):
            bco1.main(collection=self.collection)
        self.assertEqual([(source, view) for source, view, _, _ in captures],
                         [('legacy', 'external'), ('hipparcos-1997', 'external'), ('gaia-dr4', 'external'),
                          ('gaia-dr4', 'sky'), ('hipparcos-1997', 'sky'), ('legacy', 'sky')])
        for quaternion in orientations:
            np.testing.assert_allclose(quaternion, orientations[0], atol=1e-12)
        self.assertTrue(all(fov == 60 and observer == (0, 0, 0) for _, _, fov, observer in captures))
        self.assertEqual({int(s.HIP) for s in draws[2]}, {99998, 9007199254740993})
        self.assertEqual({int(s.HIP) for s in draws[3]}, {9007199254740993, 9007199254740995, 6})
        held = next(s for s in draws[3] if s.HIP == 9007199254740995)
        self.assertFalse(held.DistanceKnown)
        self.assertIn('Gaia DR4 9007199254740995', held.info)
        self.assertEqual(len(draws[-1]), 8390)


if __name__ == '__main__':
    unittest.main()
