import unittest
import numpy as np

from starmaps.membership_render import project,sparse_delta


class MembershipRenderTests(unittest.TestCase):
    def test_sparse_changes_reconcile_both_cameras_and_source_selections(self):
        dirs=np.array([[0.,1.,0.,1.],[1.,0.,0.,0.],[0.,0.,1.,0.]])
        previous=np.array([1.,np.nan,2.,3.]);revised=np.array([50.,5.,2.,3.])
        stars=np.array([True,True,False,False]);colour=np.array([0,1,2,3],dtype=np.uint8)
        applied=np.array([True,True,False,False])
        maps=np.zeros((4,2,2,7,24,32),dtype=np.uint32)
        frames=project(maps,dirs,previous,revised,stars,colour)
        self.assertEqual(frames[0,0,0].sum(),3)
        self.assertEqual(frames[1,0,0].sum(),4)
        self.assertEqual(frames[1,0,0,1],1)
        self.assertEqual(frames[1,1,0,1],0)
        delta=np.zeros((2,2,2,7,24,32),dtype=np.int32)
        sparse_delta(delta,dirs,previous,revised,stars,colour,applied)
        np.testing.assert_array_equal(maps[0].astype(np.int64)+delta[0],maps[1])
        np.testing.assert_array_equal(maps[2].astype(np.int64)+delta[1],maps[3])


if __name__=='__main__':unittest.main()
