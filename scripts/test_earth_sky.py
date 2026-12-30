#!/usr/bin/env python3
"""Check observer/date/topocentric behaviour against the existing local inputs."""
import json
from datetime import datetime, timezone
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from starmaps.earth_sky import build
from starmaps.sky_registry import DEFAULT


class EarthSkyTests(unittest.TestCase):
    def test_all_88_figures_have_native_directions_and_colours(self):
        data=json.loads((DEFAULT/"patterns.json").read_text())
        figures=[p for p in data["patterns"] if p["id"]!="big-dipper"]
        self.assertEqual(len(figures),88)
        self.assertEqual(len({v["source_id"] for p in figures for v in p["vertices"]}),746)
        betelgeuse=next(v for p in figures if p["id"]=="ori" for v in p["vertices"] if v["source_id"]=="27989")
        self.assertEqual(betelgeuse["rgb"],[255,100,12])
        self.assertTrue(all(v.get("rgb") is not None for p in figures for v in p["vertices"]))

    def test_moon_uses_real_observer_location_instead_of_geocentric_direction(self):
        dublin=build(53.3498,-6.2603,utc="2026-12-26T21:00:00")
        sydney=build(-33.8688,151.2093,utc="2026-12-26T21:00:00")
        def angle(body):
            a=np.array(next(b["cirs_direction"] for b in dublin["bodies"] if b["id"]==body))
            b=np.array(next(b["cirs_direction"] for b in sydney["bodies"] if b["id"]==body))
            return np.degrees(np.arccos(np.clip(a@b,-1,1)))
        self.assertGreater(angle("moon"),.1)
        self.assertLess(angle("sun"),.02)
        self.assertEqual({b["id"] for b in dublin["bodies"]},{"sun","moon","mercury","venus","mars","jupiter","saturn","uranus","neptune"})

    def test_now_means_current_utc_and_epoch_changes_the_sky(self):
        now=build(53.3498,-6.2603)
        self.assertLess(abs(now["unix_seconds"]-datetime.now(timezone.utc).timestamp()),10)
        early=build(53.3498,-6.2603,utc="2026-12-26T20:00:00")
        late=build(53.3498,-6.2603,utc="2026-12-26T23:00:00")
        moon_a=next(b for b in early["bodies"] if b["id"]=="moon")
        moon_b=next(b for b in late["bodies"] if b["id"]=="moon")
        self.assertGreater(abs(moon_a["azimuth_deg"]-moon_b["azimuth_deg"]),10)

    def test_bad_locations_and_unsupported_dates_are_rejected(self):
        for lat,lon in [(91,0),(0,181),(float("nan"),0)]:
            with self.assertRaises(ValueError):build(lat,lon)
        with self.assertRaises(ValueError):build(53,-6,utc="2200-01-01T00:00:00")


if __name__=="__main__":unittest.main(verbosity=2)
