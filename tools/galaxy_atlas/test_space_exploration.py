"""Offline integrity checks for shipped source registries and rendered assets."""
import hashlib,json,math,sqlite3,struct,unittest
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[2]/'datasets/galaxy_atlas'
class ExplorationTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.data=json.loads((ROOT/'space-exploration.json').read_text());cls.models=json.loads((ROOT/'spacecraft-models.json').read_text())['models'];cls.fiction=json.loads((ROOT/'scifi-stars.json').read_text())
 def test_no_duplicate_ids_or_fabricated_missing_positions(self):
  records=self.data['records'];self.assertEqual(len(records),len({r['id']for r in records}));self.assertGreater(len(records),20000)
  for r in records:
   self.assertTrue(r['name'].strip())
   p=r['position_km']
   if p is not None:self.assertEqual(len(p),3);self.assertTrue(all(math.isfinite(x)for x in p))
   if r['kind']=='landing_site'and r['latitude_deg']is None:self.assertIsNone(p)
   if r.get('model_key'):self.assertIn(r['model_key'],self.models)
 def test_earth_positions_are_geocentric_translated_not_at_sun(self):
  earth=np.array(self.data['bodies']['Earth']['position_km']);r=next(r for r in self.data['records']if r.get('norad_id')==25544);relative=np.array(r['position_km'])-earth
  self.assertTrue(6600<np.linalg.norm(relative)<7100);self.assertLess(np.linalg.norm(relative-r['relative_position_km']),.001);self.assertIn('SGP4',r['position_note']);self.assertLess(abs(r['elements_age_days']),7)
 def test_short_acronyms_do_not_match_unrelated_satellites(self):
  for r in self.data['records']:
   if r.get('model_key')=='iss':self.assertEqual(r.get('norad_id'),25544)
   if r['name']=='SWISSCUBE':self.assertIsNone(r['model_key'])
   if r['name'].startswith('CHANDRAYAAN'):self.assertNotEqual(r.get('model_key'),'chandra')
   if r['id'].startswith('horizons:')and r['kind']=='trajectory_candidate':self.assertIn('unverified',r['status'].lower())
 def test_all_bounded_models_and_picture_hashes(self):
  for key,m in self.models.items():
   with self.subTest(model=key):
    blob=(ROOT/m['path']).read_bytes();self.assertLess(len(blob),3000000);self.assertEqual(hashlib.sha256(blob).hexdigest(),m['sha256']);self.assertEqual(blob[:8],b'SURF01\0\0');nv,nf=struct.unpack_from('<II',blob,8);self.assertEqual((nv,nf),(m['vertices'],m['triangles']));self.assertLessEqual(nv,50000);self.assertLessEqual(nf,100000);self.assertEqual(len(blob),16+nv*28+nf*12)
    v=np.frombuffer(blob,'<f4',count=nv*3,offset=16).reshape(-1,3);n=np.frombuffer(blob,'<f4',count=nv*3,offset=16+nv*12).reshape(-1,3);faces=np.frombuffer(blob,'<u4',offset=16+nv*28);self.assertTrue(np.isfinite(v).all());self.assertLess(np.max(abs(np.linalg.norm(n,axis=1)-1)),.001);self.assertLess(np.max(faces),nv);self.assertLess(np.linalg.norm(v,axis=1).max(),1.1)
  for r in self.data['records']:
   p=r.get('image')
   if p:self.assertEqual(hashlib.sha256((ROOT/p['path']).read_bytes()).hexdigest(),p['sha256'])
 def test_site_body_frame_and_west_longitude(self):
  for name in ['Moon','Mars','Venus','Titan']:
   b=self.data['bodies'][name];matrix=np.array(b['basis_icrf']);self.assertLess(abs(np.linalg.det(matrix)-1),1e-10)
   for r in self.data['records']:
    if r['kind']!='landing_site'or r['group']!=name or r['position_km']is None:continue
    local=matrix.T@(np.array(r['position_km'])-b['position_km']);lat=math.degrees(math.asin(local[2]/np.linalg.norm(local)));lon=math.degrees(math.atan2(local[1],local[0]))%360
    self.assertAlmostEqual(lat,r['latitude_deg'],places=6);self.assertAlmostEqual(lon,r['longitude_east_deg'],places=6);self.assertAlmostEqual(np.linalg.norm(local),b['radius_km'],places=5)
  h=next(r for r in self.data['records']if r['name']=='Huygens'and r['kind']=='landing_site');self.assertAlmostEqual(h['longitude_east_deg'],167.68)
 def test_fiction_separates_identity_astrometry_and_appearance(self):
  d=self.fiction;ids={r['id']for r in d['records']};self.assertEqual(len(ids),len(d['records']));works={w['id']:w for w in d['works']};self.assertIn('bob-5',works)
  for r in d['records']:
   for a in r.get('associations',[]):self.assertIn(a['work_id'],works);self.assertTrue(a['source_url'].startswith('https://'));self.assertEqual(a['universe_id'],works[a['work_id']]['universe_id'])
   if r['kind']=='fictional':self.assertIsNone(r['position_pc'])
  phm={r['id']for r in d['records']if'phm-book'in r['work_ids']};bob={r['id']for r in d['records']if'bob-1'in r['work_ids']};self.assertEqual(phm,{'Sun','hip:8102','hip:19849'});self.assertEqual(phm&bob,{'Sun','hip:19849'})
  with sqlite3.connect(ROOT/'scifi-stars.sqlite3')as db:
   self.assertEqual(db.execute('SELECT count(*) FROM stars').fetchone()[0],len(ids));self.assertEqual(db.execute('SELECT count(*) FROM appearances WHERE star_id=?',('hip:19849',)).fetchone()[0],8)
 def test_original_gaia_and_galaxy_catalogues_untouched(self):
  for file,expected in [('nearby-gaia.json','981a3602249ea03cc790c8250f85b6e28adf5f47d18500ca9edc6ed3a7331e88'),('galaxies.json','ed94450940d1c81ac0358a1b5fff6793b2271c586c84f8900a256d18b2fe6cc4')]:self.assertEqual(hashlib.sha256((ROOT/file).read_bytes()).hexdigest(),expected)
if __name__=='__main__':unittest.main()
