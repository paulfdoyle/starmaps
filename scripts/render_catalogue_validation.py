#!/usr/bin/env python3
"""Exercise real catalogue switches in both views; save images and a completeness audit."""

import hashlib
import json
import os
os.environ['SDL_VIDEODRIVER'] = 'dummy'
os.environ['SDL_AUDIODRIVER'] = 'dummy'

from pathlib import Path
import random
import sys
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src'))

import numpy as np
import pyarrow as pa
import pyarrow.ipc as ipc
import pygame
from starmaps import bco1
from starmaps.catalogue_sources import load_collection
from starmaps.hipparcos_download import file_sha256


def imported_membership(source, view):
    """Independent cache membership, before any sprite conversion."""
    result = set()
    mag_column = source['cache_magnitude_columns'][source['default_band']]
    with pa.memory_map(str(Path(source['cache'])/'stars.arrow'), 'r') as stream:
        reader = ipc.open_file(stream)
        for i in range(reader.num_record_batches):
            batch = reader.get_batch(i)
            columns = {name: batch.column(batch.schema.get_field_index(name)).to_numpy(zero_copy_only=False)
                       for name in ('source_numeric_id', 'sky_eligible', 'external_eligible', mag_column, 'distance_pc')}
            if view == 'sky':
                mask = columns['sky_eligible'] & np.isfinite(columns[mag_column]) & (columns[mag_column] <= 6.5)
            else:
                mask = columns['external_eligible'] & (columns['distance_pc'] <= 100)
                # The renderer's default external cap ranks within the selected radius.
            result.update(int(value) for value in columns['source_numeric_id'][mask])
    return result


def main():
    random.seed(0)
    output = ROOT/'assets/images/generated/catalogues'
    output.mkdir(parents=True, exist_ok=True)
    protected = [bco1.DEFAULT_DATA_FILE, ROOT/'data/raw/heasarc_bsc5p.tdat.gz',
                 ROOT/'data/processed/catalogue_sources.json']
    before = {str(path.relative_to(ROOT)): file_sha256(path) for path in protected}
    sources = load_collection()['sources']
    expected = {(name, view): imported_membership(sources[name], view)
                for name in ('hipparcos-1997', 'gaia-dr4') for view in ('external', 'sky')}
    stages = [('legacy', 'external', 'current_external', (pygame.K_n, pygame.K_h)),
              ('legacy', 'sky', 'current_sky', (pygame.K_F2,)),
              ('hipparcos-1997', 'sky', 'hipparcos_sky', (pygame.K_F3,)),
              ('gaia-dr4', 'sky', 'gaia_sky', (pygame.K_n,)),
              ('gaia-dr4', 'external', 'gaia_external', (pygame.K_F2,)),
              ('hipparcos-1997', 'external', 'hipparcos_external', (pygame.K_F1,)),
              ('legacy', 'external', 'current_external_restored', ())]
    latest = {}
    frames = []
    deadline = time.monotonic() + 90
    original_controls = bco1.draw_catalogue_controls
    original_draw = bco1.CustomSpriteGroup.draw
    original_rotate = bco1.rotate_points_numba

    def initialize():
        pygame.init()
        screen = pygame.display.set_mode((1600, 1000))
        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_4))
        return screen, pygame.time.Clock(), 1000

    def controls(canvas, catalogues):
        latest['catalogues'] = catalogues
        original_controls(canvas, catalogues)

    def rotate(points, quaternion):
        latest['quaternion'] = quaternion.copy()
        return original_rotate(points, quaternion)

    def draw(group, surface):
        latest['sprites'] = [s for s in group if not s.is_reference_sun]
        original_draw(group, surface)

    def flip():
        if time.monotonic() > deadline:
            raise TimeoutError('Catalogue rendering validation timed out')
        library = latest['catalogues']
        if library.error:
            raise RuntimeError(library.error)
        source, view, filename, keys = stages[len(frames)]
        if library.pending or library.active != source or bco1.VIEW_MODE != view:
            return
        screen = pygame.display.get_surface()
        sprites = latest['sprites']
        ids = {int(s.HIP) for s in sprites}
        if (source, view) in expected:
            eligible = expected[source, view]
            if view == 'sky' or len(eligible) <= library.max_stars:
                assert ids == eligible, (source, view, len(ids), len(eligible))
            else:
                assert ids <= eligible and len(ids) == library.max_stars
            if view == 'external':
                assert all(s.DistanceKnown for s in sprites)
        if len(frames) >= 2:
            np.testing.assert_allclose(latest['quaternion'], frames[1]['quaternion'], atol=1e-12)
        path = output/(filename+'.png')
        pygame.image.save(screen, path)
        viewport = bco1.get_sky_viewport(screen) if view == 'sky' else screen.get_rect()
        frames.append({'catalogue': source, 'view': view, 'image': str(path.relative_to(ROOT)),
                       'scene_records': len(ids), 'sky_only_records': sum(not s.DistanceKnown for s in sprites),
                       'on_screen_glyphs': sum(viewport.collidepoint(s.pos_2d) for s in sprites),
                       'quaternion': latest['quaternion'].tolist(), 'fov_deg': bco1.SKY_FOV_DEG,
                       'observer': bco1.observerPOS,
                       'id_sha256': hashlib.sha256(''.join(f'{value}\n' for value in sorted(ids)).encode()).hexdigest()})
        print(f'{filename}: {len(ids):,} records, {frames[-1]["on_screen_glyphs"]:,} on screen', flush=True)
        if len(frames) == len(stages):
            pygame.event.post(pygame.event.Event(pygame.QUIT))
        else:
            for key in keys:
                pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=key))

    try:
        with patch.object(bco1, 'initialize_pygame', initialize), \
             patch.object(pygame.display, 'flip', flip), patch.object(bco1, 'PROFILE_UI', False), \
             patch.object(bco1, 'draw_catalogue_controls', controls), \
             patch.object(bco1.CustomSpriteGroup, 'draw', draw), \
             patch.object(bco1, 'rotate_points_numba', rotate):
            bco1.main()
    finally:
        if 'catalogues' in latest:
            latest['catalogues'].close()
        pygame.quit()
    after = {str(path.relative_to(ROOT)): file_sha256(path) for path in protected}
    assert before == after, 'Viewer changed protected catalogue inputs'
    assert len(frames) == len(stages)
    report = {'status': 'verified_real_cache_render_switching', 'radius_pc': 100, 'max_external_sprites': 20000,
              'sky_membership': 'All cache sky_eligible records with finite native magnitude <=6.5; no sprite cap',
              'comparison': 'Native epochs and bands retained; no physical crossmatch or epoch propagation',
              'unchanged_inputs': before, 'frames': frames}
    (output/'report.json').write_text(json.dumps(report, indent=2)+'\n')
    print(output/'report.json')


if __name__ == '__main__':
    main()
