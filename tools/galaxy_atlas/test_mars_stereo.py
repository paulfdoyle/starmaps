"""Source identity and preservation checks for the real local driving site."""
import gzip,hashlib,json,struct,unittest
from pathlib import Path
import numpy as np
import trimesh
from tools.galaxy_atlas.mars_terrain_cleanup import ground_faces,refine
ROOT=Path(__file__).resolve().parents[2]/'datasets/mars_demo'

def mesh(path):
 b=path.read_bytes();b=gzip.decompress(b) if path.suffix=='.gz' else b;assert b[:8]==b'MARSMSH1';nv,nf=struct.unpack_from('<II',b,8);v=np.frombuffer(b,'<f4',count=nv*12,offset=16).reshape(nv,12);f=np.frombuffer(b,'<u4',offset=16+nv*48).reshape(nf,3);assert len(b)==16+nv*48+nf*12;return v,f
class StereoSiteTests(unittest.TestCase):
 def test_local_scene_keeps_actual_source_geometry_and_registered_uvs(self):
  folder=ROOT/'stereo';m=json.loads((folder/'manifest.json').read_text());source=folder/'sources/Sol0011_S003D0000_Z34_station_mesh.glb';self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(),m['provenance']['source_sha256']);s=trimesh.load(source,force='scene',process=False).geometry['terrain'];v,f=mesh(folder/'terrain.mesh');self.assertEqual(len(f),m["terrain_cleanup"]["retained_faces"]);self.assertEqual(m["terrain_cleanup"]["source_faces"],500000);self.assertGreater(m["terrain_cleanup"]["removed_faces"],50000);self.assertEqual(m['provenance']['frame_count'],108);self.assertEqual(len(m['provenance']['source_images']),108)
  np.testing.assert_array_equal(v[:,:3],(np.asarray(s.vertices)[:,[0,2,1]]*[1,-1,1]).astype('<f4'));np.testing.assert_array_equal(f,np.asarray(s.faces)[ground_faces(v,np.asarray(s.faces))]);np.testing.assert_allclose(v[:,6:8],np.c_[s.visual.uv[:,0],1-s.visual.uv[:,1]],atol=1e-7)
  for key in ['height','coverage','mesh','render_mesh','surface','texture','sky','natural_reference']:
   a=m[key];self.assertEqual(hashlib.sha256((folder/a['path']).read_bytes()).hexdigest(),a['sha256'])
  h=np.fromfile(folder/'height.f32','<f4').reshape(m['grid_shape']);mask=np.fromfile(folder/'coverage.u8','u1').reshape(m['grid_shape']);self.assertEqual(m['extent_m'],[50,50]);self.assertEqual(m['sample_spacing_m'],.1);self.assertTrue(np.all(h[mask==0]==0));self.assertLess(mask.mean(),.51);self.assertGreater(mask.mean(),.45);self.assertEqual(mask[0,0],0);self.assertLess(h[mask==1].max(),-1)
 def test_clean_render_mesh_excludes_elevated_debris_and_has_vertices_for_geometric_ruts(self):
  folder=ROOT/'stereo';m=json.loads((folder/'manifest.json').read_text());v,f=mesh(folder/m['render_mesh']['path']);t=v[f,:3];self.assertEqual(len(f),m['terrain_cleanup']['render_faces']);self.assertLess(len(f),1500000);self.assertTrue(np.all(t[:,:,2]<-1));self.assertLess(np.linalg.norm(t-np.roll(t,1,axis=1),axis=2).max(),.12001)
  cross=np.cross(t[:,1]-t[:,0],t[:,2]-t[:,0]);self.assertTrue(np.all(cross[:,2]>0))
 def test_refinement_preserves_source_planes_uvs_and_shared_edges(self):
  v=np.zeros((4,12),dtype=np.float32);v[:,:3]=[[0,0,-2],[.4,0,-1.92],[.4,.4,-1.8],[0,.4,-1.88]];v[:,3:6]=[0,0,1];v[:,6:8]=v[:,:2]*2;v[:,8:]=1
  rv,rf=refine(v,np.array([[0,1,2],[0,2,3]]),.12);np.testing.assert_allclose(rv[:,2],-2+rv[:,0]*.2+rv[:,1]*.3,atol=2e-7);np.testing.assert_allclose(rv[:,6:8],rv[:,:2]*2,atol=1e-7)
  edges=np.sort(np.r_[rf[:,[0,1]],rf[:,[1,2]],rf[:,[2,0]]],axis=1);unique,counts=np.unique(edges,axis=0,return_counts=True);mid=rv[unique[counts==1],:2].mean(1);self.assertTrue(np.all((np.isclose(mid,0)|np.isclose(mid,.4)).any(1)),'Every non-boundary edge must be shared; rut displacement must not open T-junction cracks')
 def test_mobility_rig_preserves_all_original_triangles_and_material_uvs(self):
  meta=json.loads((ROOT/'rover-rig.json').read_text());self.assertEqual(hashlib.sha256((ROOT/meta['path']).read_bytes()).hexdigest(),meta['sha256']);v,f=mesh(ROOT/meta['path']);ov,of=mesh(ROOT/'rover.mesh');self.assertEqual(len(f),199309);self.assertEqual(len(f),len(of));self.assertTrue(np.all(v[f,11]==v[f[:,0],11,None]));self.assertEqual(set(v[:,11]),set(range(1,12)))
  # The rig may duplicate a vertex at a rigid-part boundary; every face retains
  # its original geometry, normals, UVs and RGB material factor, in source order.
  np.testing.assert_array_equal(v[f,:11],ov[of,:11]);self.assertEqual(meta['rig']['parts'],11)
if __name__=='__main__':unittest.main()
