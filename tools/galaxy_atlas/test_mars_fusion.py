"""Run: .venv/bin/python -m unittest tools.galaxy_atlas.test_mars_fusion."""
import unittest
import subprocess
import sys
from pathlib import Path
import numpy as np
from .mars_pds_fusion import fused_mesh,reconstructed_display,compose_measurements,landscape_alpha
from .expand_mars_stereo_catalogue import mer_counter


class FusionTests(unittest.TestCase):
    def test_on_demand_server_can_import_the_fusion_builder(self):
        # atlas.py serves as a script, whereas the acquisition CLI is a module.
        # Exercise the script import path without downloading a remote product.
        root=Path(__file__).resolve().parents[2]
        code="""import sys
from unittest.mock import patch
sys.path.insert(0,'tools/galaxy_atlas')
import mars_pds_stereo, mars_pds_fusion
with patch.object(mars_pds_fusion,'build',return_value='ready'):
    assert mars_pds_stereo.build(None,None)=='ready'
"""
        subprocess.run([sys.executable,'-c',code],cwd=root,check=True,capture_output=True)

    def test_mer_decimal_and_extended_site_counters(self):
        self.assertEqual(mer_counter('27'),27)
        self.assertEqual(mer_counter('10'),10)
        self.assertEqual(mer_counter('B1'),137)
        self.assertEqual(mer_counter('CM'),194)

    def test_small_holes_are_display_only_and_large_gaps_stay_missing(self):
        size=128;extent=3.2;yy,xx=np.indices((size,size));h=(-3+.01*xx+.01*yy).astype('f4');mask=np.ones((size,size),bool)
        mask[35:38,35:38]=False;mask[60:90,60:90]=False
        original=h.copy();rgb=np.full((size,size,3),130,'u1')
        visual,known,_,area=reconstructed_display(h.ravel(),mask.ravel(),rgb,size,extent)
        visual=visual.reshape(size,size);known=known.reshape(size,size)
        self.assertTrue(known[36,36]);self.assertFalse(known[75,75]);self.assertGreater(area,0)
        np.testing.assert_array_equal(visual[mask],original[mask])
        self.assertFalse(mask[36,36],'The measured mask must remain unchanged')

    def test_steep_depth_discontinuity_is_not_bridged(self):
        size=128;h=np.full((size,size),-3.,'f4');h[:,64:]=-1.5;mask=np.ones((size,size),bool);mask[:,62:66]=False
        _,known,_,_=reconstructed_display(h.ravel(),mask.ravel(),np.full((size,size,3),120,'u1'),size,3.2)
        self.assertFalse(known.reshape(size,size)[64,64])
        v,f=fused_mesh(h.ravel(),np.ones(size*size,bool),size,3.2)
        t=v[f,:3];self.assertTrue((np.linalg.norm(t-np.roll(t,1,axis=1),axis=2).max(1)<=.60001).all())

    def test_overlap_is_one_measured_height_not_layered_faces(self):
        h=np.zeros(4,'f4');w=h.copy();score=np.full(4,np.inf,'f4');colour=np.zeros(4,'u1');image=np.full((2,2),100,'u1');uv=np.zeros((4,2));ids=np.arange(4)
        compose_measurements(h,w,score,colour,(ids,np.full(4,-3.,'f4'),uv,np.ones(4,'f4')),image)
        compose_measurements(h,w,score,colour,(ids,np.full(4,-2.98,'f4'),uv,np.ones(4,'f4')),image)
        np.testing.assert_allclose(h,-2.99,atol=1e-5)

    def test_photo_sky_is_transparent_above_the_recorded_landscape(self):
        im=np.full((256,512,4),255,'u1');im[128:,:,:3]=90
        out=landscape_alpha(im)
        self.assertEqual(int(out[90,250,3]),0);self.assertEqual(int(out[145,250,3]),255)
        np.testing.assert_array_equal(out[:,:,:3],im[:,:,:3])


if __name__=='__main__':unittest.main()
