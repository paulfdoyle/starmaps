"""Verify source identity/registration, not an imitation of the renderer."""
import hashlib
import json
import math
from pathlib import Path
import unittest
import numpy as np
import rasterio

ROOT = Path(__file__).resolve().parents[2]


class FictionAndTerrainTests(unittest.TestCase):
    def test_six_books_have_separate_evidence_and_no_invented_positions(self):
        data = json.loads((ROOT / 'datasets/galaxy_atlas/scifi-stars.json').read_text())
        works = {w['id']: w for w in data['works']}
        self.assertEqual([works[f'bob-{i}']['series_order'] for i in range(1, 7)], list(range(1, 7)))
        self.assertEqual(works['bob-6']['title'], 'The Infinite Extent')
        self.assertEqual(works['bob-6']['release_year'], 2026)
        for i in range(1, 7):
            work = works[f'bob-{i}']
            refs = [r for r in data['records'] if work['id'] in r['work_ids']]
            self.assertTrue(refs)
            self.assertEqual(work['coverage_status'], 'partial_sourced_concordance')
            self.assertEqual(work['placed_records'], sum(r['position_pc'] is not None for r in refs))
            for record in refs:
                appearance = next(a for a in record['associations'] if a['work_id'] == work['id'])
                self.assertTrue(appearance['source_url'].startswith('https://'))
                self.assertTrue(appearance['locator'])
                if record['kind'] == 'fictional':
                    self.assertIsNone(record['position_pc'])
        b6 = {r['name'] for r in data['records'] if 'bob-6' in r['work_ids'] and r['position_pc']}
        self.assertEqual(b6, {'Sun', '82 Eridani', 'Delta Doradus'})

    def test_binary_heights_are_scaled_measured_crop_cell_centres(self):
        folder = ROOT / 'datasets/mars_demo'
        m = json.loads((folder / 'manifest.json').read_text())
        for asset in [m['height'], m['texture'], *m['source_assets'].values()]:
            path = folder / asset.get('path', asset.get('crop_path'))
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), asset.get('sha256', asset.get('crop_sha256')))
        raw = np.fromfile(folder / 'height.f32', dtype='<f4').reshape(m['grid_shape'])
        with rasterio.open(folder / m['source_assets']['dtm']['crop_path']) as source:
            physical = source.read(1) * source.scales[0] + source.offsets[0]
            np.testing.assert_array_equal(raw, physical.astype('<f4'))
            self.assertAlmostEqual(source.transform.a * math.cos(math.radians(m['origin_lon_lat_deg'][1])), m['sample_spacing_m'], places=7)
        self.assertTrue(np.isfinite(raw).all())
        self.assertGreater(float(raw.max() - raw.min()), 18)
        self.assertLess(float(raw.max() - raw.min()), 19)

    def test_detailed_rover_keeps_source_geometry_and_texture_coordinates(self):
        import struct
        folder = ROOT / 'datasets/mars_demo'
        meta = json.loads((folder / 'rover.json').read_text())
        blob = (folder / meta['path']).read_bytes()
        self.assertEqual(blob[:8], b'MARSMSH1')
        self.assertEqual(hashlib.sha256(blob).hexdigest(), meta['sha256'])
        nv, nf = struct.unpack_from('<II', blob, 8)
        self.assertEqual(nf, 199309)
        self.assertGreater(nv, 200000)
        self.assertEqual(len(blob), 16 + nv * 48 + nf * 12)
        vertices = np.frombuffer(blob, dtype='<f4', count=nv * 12, offset=16).reshape(-1, 12)
        indices = np.frombuffer(blob, dtype='<u4', offset=16 + nv * 48)
        self.assertTrue(np.isfinite(vertices).all())
        self.assertLess(int(indices.max()), nv)
        np.testing.assert_allclose(np.linalg.norm(vertices[:, 3:6], axis=1), 1, atol=1e-6)
        self.assertTrue(((vertices[:, 6:8] >= 0) & (vertices[:, 6:8] <= 1)).all())
        self.assertEqual(hashlib.sha256((folder / 'sources/perseverance-nasa.glb').read_bytes()).hexdigest(), meta['source_sha256'])
        self.assertEqual(hashlib.sha256((folder / meta['albedo']['path']).read_bytes()).hexdigest(), meta['albedo']['sha256'])
        self.assertTrue(meta['full_source_geometry'])
        self.assertGreater(meta['texture_materials'], 10)

    def test_colour_is_registered_photographic_data_and_height_detail_is_measured(self):
        from PIL import Image
        folder = ROOT / 'datasets/mars_demo'
        manifest = json.loads((folder / 'manifest.json').read_text())
        self.assertEqual(manifest['grid_shape'], [769, 769])
        self.assertAlmostEqual(manifest['sample_spacing_m'], 768 / 769)
        self.assertEqual(manifest['texture']['size'], [3072, 3072])
        self.assertFalse(manifest['texture']['natural_colour'])
        self.assertGreater(manifest['texture']['colour_registration']['correlation'], .3)
        colour = np.asarray(Image.open(folder / 'ortho.jpg').convert('RGB')).astype(float)
        self.assertGreater(np.mean(np.max(colour, axis=2) - np.min(colour, axis=2)), 5)
        self.assertIn('Not calibrated true colour', manifest['texture']['colour_note'])

    def test_route_points_register_to_original_nasa_positions(self):
        m = json.loads((ROOT / 'datasets/mars_demo/manifest.json').read_text())
        route = json.loads((ROOT / 'datasets/galaxy_atlas/spacecraft_sources/M20-traverse.json').read_text())
        origin_lon, origin_lat = m['origin_lon_lat_deg']
        radius = m['source_sphere_radius_m']
        original = set()
        for feature in route['features']:
            for lon, lat, *_ in feature['geometry']['coordinates']:
                east = radius * math.radians(lon - origin_lon) * math.cos(math.radians(origin_lat))
                north = radius * math.radians(lat - origin_lat)
                original.add((round(east, 6), round(north, 6), feature['properties'].get('sol')))
        points = m['route']['points']
        self.assertGreater(len(points), 250)
        for p in points:
            self.assertIn((round(p['east_m'], 6), round(p['north_m'], 6), p['sol']), original)
            self.assertLess(max(abs(p['east_m']), abs(p['north_m'])), 381)
        gaps = [math.hypot(b['east_m'] - a['east_m'], b['north_m'] - a['north_m']) for a, b in zip(points, points[1:])]
        self.assertLessEqual(max(gaps), 50)
        self.assertAlmostEqual(sum(gaps), m['route']['length_m'], places=6)


if __name__ == '__main__':
    unittest.main()
