import unittest

import numpy as np

from starmaps.gaia_spokes import (evidence_partition, cloud_cones, accumulate,
    GROUPS, SKY_HEIGHT, LONGITUDE_BINS, RADIAL_BINS, CONE_DISTANCE_EDGES)


class EvidenceTests(unittest.TestCase):
    def test_partition_separates_native_models_and_requires_explicit_quality(self):
        p=np.array([1., 1., 1., 1., -1., np.nan, np.nan, 1., 1., 1.])
        e=np.array([.1, .1, .1, .1, 1., np.nan, np.nan, .1, .1, 0.])
        native=np.array([8., 8., np.nan, np.nan, np.nan, 3., np.nan, 4., np.nan, np.nan])
        prob=np.array([1.,1.,1.,1.,1.,1.,1.,.8999,1.,1.])
        clear=np.array([True,False,True,True,True,True,True,True,True,True])
        ruwe=np.array([1.,1.,1.4,1.40001,1.,1.,1.,1.,0.,1.])
        base, stars, snr, quality=evidence_partition(p,e,native,prob,clear,ruwe)
        np.testing.assert_array_equal(base,[0,2,0,1,1,2,255,255,1,255])
        self.assertFalse(quality[1])
        self.assertFalse(quality[8])
        self.assertFalse(stars[7])
        self.assertEqual(snr[0],10.)

    def test_cones_are_direction_masks(self):
        l,b=np.deg2rad([280.4652,-32.8884])
        centre=np.array([np.cos(b)*np.cos(l),np.cos(b)*np.sin(l),np.sin(b)])
        dirs=np.column_stack([centre,-centre,[1.,0.,0.]])
        np.testing.assert_array_equal(cloud_cones(dirs),[1,0,0])

    def test_every_point_and_overlapping_control_is_accounted_for(self):
        points=np.zeros((8,2,7,24,32),dtype=np.uint32)
        sky=np.zeros((9,SKY_HEIGHT,LONGITUDE_BINS),dtype=np.uint32)
        polar=np.zeros((8,RADIAL_BINS,LONGITUDE_BINS),dtype=np.uint32)
        cone=np.zeros((8,2,len(CONE_DISTANCE_EDGES)-1),dtype=np.uint64)
        # A nearby measured star, a distant weak source outside the camera,
        # a native-model star, and an unplaced star in the observed sky.
        dirs=np.array([[1.,1.,0.,0.],[0.,0.,1.,0.],[0.,0.,0.,1.]])
        base=np.array([0,1,2,255],dtype=np.uint8)
        stars=np.ones(4,dtype=np.bool_)
        snr=np.array([20.,-1.,2.,-np.inf])
        quality=np.array([True,False,True,False])
        cloud=np.array([0,1,0,0],dtype=np.uint8)
        # Deliberately different saved value tests that the geometric control
        # actually uses 1/parallax, rather than relabelling a posterior draw.
        revised=np.array([10.,100.,2.,np.nan])
        counts=accumulate(points,sky,polar,cone,dirs,np.array([2.,-1.,.5,np.nan]),
                          revised,base,stars,snr,quality,cloud,np.zeros(4,dtype=np.uint8))
        self.assertEqual(counts[0,0],1)
        self.assertEqual(counts[0,2],1)
        self.assertEqual(counts[4,2],0)
        self.assertEqual(counts[1,0],1)
        self.assertEqual(counts[1,5],1)
        self.assertEqual(counts[1,7],1)
        self.assertEqual(counts[1,8],1)
        self.assertEqual(counts[7,0],0)
        self.assertEqual(sky[-1].sum(),4)
        self.assertEqual(cone[1,0].sum(),1)
        np.testing.assert_array_equal(points[5]+points[6],points[1])
        for g in range(len(GROUPS)):
            self.assertEqual(sky[g].sum(),counts[g,0])
            for v in range(2):
                self.assertEqual(points[g,v].sum()+counts[g,5+2*v],counts[g,0])

    def test_batch_accumulation_matches_single_pass(self):
        rng=np.random.default_rng(42)
        n=101
        dirs=rng.normal(size=(3,n)); dirs/=np.linalg.norm(dirs,axis=0)
        p=rng.uniform(.1,2.,n); revised=rng.uniform(.1,100.,n)
        base=rng.integers(0,3,n,dtype=np.uint8)
        stars=np.ones(n,dtype=np.bool_); snr=rng.uniform(10.,40.,n)
        quality=rng.random(n)>.5; cloud=rng.integers(0,3,n,dtype=np.uint8)
        colours=rng.integers(0,7,n,dtype=np.uint8)
        def buffers():
            return (np.zeros((8,2,7,24,32),dtype=np.uint32),
                    np.zeros((9,SKY_HEIGHT,LONGITUDE_BINS),dtype=np.uint32),
                    np.zeros((8,RADIAL_BINS,LONGITUDE_BINS),dtype=np.uint32),
                    np.zeros((8,2,len(CONE_DISTANCE_EDGES)-1),dtype=np.uint64))
        a,b=buffers(),buffers()
        expected=accumulate(*a,dirs,p,revised,base,stars,snr,quality,cloud,colours)
        actual=np.zeros_like(expected)
        for lo,hi in [(0,37),(37,n)]:
            actual+=accumulate(*b,dirs[:,lo:hi],p[lo:hi],revised[lo:hi],base[lo:hi],
                               stars[lo:hi],snr[lo:hi],quality[lo:hi],cloud[lo:hi],colours[lo:hi])
        np.testing.assert_array_equal(actual,expected)
        for first,second in zip(a,b):
            np.testing.assert_array_equal(first,second)


if __name__=='__main__':
    unittest.main()
