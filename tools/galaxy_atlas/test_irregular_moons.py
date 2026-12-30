"""Physical surface geometry, archival provenance, and unchanged observations."""
import hashlib
import json
import unittest
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[2]/'datasets/galaxy_atlas'
def mesh(path):
    blob=path.read_bytes();assert blob[:8]==b'SURF01\0\0'
    nv,nf=np.frombuffer(blob,'<u4',2,8)
    assert len(blob)==16+28*nv+12*nf
    return (np.frombuffer(blob,'<f4',nv*3,16).reshape(-1,3),np.frombuffer(blob,'<f4',nv*3,16+nv*12).reshape(-1,3),np.frombuffer(blob,'u1',nv*4,16+nv*24).reshape(-1,4),np.frombuffer(blob,'<u4',nf*3,16+nv*28).reshape(-1,3))
class IrregularMoonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.patches=json.loads((ROOT/'surface-models.json').read_text())['patches']
        cls.bodies={m['name']:m for p in json.loads((ROOT/'solar-system.json').read_text())['star']['planetary_system']for m in p.get('moons',[])}
    def test_hashes_geometry_photo_coverage_and_dimensions(self):
        original={m['name']:m for rows in json.loads((ROOT/'moon-additions.json').read_text())['additions'].values()for m in rows}
        for name in ['Hyperion','Styx','Nix','Kerberos','Hydra']:
            patch=self.patches[name]
            b=self.bodies[name];meta=patch['surface_model'];file=ROOT/meta['path'];v,n,c,f=mesh(file)
            self.assertEqual(hashlib.sha256(file.read_bytes()).hexdigest(),meta['sha256'])
            self.assertEqual((len(v),len(f)),(meta['vertices'],meta['triangles']))
            self.assertTrue(np.isfinite(v).all());self.assertTrue(np.isfinite(n).all());np.testing.assert_allclose(np.linalg.norm(n,axis=1),1,atol=2e-6)
            np.testing.assert_allclose(np.array([v.min(0),v.max(0)]),meta['bounds_km'],atol=1e-4)
            self.assertLess(f.max(),len(v));self.assertGreater(c[:,:3].std(),4);self.assertGreater(meta['photo_vertex_fraction'],.10);self.assertLess(meta['photo_vertex_fraction'],.6)
            edges=np.sort(np.concatenate([f[:,[0,1]],f[:,[1,2]],f[:,[2,0]]]),axis=1);_,counts=np.unique(edges,axis=0,return_counts=True);self.assertTrue((counts==2).all(),name)
            basis=np.array(meta['basis_icrf']);np.testing.assert_allclose(basis@basis.T,np.eye(3),atol=1e-12);self.assertAlmostEqual(np.linalg.det(basis),1)
            # Everything except the explicit appearance patch remains the input record.
            self.assertEqual({k:v for k,v in b.items()if k not in patch},{k:v for k,v in original[name].items()if k not in patch})
            self.assertEqual(hashlib.sha256((ROOT/b['observation']['path']).read_bytes()).hexdigest(),meta['photo_sha256'])
            if name!='Hyperion':
                np.testing.assert_allclose(np.ptp(v,axis=0),np.array(b['shape_axes_km'])*2,atol=1e-4)
                self.assertEqual(meta['kind'],'image_informed_approximation')
    def test_hyperion_is_rigidly_rotated_archive_mesh_without_resculpting(self):
        meta=self.patches['Hyperion']['surface_model'];p=meta['provenance'];blob=(ROOT/p['raw_file']).read_bytes();self.assertEqual(hashlib.sha256(blob).hexdigest(),p['sha256'])
        raw=[];faces=[]
        for line in blob.decode().splitlines():
            a=line.split()
            if a and a[0]=='v':raw.append(list(map(float,a[1:4])))
            elif a and a[0]=='f':faces.append([int(x)-1 for x in a[1:4]])
        raw=np.array(raw);v,_,_,f=mesh(ROOT/meta['path']);np.testing.assert_allclose(v,raw@np.array(p['rotation']),atol=1e-5)
        self.assertEqual(len(v),14636);self.assertEqual(len(f),29268);self.assertEqual(meta['kind'],'archived_cassini_shape')
        def volume(v,f):return abs(np.einsum('ij,ij->i',v[f[:,0]],np.cross(v[f[:,1]],v[f[:,2]])).sum()/6)
        self.assertAlmostEqual(volume(v.astype(float),f)/volume(raw,np.array(faces)),1,places=7)
        np.testing.assert_allclose(np.array(p['rotation']).T@np.array(p['rotation']),np.eye(3),atol=1e-12)
if __name__=='__main__':unittest.main()
