"""Offline source-preservation checks; run from the repository root."""
import hashlib
import json
import struct
import unittest
from pathlib import Path
import numpy as np
from PIL import Image
from tools.galaxy_atlas.build_mars_journeys import route, distance

ROOT=Path(__file__).resolve().parents[2]/'datasets/mars_demo/journeys'

class JourneyDataTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.manifest=json.loads((ROOT/'journeys.json').read_text())
 def test_published_coordinates_labels_and_parts_survive_import(self):
  for mission in self.manifest['missions'][:4]:
   source,_,_=route(mission['mission'])
   self.assertEqual(len(source),len(mission['segments']))
   for expected,actual in zip(source,mission['segments']):
    for field in ['coordinates','sol','end_sol','source_index','part','sequence']:
     self.assertEqual(expected[field],actual[field],(mission['id'],field))
 def test_source_gaps_are_measured_without_adding_connecting_distance(self):
  for mission in self.manifest['missions'][:4]:
   total=0.;last=None
   for segment in mission['segments']:
    self.assertAlmostEqual(segment['distance_start_m'],total)
    self.assertAlmostEqual(segment['gap_before_m'],distance(last,segment['coordinates'][0])if last else 0)
    total+=sum(distance(a,b)for a,b in zip(segment['coordinates'],segment['coordinates'][1:]));last=segment['coordinates'][-1]
   self.assertAlmostEqual(total,mission['length_m'])
 def test_context_is_bounded_measured_data_and_declares_its_resolution(self):
  for mission in self.manifest['missions'][:4]:
   context=mission['context'];self.assertEqual(context['height']['source_resolution_m'],463.)
   for key in ['height','image']:
    asset=context[key];self.assertEqual(hashlib.sha256((ROOT/asset['path']).read_bytes()).hexdigest(),asset['sha256'])
   h=np.fromfile(ROOT/context['height']['path'],'<f4');self.assertEqual(h.size,129**2);self.assertTrue(np.isfinite(h).all());self.assertLess(h.max(),20000);self.assertGreater(h.min(),-10000)
   im=Image.open(ROOT/context['image']['path']);self.assertLessEqual(max(im.size),2048);self.assertGreater(np.asarray(im).mean(),20)
 def test_unavailable_routes_are_not_fabricated(self):
  for mission in self.manifest['missions'][4:]:
   self.assertFalse(mission['route_available']);self.assertNotIn('segments',mission);self.assertEqual(len(mission['location_lon_lat']),2)
 def test_sky_assets_and_original_kernel_provenance_match(self):
  manifest=json.loads((ROOT/'sky.json').read_text())
  for a in [manifest['table'],manifest['stars'],*manifest['kernels']]:
   self.assertEqual(hashlib.sha256((ROOT/a['path']).read_bytes()).hexdigest(),a['sha256'])
  b=(ROOT/'sky.bin').read_bytes();self.assertEqual(b[:8],b'MARSSKY1');start,step,rows,cols=struct.unpack_from('<ddII',b,8);self.assertEqual(len(b),32+rows*cols*4);self.assertEqual(rows,99345);self.assertEqual(step,10800);self.assertEqual(cols,10);self.assertLess(manifest['validation']['maximum_error_arcsec'],.2)

if __name__=='__main__':unittest.main()
