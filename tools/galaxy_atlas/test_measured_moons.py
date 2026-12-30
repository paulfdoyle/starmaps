"""Measured geometry, complete Mars mosaics, stable identities and real photos."""
import hashlib
import json
import unittest
import numpy as np
from acquire_irregular_moons import archived
from irregular_moon_sources import SOURCES,SATURN_IDS
from build_measured_moons import locked_basis
from test_irregular_moons import ROOT,mesh
class MeasuredMoonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data=json.loads((ROOT/'solar-system.json').read_text());cls.extra=json.loads((ROOT/'irregular-moon-additions.json').read_text());cls.patches=json.loads((ROOT/'surface-models.json').read_text())['patches'];cls.bodies={m['name']:m for p in cls.data['star']['planetary_system']for m in p.get('moons',[])}
    def test_archived_mesh_positions_and_topology_are_preserved(self):
        for name in SOURCES.keys()-{'Daphnis'}:
            body=self.bodies[name];meta=body['surface_model'];v,n,c,f=mesh(ROOT/meta['path']);raw,faces,provenance=archived(name)
            self.assertEqual(meta['provenance'],provenance);np.testing.assert_allclose(v,raw,rtol=0,atol=5e-6)
            np.testing.assert_array_equal(np.sort(f,axis=1),np.sort(faces,axis=1));self.assertEqual(meta['orientation'],'parent_locked');self.assertTrue(body['tidal_lock'])
            self.assertEqual(hashlib.sha256((ROOT/meta['path']).read_bytes()).hexdigest(),meta['sha256']);np.testing.assert_allclose(np.linalg.norm(n,axis=1),1,atol=2e-6)
            self.assertTrue(np.isfinite(v).all());self.assertGreater(c[:,:3].std(),4);self.assertGreater(meta['photo_vertex_fraction'],.1)
            lo,hi=np.array(meta['bounds_km']);np.testing.assert_allclose([v.min(0),v.max(0)],[lo,hi],atol=1e-4)
            b=locked_basis(body['states'][0]);np.testing.assert_allclose(b@b.T,np.eye(3),atol=1e-12);self.assertAlmostEqual(np.linalg.det(b),1)
    def test_existing_mars_physics_and_mosaics_unchanged_and_real_photos_added(self):
        original=json.loads((ROOT/'solar-details.json').read_text())['planet_patches']['Mars']['moons']
        for raw in original:
            body=self.bodies[raw['name']];self.assertEqual({k:v for k,v in body.items()if k in raw},raw)
            self.assertEqual(body['surface_model']['kind'],'archived_spc_shape');self.assertGreater(body['surface_model']['photo_vertex_fraction'],.99)
            self.assertEqual(body['surface_model']['photo_processing']['texture_sha256'],body['texture']['sha256'])
            self.assertTrue(5<np.linalg.norm(mesh(ROOT/body['surface_model']['path'])[0],axis=1).max()<16)
        for name in SOURCES.keys()-{'Daphnis'}:
            body=self.bodies[name];photo=body['observation'];self.assertEqual(hashlib.sha256((ROOT/photo['path']).read_bytes()).hexdigest(),photo['sha256']);self.assertEqual(photo['sha256'],body['surface_model']['photo_sha256'])
    def test_new_saturn_moons_have_dated_parent_positions_and_shape_derived_radii(self):
        saturn=next(p for p in self.data['star']['planetary_system']if p['name']=='Saturn');self.assertEqual(len(saturn['moons']),17)
        self.assertEqual([m['name']for m in saturn['moons'][:8]],['Mimas','Enceladus','Tethys','Dione','Rhea','Titan','Iapetus','Hyperion'])
        for name in SATURN_IDS.keys()-{'Daphnis'}:
            b=self.bodies[name];self.assertEqual(b['state_source']['target_id'],SATURN_IDS[name]);self.assertEqual(b['state_source']['center_id'],699);self.assertEqual(len(b['states']),721);self.assertEqual([b['states'][0][0],b['states'][-1][0]],[9855.5,9885.5])
            v,_,_,f=mesh(ROOT/b['surface_model']['path']);v=v.astype(float);volume=abs(np.einsum('ij,ij->i',v[f[:,0]],np.cross(v[f[:,1]],v[f[:,2]])).sum()/6);r=(3*volume/(4*np.pi))**(1/3)
            self.assertAlmostEqual(r,b['radius_earth']['value']*6378.1,places=5);self.assertEqual(b['radius_earth']['origin'],'shape_derived')
        self.assertNotIn('Daphnis',self.bodies);self.assertEqual(self.data['unavailable_moons'][0]['name'],'Daphnis');self.assertIn('2018',self.data['unavailable_moons'][0]['reason'])
    def test_all_appearance_patches_survive_each_offline_builder(self):
        from build_solar_system import build
        self.assertEqual(build(),self.data);self.assertEqual(len(self.patches),16)
        self.assertEqual(set(self.patches),set(SOURCES)-{'Daphnis'}|{'Hyperion','Styx','Nix','Kerberos','Hydra'})
if __name__=='__main__':unittest.main()
