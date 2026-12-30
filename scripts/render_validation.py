#!/usr/bin/env python3
"""Capture both views, a camera turn and mouse look through the headless main loop."""

import os
os.environ['SDL_VIDEODRIVER'] = 'dummy'
os.environ['SDL_AUDIODRIVER'] = 'dummy'

import random
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

import pygame
from starmaps import bco1


def main():
    random.seed(0)
    output = ROOT / 'assets/images/generated'
    output.mkdir(parents=True, exist_ok=True)
    frames = []

    def initialize():
        pygame.init()
        screen = pygame.display.set_mode((1600, 1000))
        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_9))
        return screen, pygame.time.Clock(), 1000

    def flip():
        screen = pygame.display.get_surface()
        if not frames:
            path = output / 'external.png'
            for key in (pygame.K_n, pygame.K_h):
                pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=key))
        elif len(frames) == 1:
            path = output / 'sun_sky_orion.png'
            # Magnified crop of the actual rendered pixels, with no reprojection.
            cx, cy = bco1.get_canvas_center(screen)
            crop = screen.subsurface(pygame.Rect(int(cx) - 200, int(cy) - 200, 400, 400))
            pygame.image.save(pygame.transform.scale(crop, (900, 900)), output / 'sun_sky_orion_detail.png')
            for _ in range(15):
                pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RIGHT))
        elif len(frames) == 2:
            path = output / 'sun_sky_orion_turned.png'
            cx, cy = bco1.get_canvas_center(screen)
            for event in [pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(cx, cy)),
                          pygame.event.Event(pygame.MOUSEMOTION, pos=(cx + 100, cy - 40), buttons=(1, 0, 0)),
                          pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=(cx + 100, cy - 40))]:
                pygame.event.post(event)
        else:
            path = output / 'sun_sky_orion_dragged.png'
            pygame.event.post(pygame.event.Event(pygame.QUIT))
        pygame.image.save(screen, path)
        frames.append(path)

    with patch.object(bco1, 'initialize_pygame', initialize), \
         patch.object(pygame.display, 'flip', flip), patch.object(bco1, 'PROFILE_UI', False):
        bco1.main()
    for path in frames:
        print(path.relative_to(ROOT))


if __name__ == '__main__':
    main()
