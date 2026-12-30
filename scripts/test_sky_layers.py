#!/usr/bin/env python3
"""Data acceptance checks against the original native catalogues. No writes to them."""
import csv
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import pyarrow.parquet as pq
from astropy.coordinates import SkyCoord
import astropy.units as u

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from starmaps import sky_layers
from starmaps.sky_registry import DEFAULT, connect


class SkyProducts(unittest.TestCase):
    def test_exact_native_identity_sets_and_unknown_distances(self):
        with connect() as db:
            planets = db.execute("SELECT source_id FROM layers.sky_objects WHERE kind='exoplanet'").fetchnumpy()["source_id"]
            galaxies = db.execute("SELECT source_id FROM layers.sky_objects WHERE kind='galaxy'").fetchnumpy()["source_id"]
            self.assertEqual(set(planets), set(pq.read_table(sky_layers.PLANETS, columns=["pl_name"])["pl_name"].to_pylist()))
            with sky_layers.HECATE.open() as stream:
                self.assertEqual(set(galaxies), {str(int(r["PGC"])) for r in csv.DictReader(stream)})
            self.assertEqual(db.execute("SELECT count(*) FROM layers.sky_objects WHERE kind='exoplanet' AND distance_pc IS NULL").fetchone()[0], 28)
            self.assertEqual(db.execute("SELECT count(*) FROM layers.sky_objects WHERE kind='galaxy' AND distance_pc IS NULL").fetchone()[0], 13)
            self.assertEqual(db.execute("SELECT count(*),count(DISTINCT planet_name) FROM layers.planet_host_links").fetchone(), (7041, 6077))
            self.assertEqual(len(db.execute("DESCRIBE layers.planet_measurements").fetchall()), 704)

    def test_galactic_conversion_matches_independent_astropy(self):
        for longitude, latitude in [(0, 0), (90, 0), (232.16, -24.9), (0, 90)]:
            ra, dec = sky_layers.galactic_angles(longitude, latitude)
            expected = SkyCoord(l=longitude*u.deg, b=latitude*u.deg, frame="galactic").icrs
            measured = SkyCoord(ra=ra*u.deg, dec=dec*u.deg)
            self.assertLess(expected.separation(measured).arcsec, .00001)

    def test_catalogue_provenance_and_source_preservation(self):
        manifest = json.loads((DEFAULT / "manifest.json").read_text())
        self.assertEqual(manifest["completed_stage"], 5)
        for path, digest in manifest["original_catalogues_sha256"].items():
            self.assertEqual(sky_layers.sha256(path), digest, path)
        graph = json.loads((DEFAULT / "patterns.json").read_text())
        for pattern in graph["patterns"]:
            edges = {tuple(sorted(e)) for e in pattern["edges"]}
            self.assertEqual(len(edges), len(pattern["edges"]))
            self.assertTrue(all(a != b for a, b in edges))
            vertices = {v["source_id"] for v in pattern["vertices"]}
            self.assertTrue(all(a in vertices and b in vertices for a, b in edges))

    def test_failed_publication_keeps_previous_generation(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "v1"
            sky_layers.publish(output, through=1)
            previous = output.resolve()
            with patch.object(sky_layers, "patterns", side_effect=ValueError("invalid input")):
                with self.assertRaisesRegex(ValueError, "invalid input"):
                    sky_layers.publish(output, through=2)
            self.assertEqual(output.resolve(), previous)
            self.assertEqual(json.loads((output / "manifest.json").read_text())["completed_stage"], 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
