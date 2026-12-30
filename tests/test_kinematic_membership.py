import unittest
import numpy as np
from scipy.stats import multivariate_normal
from starmaps.kinematic_membership import gaussian,mixture_logpdf,measurements,probabilities,fit_members,member_logpdf,fit_field


class KinematicTests(unittest.TestCase):
    def test_full_covariance_likelihood_matches_scipy(self):
        rng=np.random.default_rng(42);n=100
        a=rng.normal(size=(n,3,3));errors=a@np.swapaxes(a,1,2)+np.eye(3)*.1
        y=rng.normal(size=(n,3));means=rng.normal(size=(n,3));cov=np.diag([.01,.04,.09])
        expected=np.array([multivariate_normal.logpdf(y[i],means[i],errors[i]+cov) for i in range(n)])
        np.testing.assert_allclose(gaussian(y,errors,means,cov),expected,rtol=1e-12,atol=1e-12)
        one=mixture_logpdf(y,errors,np.ones(1),means[:1],cov[None])
        np.testing.assert_allclose(one,gaussian(y,errors,np.repeat(means[:1],n,axis=0),cov))

    def test_missing_bp_rp_does_not_remove_valid_astrometry(self):
        a={'parallax':np.array([.02,.1]),'pmra':np.array([1.8,1.9]),'pmdec':np.array([.3,.4]),
           'parallax_error':np.array([.1,.2]),'pmra_error':np.array([.2,.3]),'pmdec_error':np.array([.2,.3]),
           'parallax_pmra_corr':np.array([.1,np.nan]),'parallax_pmdec_corr':np.zeros(2),
           'pmra_pmdec_corr':np.array([.3,0]),'ruwe':np.ones(2),'unreliable_astrometry':np.array([False,False])}
        y,e,valid=measurements(a)
        np.testing.assert_array_equal(valid,[True,False])
        self.assertAlmostEqual(e[0,0,1],.1*1.*.2)
        self.assertTrue(np.all(np.linalg.eigvalsh(e)>0))

    def test_precise_foreground_is_distinct_from_cloud(self):
        e=np.repeat(np.eye(3)[None]*.01,2,axis=0)
        y=np.array([[.2,1.9,.3],[10.,1.9,.3]])
        mean=np.repeat([[.2,1.9,.3]],2,axis=0)
        cloud=gaussian(y,e,mean,np.eye(3)*.02)
        foreground=mixture_logpdf(y,e,np.ones(1),np.array([[3.,0.,0.]]),np.array([np.diag([10.,10.,10.])]))
        p=probabilities(cloud-foreground,.9)
        self.assertGreater(p[0],.99);self.assertLess(p[1],1e-10)

    def test_spatial_motion_gradient_is_learned_without_distance_labels(self):
        rng=np.random.default_rng(7);n=1000;x=rng.uniform(-1,1,n);z=rng.uniform(-1,1,n)
        y=np.column_stack([np.full(n,.2),1.9+.3*x,.3-.2*z])+rng.normal(0,.05,(n,3))
        e=np.repeat(np.eye(3)[None]*.05**2,n,axis=0)
        model=fit_members(y,e,x,z)
        self.assertAlmostEqual(model['coefficients'][1,1],.3,delta=.02)
        self.assertAlmostEqual(model['coefficients'][2,2],-.2,delta=.02)
        self.assertTrue(np.isfinite(member_logpdf(y,e,x,z,model)).all())

    def test_error_deconvolved_foreground_fit_stays_positive_definite(self):
        rng=np.random.default_rng(42);n=500
        y=rng.normal(size=(n,3))+np.where(np.arange(n)[:,None]<250,[-2,1,0],[2,-1,0])
        e=np.repeat(np.eye(3)[None]*.04,n,axis=0)
        model=fit_field(y,e,seed=12,components=2,iterations=3)
        self.assertAlmostEqual(model['weights'].sum(),1)
        self.assertTrue((np.linalg.eigvalsh(model['covs'])>0).all())
        self.assertTrue(np.isfinite(mixture_logpdf(y,e,model['weights'],model['means'],model['covs'])).all())

    def test_exact_cache_update_equals_full_reprojection(self):
        from starmaps.membership_render import project
        rng=np.random.default_rng(42);n=5000
        directions=rng.normal(size=(3,n));directions/=np.linalg.norm(directions,axis=0)
        before=rng.exponential(30,n);before[::37]=np.nan
        stars=rng.random(n)>.2;colours=rng.integers(0,7,n,dtype=np.uint8)
        changed=rng.choice(n,700,replace=False);after=before.copy();after[changed]=rng.exponential(50,len(changed))
        shape=(4,2,2,7,24,32)
        baseline=np.zeros(shape,dtype=np.uint32);direct=baseline.copy();subset=baseline.copy()
        project(baseline,directions,before,before,stars,colours)
        project(direct,directions,before,after,stars,colours)
        project(subset,directions[:,changed],before[changed],after[changed],stars[changed],colours[changed])
        for i in [0,2]:
            cached=baseline[i].astype(np.int64)-subset[i]+subset[i+1]
            self.assertTrue((cached>=0).all())
            np.testing.assert_array_equal(cached,direct[i+1])


if __name__=='__main__':unittest.main()
