import unittest
import numpy as np

from starmaps.membership_distance import cloud_distances,cluster_distances,contradictory_parallax


class MembershipDistanceTests(unittest.TestCase):
    def test_native_cloud_refits_missing_fits_and_ambiguous_membership(self):
        ids=np.arange(5,dtype=np.int64)+2**60
        eligible,group,distance,method=cloud_distances(ids,np.array([1.,1.,1.,.1,.1]),
            np.array([.1,.1,1.,1.,.1]),np.array([50.,1.,50.,63.,50.]),
            np.array([49.,.9,49.,62.,49.]),np.array([51.,1.1,51.,64.,51.]))
        np.testing.assert_array_equal(eligible,[True,True,False,True,False])
        self.assertEqual(distance[0],50.)
        self.assertEqual(distance[3],63.)
        self.assertEqual(method[0],1)
        self.assertEqual(method[1],2)
        self.assertGreater(distance[1],30.)
        self.assertEqual(group[3],2)

    def test_fallback_is_continuous_and_order_independent(self):
        ids=np.arange(1000,dtype=np.int64)+2**60
        one=np.ones(1000);zero=np.zeros(1000);missing=np.full(1000,np.nan)
        result=cloud_distances(ids,one,zero,missing,missing,missing)[2]
        backwards=cloud_distances(ids[::-1],one,zero,missing,missing,missing)[2][::-1]
        np.testing.assert_array_equal(result,backwards)
        self.assertGreater(np.ptp(result),5.)
        self.assertEqual(len(np.unique(result)),len(ids))

    def test_independent_cloud_scores_are_restricted_to_their_native_domains(self):
        ids=np.arange(4,dtype=np.int64)+2**60
        p_lmc=np.array([1.,1.,1.,0.]);p_smc=np.ones(4)
        missing=np.full(4,np.nan)
        eligible,group,_,_=cloud_distances(ids,p_lmc,p_smc,missing,missing,missing,
                         np.array([81.28,12.75,0.,81.28]),np.array([-69.78,-73.12,0.,-69.78]))
        np.testing.assert_array_equal(eligible,[True,True,False,False])
        np.testing.assert_array_equal(group[:2],[1,2])

    def test_published_clean_cut_rejects_missing_scores_and_the_threshold(self):
        ids=np.arange(4,dtype=np.int64)+2**60;missing=np.full(4,np.nan)
        eligible,_,_,_=cloud_distances(ids,np.array([.02,.01,np.nan,.001]),missing,missing,missing,missing,
            np.full(4,81.28),np.full(4,-69.78),score_cut=.01)
        np.testing.assert_array_equal(eligible,[True,False,False,False])

    def test_cluster_depth_uses_physical_radius_not_mean_distance_error(self):
        n=1000;ids=np.arange(n,dtype=np.int64)+2**60
        ra=np.linspace(-.1,.1,n);zero=np.zeros(n);mean=np.full(n,7.5)
        distance,method=cluster_distances(ids,ra,zero,zero,zero,mean,np.full(n,2.),np.full(n,50.))
        radius_squared=distance**2+mean**2-2*distance*mean*np.cos(np.deg2rad(ra))
        self.assertTrue(np.all(radius_squared<=.050001**2))
        self.assertTrue(np.all(method==3))
        self.assertLess(np.std(distance),.01)
        far,code=cluster_distances(ids[:1],np.array([3.]),zero[:1],zero[:1],zero[:1],mean[:1],np.array([2.]),np.array([50.]))
        self.assertEqual(code[0],4)
        self.assertEqual(far[0],7.5)

    def test_only_high_quality_conflicting_parallaxes_are_vetoed(self):
        result=contradictory_parallax(np.array([1.,1.,.01,1.,np.nan]),np.array([.01,.01,.1,.01,.01]),
            np.array([1.,1.,1.,2.,1.]),np.array([True,False,True,True,True]),np.full(5,50.),np.full(5,2.))
        np.testing.assert_array_equal(result,[True,False,False,False,False])


if __name__=='__main__':unittest.main()
