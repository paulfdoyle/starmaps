#!/usr/bin/env python3
"""Compare pinned Orion measurements and capture independent projection checks."""

import argparse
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
import pygame
from starmaps import bco1
from starmaps.hipparcos_download import file_sha256
from starmaps.orion_review import OUTLINE, REVIEW_DIR, analytic_projection, clean, review
from starmaps.viewer_catalogues import SIndex


def capture(report, output):
    random.seed(0)
    output.mkdir(parents=True, exist_ok=True)
    catalogue_ids = ['legacy', 'hipparcos-1997', 'gaia-dr4']
    states = [(source, pose, yaw, fov) for source in catalogue_ids
              for pose, yaw, fov in [('base', 0, 60), ('turned', 15, 60), ('zoomed', 15, 54)]]
    latest, frames, base_images = {}, [], {}
    original_controls, original_draw = bco1.draw_catalogue_controls, bco1.CustomSpriteGroup.draw
    deadline = time.monotonic() + 120

    def initialize():
        pygame.init()
        bco1.UI_LAYOUT.clear()
        screen = pygame.display.set_mode((1600, 1000))
        for key in (pygame.K_n, pygame.K_h):
            pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=key))
        return screen, pygame.time.Clock(), 1000

    def controls(canvas, catalogues):
        latest['catalogues'] = catalogues
        original_controls(canvas, catalogues)

    def draw(group, surface):
        latest['sprites'] = [s for s in group if not s.is_reference_sun]
        original_draw(group, surface)

    def flip():
        if time.monotonic() > deadline: raise TimeoutError('Orion captures timed out')
        source, pose, yaw, fov = states[len(frames)]
        library = latest['catalogues']
        if library.error: raise ValueError(library.error)
        if library.pending or library.active != source or bco1.VIEW_MODE != 'sky': return
        assert bco1.SKY_FOV_DEG == fov and bco1.observerPOS == (0, 0, 0)
        screen = pygame.display.get_surface()
        viewport = bco1.get_sky_viewport(screen)
        focal = max(viewport.size)/(2*np.tan(np.radians(fov/2)))
        rows = library.scene('sky', 2).rows
        rows_by_id = {int(row[SIndex.HIP]): row for row in rows}
        sprites = [s for s in latest['sprites'] if s.ConstellationAbbr == 'Ori']
        selected = [rows_by_id[int(s.HIP)] for s in sprites]
        ra = np.radians([float(row[SIndex.RA_DEGREES]) for row in selected])
        dec = np.radians([float(row[SIndex.DEC_DEGREES]) for row in selected])
        ra0, dec0 = np.radians([84., -2.])
        # Equatorial camera coordinates, then an independent head turn about
        # camera north. Neither the Galactic transform nor quaternions are used.
        x = -np.cos(dec)*np.sin(ra-ra0)
        y = -(np.cos(dec0)*np.sin(dec)-np.sin(dec0)*np.cos(dec)*np.cos(ra-ra0))
        z = np.sin(dec0)*np.sin(dec)+np.cos(dec0)*np.cos(dec)*np.cos(ra-ra0)
        turn = np.radians(yaw)
        xx, zz = np.cos(turn)*x-np.sin(turn)*z, np.sin(turn)*x+np.cos(turn)*z
        expected = np.column_stack((viewport.centerx+focal*xx/zz, viewport.centery+focal*y/zz))
        actual = np.asarray([s.pos_2d for s in sprites])
        centers = np.asarray([s.rect.center for s in sprites])
        errors = np.linalg.norm(actual-expected, axis=1)
        pixel_errors = np.linalg.norm(centers-expected, axis=1)
        assert np.all(zz > .01) and float(errors.max()) < 1e-8
        assert float(pixel_errors.max()) <= np.sqrt(.5)+1e-8
        assert len(sprites) == report['native_boundary_bright_counts'][source]
        pixels = pygame.surfarray.array3d(screen)
        visible = [s for s in sprites if viewport.inflate(-2, -2).collidepoint(s.rect.center)]
        assert all(np.any(pixels[s.rect.centerx, s.rect.centery] > bco1.UI_STYLE['bg']) for s in visible)
        named = []
        for target in report['named_targets']:
            if source == 'gaia-dr4':
                candidate = target['gaia_candidate']
                star_id = candidate['record']['source_numeric_id'] if candidate['associated_within_2_arcsec'] else None
            else: star_id = target['hip']
            matches = [s for s in sprites if s.HIP == star_id]
            if matches:
                s = matches[0]
                row = rows_by_id[int(s.HIP)]
                # The actual glyph bucket must be driven by native apparent
                # magnitude, including for all distance-held records.
                bucket = int(bco1.indices[np.argmin(np.abs(bco1.mags-(float(row[SIndex.MAGNITUDE])-2)))])
                assert s.magindex == bucket
                named.append({'name': target['name'], 'id': int(s.HIP), 'magnitude': float(row[SIndex.MAGNITUDE]),
                              'position': list(s.pos_2d), 'bucket': s.magindex, 'glyph_width_px': s.image.get_width(),
                              'spectral_class': s.StarType, 'distance_known': s.DistanceKnown})
        path = output/f'{source}-{pose}.png'
        pygame.image.save(screen, path)
        if pose == 'base':
            base_images[source] = (screen.copy(), viewport.copy(), named)
        frames.append({'catalogue': source, 'pose': pose, 'head_turn_deg': yaw, 'fov_deg': fov,
                       'orion_records_checked': len(sprites), 'visible_glyph_centers_checked': len(visible),
                       'max_projection_error_px': float(errors.max()), 'max_raster_rounding_error_px': float(pixel_errors.max()),
                       'named_glyphs': named, 'image': str(path.relative_to(ROOT))})
        print(f'{source} {pose}: {len(sprites)} Orion directions, error {errors.max():.2g} px', flush=True)
        if pose == 'base': keys = [pygame.K_RIGHT]*15
        elif pose == 'turned': keys = [pygame.K_LEFTBRACKET]
        elif source == 'legacy': keys = [pygame.K_F2, pygame.K_h, pygame.K_BACKSLASH]
        elif source == 'hipparcos-1997': keys = [pygame.K_F3, pygame.K_h, pygame.K_BACKSLASH]
        else: keys = [None]
        for key in keys:
            pygame.event.post(pygame.event.Event(pygame.QUIT) if key is None else pygame.event.Event(pygame.KEYDOWN, key=key))

    protected = {str(bco1.DEFAULT_DATA_FILE): file_sha256(bco1.DEFAULT_DATA_FILE),
                 str(ROOT/'data/processed/catalogue_sources.json'): file_sha256(ROOT/'data/processed/catalogue_sources.json')}
    try:
        with patch.object(bco1, 'initialize_pygame', initialize), patch.object(pygame.display, 'flip', flip), \
             patch.object(bco1, 'PROFILE_UI', False), patch.object(bco1, 'draw_catalogue_controls', controls), \
             patch.object(bco1.CustomSpriteGroup, 'draw', draw):
            bco1.main()
    finally:
        if 'catalogues' in latest: latest['catalogues'].close()
    assert len(frames) == len(states)
    assert all(file_sha256(path) == checksum for path, checksum in protected.items())
    # This figure consists of actual rendered pixels with labelled annotations;
    # crosses identify unavailable sources, never fabricated replacement glyphs.
    pygame.font.init()
    figure = pygame.Surface((3*650, 735))
    figure.fill(bco1.UI_STYLE['bg'])
    font = pygame.font.Font(None, 24)
    small = pygame.font.Font(None, 21)
    labels = {'legacy': 'Current / V / J2000 assumed', 'hipparcos-1997': 'Hipparcos / V / J1991.25',
              'gaia-dr4': 'Gaia main sample / G / J2017.5'}
    offsets = {27989: (-110, -28), 25336: (15, -28), 24436: (15, 10), 27366: (-70, 10),
               25930: (15, -45), 26311: (-110, -30), 26727: (-100, 8)}
    for column, source in enumerate(catalogue_ids):
        screen, viewport, named = base_images[source]
        crop = pygame.Rect(0, 0, 640, 620)
        crop.center = viewport.center
        canvas = screen.subsurface(crop).copy()
        by_name = {s['name']: s for s in named}
        for hip_id, name in OUTLINE.items():
            found = by_name.get(name)
            if found: position = found['position']
            else:
                target = next(t for t in report['named_targets'] if t['hip'] == hip_id)
                r = target['separate_gaia_bright_product']
                position = analytic_projection([r['ra_deg']], [r['dec_deg']], 84, -2,
                                               max(viewport.size)/(2*np.tan(np.radians(30))), viewport.center)[0][0]
            x, y = round(position[0]-crop.x), round(position[1]-crop.y)
            colour = (230, 235, 244) if found else (255, 190, 90)
            if not found:
                pygame.draw.line(canvas, colour, (x-5, y-5), (x+5, y+5), 1)
                pygame.draw.line(canvas, colour, (x-5, y+5), (x+5, y-5), 1)
            dx, dy = offsets[hip_id]
            canvas.blit(small.render(name, True, colour), (x+dx, y+dy))
        figure.blit(font.render(labels[source], True, (230, 235, 244)), (column*650+8, 15))
        figure.blit(canvas, (column*650+5, 50))
    figure.blit(small.render('Same camera, zoom, pixel scale and brightness offset. Crops of the real viewer; labels are annotations.',
                            True, (210, 220, 230)), (15, 685))
    figure.blit(small.render('Orange crosses: primary absent from acquired Gaia main sample; separate VBS positions shown only as references.',
                            True, (255, 190, 90)), (15, 710))
    pygame.image.save(figure, output/'orion-comparison.png')
    pygame.quit()
    return clean({'status': 'verified_native_orion_projection_and_glyphs', 'frames': frames, 'unchanged_inputs': protected})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--skip-render', action='store_true')
    args = parser.parse_args()
    report = review()
    REVIEW_DIR.mkdir(parents=True, exist_ok=True)
    (REVIEW_DIR/'analysis.json').write_text(json.dumps(report, indent=2, allow_nan=False)+'\n')
    if not args.skip_render:
        rendering = capture(report, ROOT/'assets/images/generated/orion-comparison')
        (REVIEW_DIR/'rendering.json').write_text(json.dumps(rendering, indent=2, allow_nan=False)+'\n')
    print(REVIEW_DIR/'analysis.json')


if __name__ == '__main__':
    main()
