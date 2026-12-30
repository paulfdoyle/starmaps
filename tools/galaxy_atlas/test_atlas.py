"""Run: .venv/bin/python -m unittest discover -s tools/galaxy_atlas -p 'test_*.py'."""

import csv
import json
import math
import sqlite3
import tempfile
import threading
import unittest
from unittest import mock
import urllib.error
import urllib.request
from contextlib import closing
from http.server import ThreadingHTTPServer
from pathlib import Path

from atlas import handler_for, verify
from catalogue import DEFAULT_DATA, ROOT, SCHEMA, candidates, image_request, inspect_image, normalized, read_payload, xyz, sha256, build, download, SurveyBackoff
from enrichment import decode_type, parse_rc3
from image_sources import REFERENCE_IMAGES


class CoordinateTests(unittest.TestCase):
    def test_equatorial_cardinal_directions_and_poles(self):
        for ra, dec, distance, expected in [
            (0, 0, 4, (4, 0, 0)), (90, 0, 5, (0, 5, 0)),
            (180, 0, 6, (-6, 0, 0)), (0, 90, 7, (0, 0, 7)),
            (270, -90, 8, (0, 0, -8)),
        ]:
            for actual, wanted in zip(xyz(ra, dec, distance), expected):
                self.assertAlmostEqual(actual, wanted, places=10)

    def test_distance_is_never_invented_or_accepted_when_invalid(self):
        for args in [(0, 0, 0), (0, 0, -1), (360, 0, 1), (0, 91, 1), (0, 0, math.nan)]:
            with self.assertRaises(ValueError):
                xyz(*args)


