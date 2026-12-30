"""Explicit host-distance assumptions for the Gaia membership diagnostic."""
import numpy as np
from scipy.special import ndtri, stdtr, stdtrit

from starmaps.galaxy_distance import source_quantiles

CLOUD_DISTANCE_KPC=np.array([49.6,62.8])
# Physical-depth assumptions for members without usable dedicated fits. These
# are diagnostic model choices, not errors on the measured host mean distance.
CLOUD_DEPTH_KPC=np.array([2.,6.])
CLOUD_FOOTPRINTS=[(81.28,-69.78,15.),(12.75,-73.12,10.)]
CLOUD_SCORE_CUT=.01
CLOUD_FOOTPRINT_GUARD_DEG=.05


def unit_vectors(ra,dec):
    r,d=np.deg2rad(ra),np.deg2rad(dec)
    return np.array([np.cos(d)*np.cos(r),np.cos(d)*np.sin(r),np.sin(d)])


def cloud_distances(ids,p_lmc,p_smc,median,lower,upper,ra=None,dec=None,score_cut=.9):
    p_lmc,p_smc=np.asarray(p_lmc,dtype=float),np.asarray(p_smc,dtype=float)
    lmc=np.isfinite(p_lmc)&(p_lmc>score_cut) if score_cut==CLOUD_SCORE_CUT else np.isfinite(p_lmc)&(p_lmc>=score_cut)
    smc=np.isfinite(p_smc)&(p_smc>score_cut) if score_cut==CLOUD_SCORE_CUT else np.isfinite(p_smc)&(p_smc>=score_cut)
    if ra is not None:
        directions=unit_vectors(ra,dec)
        masks=[]
        for a,b,radius in CLOUD_FOOTPRINTS:
            centre=unit_vectors(np.array([a]),np.array([b]))[:,0]
            masks.append(directions.T@centre>=np.cos(np.deg2rad(radius+CLOUD_FOOTPRINT_GUARD_DEG)))
        lmc &=masks[0];smc &=masks[1]
    eligible=lmc^smc
    index=smc.astype(int)
    centre=CLOUD_DISTANCE_KPC[index]
    depth=CLOUD_DEPTH_KPC[index]
    refit=(np.isfinite(median)&np.isfinite(lower)&np.isfinite(upper)&(lower>0)
           &(lower<=median)&(median<=upper)&(median>=.5*centre)&(median<=1.5*centre))
    q=source_quantiles(ids,seed=20261230)
    distance=centre+depth*ndtri(q)
    assert np.all(distance>0)
    distance[refit]=median[refit]
    # 1: dedicated native Cloud refit median. 2: explicit host/depth draw.
    method=np.where(refit,1,2).astype(np.uint8)
    return eligible,index+1,distance,method


def cluster_distances(ids,ra,dec,host_ra,host_dec,mean,half_light_pc,tidal_pc):
    direction=unit_vectors(ra,dec)
    centre=unit_vectors(host_ra,host_dec)
    cosine=np.clip(np.sum(direction*centre,axis=0),-1,1)
    projected=mean*np.sqrt(np.maximum(0,1-cosine*cosine))
    scale=.5*np.sqrt((half_light_pc/1000.)**2+projected**2)
    radius=tidal_pc/1000.
    inside=projected<radius
    chord=np.sqrt(np.maximum(0,radius**2-projected**2))
    midpoint=mean*cosine
    zlow=np.maximum(-chord,-midpoint+1e-6)
    lo=stdtr(4,zlow/scale);hi=stdtr(4,chord/scale)
    q=source_quantiles(ids,seed=20261231)
    u=np.clip(lo+(hi-lo)*q,1e-12,1-1e-12)
    distance=midpoint+scale*stdtrit(4,u)
    # Published outer members can be beyond the adopted spherical tidal model.
    # Keep their identified host's point distance, explicitly marking that depth
    # is unresolved, rather than fabricating a halo extent.
    distance[~inside]=mean[~inside]
    assert np.all(np.isfinite(distance)&(distance>0))
    return distance,np.where(inside,3,4).astype(np.uint8)


def contradictory_parallax(parallax,error,ruwe,explicit_clear,host_distance,host_support):
    usable=np.isfinite(parallax)&np.isfinite(error)&(error>0)
    snr=np.divide(parallax,error,out=np.full(len(parallax),-np.inf),where=usable)
    strong=usable&(snr>=10)&explicit_clear&np.isfinite(ruwe)&(ruwe>0)&(ruwe<=1.4)
    sigma=np.sqrt(error**2+(host_support/host_distance**2)**2)
    return strong&(np.abs(parallax-1/host_distance)>5*sigma)
