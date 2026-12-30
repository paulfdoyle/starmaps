"""Offline identity, coverage and bounded-acquisition checks for surface journeys."""
import hashlib
import json
from pathlib import Path
import unittest
from unittest.mock import patch
import numpy as np
from PIL import Image
from tools.galaxy_atlas import mars_surface_assets as assets

ROOT=Path(__file__).resolve().parents[2]/'datasets/mars_demo/journeys'

class SurfaceDataTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.index=json.loads((ROOT/'surface/index.json').read_text());cls.missions={m['id']:m for m in json.loads((ROOT/'journeys.json').read_text())['missions']}
 def test_panorama_identity_credit_and_route_association(self):
  ids=set();counts={}
  for p in self.index['panoramas']:
   self.assertNotIn(p['id'],ids);ids.add(p['id']);counts[p['mission']]=counts.get(p['mission'],0)+1
   self.assertTrue(p['credit'].startswith('NASA/'));self.assertTrue(p['source_url'].startswith('https://'));self.assertIn('parallax',p['display_policy'])
   image=ROOT/p['image']['path'];self.assertEqual(hashlib.sha256(image.read_bytes()).hexdigest(),p['image']['sha256']);
   with Image.open(image)as im:self.assertEqual(list(im.size),p['image']['size']);self.assertLessEqual(im.width,8192);self.assertGreater(im.width,2000)
   route=p['route'];m=self.missions[p['mission']];self.assertLess(route['segment'],len(m['segments']));self.assertLessEqual(route['offset_m'],m['segments'][route['segment']]['length_m']+.2);self.assertTrue(route['match'])
  self.assertGreaterEqual(counts['perseverance'],40)
  for m in ['curiosity','spirit','opportunity']:self.assertGreater(counts[m],0)
 def test_detail_windows_are_bounded_and_only_use_registered_sources(self):
  ids=set()
  for p in self.index['patches']:
   self.assertNotIn(p['id'],ids);ids.add(p['id']);self.assertEqual(p['extent_m'],1024);self.assertEqual(p['grid_shape'],[513,513]);self.assertTrue(p['candidates'])
   for key in p['candidates']:
    source=self.index['terrain_sources'][key];self.assertLess(source['source_spacing_m'],3)
    for kind in ['dtm_url','ortho_url']:self.assertTrue(source[kind].startswith('https://astrogeo-ard.s3-us-west-2.amazonaws.com/mars/mro/hirise/controlled/dtm/'))
 def test_cached_samples_keep_nodata_mask_and_source_registration(self):
  manifests=list((ROOT/'surface/terrain').glob('*/manifest.json'));self.assertGreaterEqual(len(manifests),4)
  for path in manifests:
   m=json.loads(path.read_text());self.assertEqual(m['format'],'starmaps.mars-detail.v1');self.assertEqual(m['sample_spacing_m'],2);self.assertLess(m['source_spacing_m'],3)
   for key in ['height','image','coverage']:
    a=m[key];self.assertEqual(hashlib.sha256((ROOT/a['path']).read_bytes()).hexdigest(),a['sha256'])
   h=np.fromfile(ROOT/m['height']['path'],'<f4');mask=np.fromfile(ROOT/m['coverage']['path'],'u1');self.assertEqual(len(h),513**2);self.assertTrue(np.all(h[mask==0]==0));self.assertTrue(np.all((h[mask==1]>-10000)&(h[mask==1]<20000)));self.assertAlmostEqual(float(mask.mean()),m['valid_fraction']);self.assertGreater(mask.mean(),.65)
   self.assertEqual(len(m['height']['acquisition']['read_window']),4);self.assertEqual(m['vertical_datum'],'Mars aeroid; source scale and offset applied')
 def test_unknown_window_cannot_trigger_network_reads(self):
  with patch.object(assets,'read_window',side_effect=AssertionError('Network must not be reached')):
   with self.assertRaises(KeyError):assets.acquire_patch(ROOT/'surface','../../private')
 def test_busy_cache_does_not_queue_another_download(self):
  p=next(p for p in self.index['patches']if not(ROOT/'surface/terrain'/p['id']/'manifest.json').exists())
  with assets.LOCK:
   with patch.object(assets,'read_window',side_effect=AssertionError('No queued download')):
    with self.assertRaises(assets.SurfaceBusy):assets.acquire_patch(ROOT/'surface',p['id'])

if __name__=='__main__':unittest.main()