class ImportTests(unittest.TestCase):
    def setUp(self):
        # Test data lives under datasets, as required by the repository guidelines.
        folder = ROOT / "datasets" / "galaxy_atlas-test-fixtures"
        folder.mkdir(exist_ok=True)
        self.temporary = tempfile.TemporaryDirectory(dir=folder)
        self.addCleanup(self.temporary.cleanup)
        self.path = Path(self.temporary.name)
        self.row = {"PGC": "123", "OBJNAME": "NGC0001", "RA": "90", "DEC": "0", "D": "10", "R1": "3", "BT": "10", "DMETHOD": "N", "NDIST": "5", "T": "4"}

    def test_sample_selection_excludes_missing_or_velocity_only_distances(self):
        rows = [self.row, {**self.row, "PGC": "124", "D": ""},
                {**self.row, "PGC": "125", "DMETHOD": "Z"},
                {**self.row, "PGC": "126", "R1": "4"},
                {**self.row, "PGC": "127", "D": "NaN"}]
        path = self.path / "catalogue.csv"
        with path.open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=self.row)
            writer.writeheader()
            writer.writerows(rows)
        self.assertEqual([r["PGC"] for r in candidates(path)], ["126", "123"])

    def test_angular_radius_is_doubled_when_framing_images(self):
        url, fov = image_request(self.row)
        self.assertAlmostEqual(fov, 0.14)  # 6 arcmin full diameter × 1.4 margin.
        self.assertIn("pixscale=0.98437500", url)

    def test_local_group_priorities_survive_distance_and_name_selection(self):
        rows = [self.row, {**self.row,'PGC':'17223','OBJNAME':'ESO056-115','D':'0.0499'},
                {**self.row,'PGC':'3085','OBJNAME':'NGC0292','D':'0.0615'},
                {**self.row,'PGC':'9999','D':'0.05'}]
        path=self.path/'nearby.csv'
        with path.open('w',newline='') as stream:
            writer=csv.DictWriter(stream,fieldnames=self.row);writer.writeheader();writer.writerows(rows)
        self.assertEqual({int(r['PGC']) for r in candidates(path)},{123,17223,3085})
        self.assertIn('eso1714a',image_request(rows[2])[0])

    def test_rc3_bar_information_is_not_invented_from_numeric_t(self):
        self.assertEqual(decode_type('.SAS3..')['display'],'SA(s)b')
        self.assertEqual(decode_type('.SBS9P.')['bar'],'Strong bar')
        self.assertEqual(decode_type('RSXR4..')['bar'],'Intermediate bar')
        self.assertEqual(decode_type('.E.3...')['display'],'E3')
        self.assertEqual(decode_type('',3.)['bar'],'Unknown')
        self.assertEqual(decode_type('.S..3./')['bar'],'Unknown')
        self.assertFalse(decode_type('.S..3./')['uncertain'])

    def test_native_values_and_unknown_uncertainties_survive_database_roundtrip(self):
        path = self.path / "sample.sqlite3"
        with closing(sqlite3.connect(path)) as db, db:
            db.executescript(SCHEMA)
            db.execute("INSERT INTO metadata VALUES ('count', '1')")
            values = normalized(self.row)
            db.execute("INSERT INTO galaxies VALUES (" + ",".join("?" for _ in values) + ")", values)
            db.execute("INSERT INTO images VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (123, "images/pgc-123.jpg", "https://example.test/image", "abc", "now", "ls-dr10", 0.14, "credit", "license", "policy", "original", "{}"))
        galaxy = read_payload(path)["galaxies"][0]
        self.assertEqual(json.loads(galaxy["native_json"]), self.row)
        self.assertIsNone(galaxy["distance_lo68_mpc"])
        self.assertIsNone(galaxy["distance_error_mpc"])
        self.assertAlmostEqual(galaxy["y_mpc"], 10)
        self.assertAlmostEqual(galaxy["physical_diameter_kpc"], 17.45329695, places=5)

    def test_nonblank_cutout_with_large_grey_missing_data_patch_is_rejected(self):
        from PIL import Image, ImageDraw

        image = Image.new("RGB", (512, 512))
        image.putdata([(50 + x % 150, 40 + y % 150, 70 + (x + y) % 120) for y in range(512) for x in range(512)])
        valid = self.path / "valid.jpg"
        image.save(valid)
        inspect_image(valid)
        ImageDraw.Draw(image).rectangle((0, 0, 160, 511), fill=(32, 32, 32))
        patchy = self.path / "missing.jpg"
        image.save(patchy)
        with self.assertRaisesRegex(ValueError, "uniform grey"):
            inspect_image(patchy)

    def test_checksum_failure_is_not_counted_as_a_verified_image(self):
        from PIL import Image

        image_dir = self.path / "images"
        image_dir.mkdir()
        image = Image.new("RGB", (512, 512))
        image.putdata([(50+x % 150, 40+y % 150, 70+(x+y) % 120) for y in range(512) for x in range(512)])
        image.save(image_dir / "pgc-123.jpg")
        database = self.path / "galaxies.sqlite3"
        with closing(sqlite3.connect(database)) as db, db:
            db.executescript(SCHEMA)
            db.execute("INSERT INTO metadata VALUES ('count','1')")
            values = normalized(self.row)
            db.execute("INSERT INTO galaxies VALUES ("+",".join("?" for _ in values)+")", values)
            db.execute("INSERT INTO images VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (123, "images/pgc-123.jpg", "https://example.test/image", "deliberately-wrong-hash", "now", "ls-dr10", 0.14, "credit", "license", "policy", "original", "{}"))
        (self.path / "manifest.json").write_text(json.dumps({"database_sha256": sha256(database)}))
        result = verify(self.path)
        self.assertFalse(result["ok"])
        self.assertEqual(result["images_verified"], 0)
        self.assertTrue(any("checksum mismatch" in e for e in result["errors"]))

    def test_resume_skips_known_coverage_failure_but_explicit_retry_rechecks_it(self):
        raw = self.path / "raw" / "HECATE_v1.1.csv"
        raw.parent.mkdir()
        second = {**self.row, "PGC": "124", "R1": "2", "RA": "91"}
        with raw.open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=self.row)
            writer.writeheader()
            writer.writerows([self.row, second])
        rejected = {"pgc": "123", "name": "NGC0001", "url": image_request(self.row)[0], "reason": "Missing/partial survey footprint or blank image"}
        (self.path / "acquisition-progress.json").write_text(json.dumps({"rejected": [rejected]}))

        def acquire(row, data):
            if row["PGC"] == "123":
                raise ValueError(rejected["reason"])
            url, fov = image_request(row)
            return {"path": "images/pgc-124.jpg", "url": url, "sha256": "a"*64, "retrieved_at": "fixture", "layer": "ls-dr10", "fov_deg": fov, "credit": "credit", "license_url": "license", "policy_url": "policy", "processing": "original", "qa": {}}

        with mock.patch("catalogue.CATALOGUE_SHA256", sha256(raw)), mock.patch("catalogue.storage_guard"), mock.patch("catalogue.acquire_image", side_effect=acquire) as fetch:
            result = build(self.path, 1, workers=1)
            self.assertEqual(fetch.call_count, 1)
            self.assertEqual(result["galaxies"][0]["pgc"], 124)
            fetch.reset_mock()
            result = build(self.path, 1, workers=1, retry_rejected=True)
            self.assertEqual(fetch.call_count, 2)
            self.assertEqual(result["galaxies"][0]["pgc"], 124)

    def test_survey_retry_after_creates_cooldown_without_accepting_bad_image(self):
        error = urllib.error.HTTPError("https://example.test", 429, "rate limited", {"Retry-After": "120"}, None)
        image = self.path / "images" / "blocked.jpg"
        with mock.patch("catalogue.wait_request_slot"), mock.patch("catalogue.urllib.request.urlopen", side_effect=error), mock.patch("catalogue._NEXT_REQUEST", 0), mock.patch("catalogue.time.time", return_value=1000), mock.patch("catalogue.time.monotonic", return_value=100):
            with self.assertRaises(SurveyBackoff):
                download("https://example.test", image, 1024)
            import catalogue
            self.assertGreaterEqual(catalogue._NEXT_REQUEST, 220)
        cooldown = json.loads((self.path / "survey-cooldown.json").read_text())
        self.assertEqual(cooldown["retry_until_unix"], 1120)
        self.assertFalse(image.exists())


class ServerTests(unittest.TestCase):
    def test_serving_does_not_expose_raw_catalogues_or_parent_files(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler_for(DEFAULT_DATA))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        origin = f"http://127.0.0.1:{server.server_port}"
        for route in ["/../catalogue.py", "/%2e%2e/catalogue.py", "/images/%2e%2e/manifest.json", "/download/raw/HECATE_v1.1.csv", "/download/../raw/HECATE_v1.1.csv", "/models/%2e%2e/manifest.json", "/models/anything.json", "/solar-models/%2e%2e/manifest.json", "/solar-models/%2e%2e/solar_sources/hyperion_30k_plt.tab.obj", "/solar-models/hyperion.obj"]:
            with self.subTest(route=route), self.assertRaises(urllib.error.HTTPError) as context:
                urllib.request.urlopen(origin + route)
            self.assertEqual(context.exception.code, 404)
        with urllib.request.urlopen(origin + "/solar-models/hyperion.smesh") as response:
            self.assertEqual(response.status, 200)
            self.assertTrue(response.read().startswith(b"SURF01\0\0"))
        with urllib.request.urlopen(origin + "/") as response:
            self.assertEqual(response.status, 200)
            self.assertIn(b"Galaxy Atlas", response.read())
            self.assertIn("nosniff", response.headers.get("X-Content-Type-Options"))


@unittest.skipUnless((DEFAULT_DATA / "galaxies.sqlite3").exists(), "Build the real sample first")
class PreparedSampleTests(unittest.TestCase):
    def test_nearby_stars_keep_exact_identifiers_and_attributed_names(self):
        snapshot=json.loads((DEFAULT_DATA/'nearby-gaia.json').read_text())
        manifest=json.loads((DEFAULT_DATA/'nearby-gaia-manifest.json').read_text())
        links=json.loads((DEFAULT_DATA/'nearby-gaia-names.json').read_text())
        self.assertEqual(sha256(DEFAULT_DATA/'nearby-gaia.json'),manifest['sha256'])
        self.assertEqual(sha256(DEFAULT_DATA/'nearby-gaia-names.json'),snapshot['provenance']['name_links']['sha256'])
        self.assertEqual(links['catalogue_id'],'gaia-dr4')
        self.assertIn('pscomppars.gaia_dr4_id',links['source'])
        self.assertEqual(len(snapshot['stars']),23702)
        self.assertEqual(sum(bool(s['names']) for s in snapshot['stars']),361)
        for star in snapshot['stars']:
            identifier=star['source_id']
            self.assertIsInstance(identifier,str)
            self.assertTrue(identifier.isdecimal())
            match=links['stars'].get(identifier)
            self.assertEqual(star['names'],match['names'] if match else [])
            self.assertEqual(star['planets'],match['planets'] if match else [])
            self.assertEqual(star['name_source'],links['source'] if match else None)
            expected=xyz(star['ra_deg'],star['dec_deg'],star['distance_pc'])
            self.assertLess(max(abs(a-b) for a,b in zip(expected,star['position_pc'])),1e-8)
        proxima=next(s for s in snapshot['stars'] if s['source_id']=='5853498713190525696')
        self.assertEqual(proxima['names'],['Proxima Cen','HIP 70890'])
        self.assertAlmostEqual(proxima['distance_pc'],1.3019390038477743,places=12)
        self.assertEqual(proxima['g_mag'],9.022175788879395)
        self.assertIn('Proxima Cen b',proxima['planets'])

    def test_prepared_count_and_identified_objects_with_native_measurements(self):
        payload = read_payload(DEFAULT_DATA / "galaxies.sqlite3")
        self.assertEqual(len(payload["galaxies"]), payload["metadata"]["count"])
        self.assertGreaterEqual(len(payload["galaxies"]), 100)
        self.assertEqual(len({g["pgc"] for g in payload["galaxies"]}), payload["metadata"]["count"])
        for g in payload["galaxies"]:
            native = json.loads(g["native_json"])
            self.assertEqual(g["pgc"], int(native["PGC"]))
            self.assertEqual(g["distance_mpc"], float(native["D"]))
            self.assertEqual(g["ra_deg"], float(native["RA"]))
            self.assertEqual(g["dec_deg"], float(native["DEC"]))
            self.assertIn(g["distance_method"], ("N", "C", "Cv"))
            self.assertAlmostEqual(math.hypot(g["x_mpc"], g["y_mpc"], g["z_mpc"]), g["distance_mpc"])
            if g.get('details',{}).get('image_quality',{}).get('preferred'):
                self.assertEqual(g['credit'],g['details']['observations'][0]['credit'])
            else:
                self.assertEqual(g["credit"],REFERENCE_IMAGES[g['pgc']]['credit'] if g['pgc'] in REFERENCE_IMAGES else "Legacy Surveys / D. Lang (Perimeter Institute)")
            self.assertTrue((DEFAULT_DATA / g["image_path"]).is_file())

    def test_required_neighbours_original_values_and_classification_sources(self):
        payload=read_payload(DEFAULT_DATA/'galaxies.sqlite3')
        rows={g['pgc']:g for g in payload['galaxies']}
        for pgc,alias in [(2557,'Andromeda'),(17223,'LMC'),(3085,'SMC')]:
            self.assertIn(pgc,rows)
            g=rows[pgc];self.assertIn(alias,g['details']['aliases'])
            self.assertEqual(g['distance_mpc'],float(json.loads(g['native_json'])['D']))
            self.assertTrue(g['details']['observations'])
            self.assertEqual(g['details']['classification']['source'],'RC3 via HEASARC')
        self.assertEqual(rows[3085]['morphology'],'Irregular')
        self.assertEqual(rows[2557]['details']['classification']['bar'],'Unbarred')
        self.assertEqual(len(rows[2557]['details']['observations']),2)
        self.assertIn('Partial',rows[2557]['details']['observations'][1]['coverage'])
        rc3=parse_rc3(DEFAULT_DATA/'raw/heasarc_rc3.tdat.gz')
        self.assertNotIn(6186,rc3)  # Blended PGC 6186a+b is not a single-galaxy match.
        self.assertEqual(rc3[2557]['morph_type'],'.SAS3..')

    def test_completed_quality_upgrade_has_attributed_models_and_individual_image_terms(self):
        payload=read_payload(DEFAULT_DATA/'galaxies.sqlite3')
        if not payload['metadata'].get('image_upgrade',{}).get('complete'):
            self.skipTest('Complete image upgrade not published')
        self.assertNotEqual(payload['metadata']['image_license'],'https://creativecommons.org/licenses/by/4.0/')
        for g in payload['galaxies']:
            model=g['details']['image_model']
            source=next(p for p in g['details']['observations'] if p['id']==model['source_observation_id'])
            self.assertEqual(model['source_image_sha256'],source['sha256'])
            self.assertEqual(model['credit'],source['credit'])
            self.assertEqual(model['license_url'],source['license_url'])
            for photo in g['details']['observations']:
                if photo.get('layer')=='dss2':
                    self.assertIn('DSS',photo['license_label'])
                    self.assertEqual(photo['license_url'],'https://archive.stsci.edu/dss/faq.html')
            if g['name']=='NGC5457':
                self.assertNotEqual(model['source_observation_id'],'heic0602a')
                self.assertTrue(any(p['id']=='heic0602a' and not p['use_for_model'] for p in g['details']['observations']))

    def test_portable_exports_match_database(self):
        payload = read_payload(DEFAULT_DATA / "galaxies.sqlite3")
        exported = json.loads((DEFAULT_DATA / "galaxies.json").read_text())
        self.assertEqual(payload, exported)
        with (DEFAULT_DATA / "galaxies.csv").open() as stream:
            csv_rows = list(csv.DictReader(stream))
        self.assertEqual({int(r["pgc"]) for r in csv_rows}, {r["pgc"] for r in payload["galaxies"]})


if __name__ == "__main__":
    unittest.main()
