"""Error-convolved kinematic mixtures for diagnostic membership extensions.

Features are (10*parallax, pmra, pmdec), in scaled mas / mas yr^-1.
All three native correlations enter the measurement covariance. Photometry is
used only to condition the foreground distribution; BP/RP is never required.
"""
import numpy as np
from numba import njit
from scipy.special import expit,logsumexp
from scipy.cluster.vq import kmeans2

LOG2PI=np.log(2*np.pi)


def coordinates(ra,dec,centre_ra,centre_dec):
    a,d=np.deg2rad(ra),np.deg2rad(dec);a0,d0=np.deg2rad([centre_ra,centre_dec])
    cosine=np.sin(d)*np.sin(d0)+np.cos(d)*np.cos(d0)*np.cos(a-a0)
    x=np.cos(d)*np.sin(a-a0)/cosine*180/np.pi
    y=(np.sin(d)*np.cos(d0)-np.cos(d)*np.sin(d0)*np.cos(a-a0))/cosine*180/np.pi
    angle=np.rad2deg(np.arccos(np.clip(cosine,-1,1)))
    return x,y,angle


def measurements(a):
    n=len(a['parallax']);y=np.column_stack([a['parallax']*10,a['pmra'],a['pmdec']]).astype(float)
    errors=np.column_stack([a['parallax_error']*10,a['pmra_error'],a['pmdec_error']]).astype(float)
    e=np.zeros((n,3,3));e[:,range(3),range(3)]=errors**2
    for i,j,name in [(0,1,'parallax_pmra_corr'),(0,2,'parallax_pmdec_corr'),(1,2,'pmra_pmdec_corr')]:
        e[:,i,j]=e[:,j,i]=a[name]*errors[:,i]*errors[:,j]
    valid=np.isfinite(y).all(1)&np.isfinite(e).all((1,2))&(errors>0).all(1)
    valid&=np.isfinite(a['ruwe'])&(a['ruwe']>0)&(a['ruwe']<=3)
    for name in ['parallax_pmra_corr','parallax_pmdec_corr','pmra_pmdec_corr']:
        valid&=np.isfinite(a[name])&(np.abs(a[name])<=1)
    good=np.flatnonzero(valid)
    if len(good):
        eigen=np.linalg.eigvalsh(e[good]);valid[good]&=eigen[:,0]>-1e-8*np.maximum(eigen[:,-1],1e-20)
    # Explicit conservative diagnostic noise inflation, not a Gaia calibration.
    inflation=np.maximum(1,np.nan_to_num(a['ruwe'],nan=3))
    clear=np.array([v is False or isinstance(v,(bool,np.bool_)) and not v for v in a['unreliable_astrometry']])
    inflation*=np.where(clear,1.,2.)
    e*=inflation[:,None,None]**2
    e[:,0,0]+=.2**2  # 0.02 mas systematic nuisance floor, scaled by 10.
    e[:,1,1]+=.03**2;e[:,2,2]+=.03**2
    e[~valid]=np.eye(3);y[~valid]=0
    return y,e,valid


@njit(cache=True)
def inverse3(a,b,c,d,e,f):
    aa=d*f-e*e;bb=c*e-b*f;cc=b*e-c*d;dd=a*f-c*c;ee=b*c-a*e;ff=a*d-b*b
    det=a*aa+b*bb+c*cc
    if det<=1e-24:det=1e-24
    return aa/det,bb/det,cc/det,dd/det,ee/det,ff/det,np.log(det)


@njit(cache=True)
def gaussian(y,errors,means,covariance):
    result=np.empty(len(y))
    for i in range(len(y)):
        c=covariance;v=errors[i]
        a,b,d,e,f,g,ld=inverse3(c[0,0]+v[0,0],c[0,1]+v[0,1],c[0,2]+v[0,2],c[1,1]+v[1,1],c[1,2]+v[1,2],c[2,2]+v[2,2])
        x,z,w=y[i]-means[i]
        quad=a*x*x+e*z*z+g*w*w+2*(b*x*z+d*x*w+f*z*w)
        result[i]=-.5*(3*LOG2PI+ld+quad)
    return result


@njit(cache=True)
def mixture_logpdf(y,errors,weights,means,covs):
    result=np.empty(len(y))
    for i in range(len(y)):
        values=np.empty(len(weights))
        for k in range(len(weights)):
            c=covs[k];v=errors[i]
            a,b,d,e,f,g,ld=inverse3(c[0,0]+v[0,0],c[0,1]+v[0,1],c[0,2]+v[0,2],c[1,1]+v[1,1],c[1,2]+v[1,2],c[2,2]+v[2,2])
            x,z,w=y[i]-means[k]
            values[k]=np.log(weights[k])-.5*(3*LOG2PI+ld+a*x*x+e*z*z+g*w*w+2*(b*x*z+d*x*w+f*z*w))
        maximum=np.max(values);result[i]=maximum+np.log(np.exp(values-maximum).sum())
    return result


@njit(cache=True)
def xd_step(y,errors,weights,means,covs):
    n,k=len(y),len(weights);mass=np.zeros(k);first=np.zeros((k,3));second=np.zeros((k,3,3))
    for i in range(n):
        logs=np.empty(k);latent=np.empty((k,3));uncertainty=np.empty((k,3,3))
        for j in range(k):
            c=covs[j];v=errors[i]
            a,b,d,e,f,g,ld=inverse3(c[0,0]+v[0,0],c[0,1]+v[0,1],c[0,2]+v[0,2],c[1,1]+v[1,1],c[1,2]+v[1,2],c[2,2]+v[2,2])
            inv=np.array([[a,b,d],[b,e,f],[d,f,g]])
            delta=y[i]-means[j];gain=c@inv
            latent[j]=means[j]+gain@delta;uncertainty[j]=c-gain@c
            logs[j]=np.log(weights[j])-.5*(3*LOG2PI+ld+delta@inv@delta)
        maximum=np.max(logs);r=np.exp(logs-maximum);r/=r.sum()
        for j in range(k):
            mass[j]+=r[j];first[j]+=r[j]*latent[j]
            second[j]+=r[j]*(uncertainty[j]+np.outer(latent[j],latent[j]))
    for j in range(k):
        if mass[j]<1e-6:continue
        means[j]=first[j]/mass[j]
        c=second[j]/mass[j]-np.outer(means[j],means[j]);c=(c+c.T)/2
        values,vectors=np.linalg.eigh(c)
        covs[j]=(vectors*np.maximum(values,.0025))@vectors.T
    weights=np.maximum(mass/n,.001);weights/=weights.sum()
    return weights,means,covs


def fit_field(y,e,seed=42,components=4,iterations=12):
    keep=np.isfinite(y).all(1)&(np.abs(y)<[100,200,200]).all(1)
    y,e=y[keep],e[keep]
    if len(y)<150:raise ValueError('Insufficient independent foreground controls')
    rng=np.random.default_rng(seed)
    if len(y)>2000:
        take=rng.choice(len(y),2000,replace=False);y,e=y[take],e[take]
    scale=np.maximum(np.std(y,axis=0),.5)
    centres,_=kmeans2(y/scale,components,minit='++',seed=seed,iter=10)
    means=centres*scale;cov=np.cov(y.T)-np.median(e,axis=0);values,vectors=np.linalg.eigh((cov+cov.T)/2)
    cov=(vectors*np.maximum(values,.05))@vectors.T
    covs=np.repeat(cov[None],components,axis=0);weights=np.full(components,1/components)
    for _ in range(iterations):weights,means,covs=xd_step(y,e,weights,means,covs)
    # A broad tail protects against assigning outlying foreground velocities.
    weights=np.r_[weights*.99,.01];means=np.vstack([means,np.zeros(3)])
    covs=np.concatenate([covs,np.diag([100**2,200**2,200**2])[None]])
    return {'weights':weights,'means':means,'covs':covs}


def basis(x,y,cloud=False):
    return np.column_stack([np.ones(len(x)),x,y,x*x,x*y,y*y]) if cloud else np.column_stack([np.ones(len(x)),x,y])


def fit_members(y,e,x,z,cloud=False):
    design=basis(x,z,cloud);keep=np.ones(len(y),dtype=bool)
    coefficients=np.zeros((design.shape[1],3));intrinsic=np.diag([.1**2,.08**2,.08**2])
    for iteration in range(5):
        for j in range(3):
            # Parallax uses a shared astrometric centroid, not a fitted depth map.
            d=design[:,:1] if j==0 else design
            w=1/(e[:,j,j]+intrinsic[j,j]);w*=keep
            beta=np.linalg.lstsq(d*np.sqrt(w)[:,None],y[:,j]*np.sqrt(w),rcond=None)[0]
            coefficients[:,j]=0;coefficients[:len(beta),j]=beta
        residual=y-design@coefficients
        scatter=np.cov(residual[keep].T)-np.mean(e[keep],axis=0)
        values,vectors=np.linalg.eigh((scatter+scatter.T)/2)
        intrinsic=(vectors*np.maximum(values,.0025))@vectors.T
        normalized=np.sum(residual**2/(np.diagonal(e,axis1=1,axis2=2)+np.diag(intrinsic)),axis=1)
        keep=normalized<25
        if keep.sum()<50:raise ValueError('Too few consistent published member anchors')
    return {'coefficients':coefficients,'covariance':intrinsic,'cloud':cloud,'fit_rows':int(keep.sum())}


def member_logpdf(y,e,x,z,model):
    return gaussian(y,e,basis(x,z,model['cloud'])@model['coefficients'],model['covariance'])


def magnitude_bin(g):
    return np.where(g<18.5,0,np.where(g<20.5,1,2)).astype(np.uint8)


def field_logpdf(y,e,g,models):
    result=np.empty(len(y));bins=magnitude_bin(g)
    for i,model in enumerate(models):
        take=bins==i
        result[take]=mixture_logpdf(y[take],e[take],model['weights'],model['means'],model['covs'])
    return result


def probabilities(log_bayes_factor,prior):
    prior=np.clip(prior,1e-6,1-1e-6)
    return expit(np.clip(log_bayes_factor,-700,700)+np.log(prior)-np.log1p(-prior))


def fit_fraction(logbf,initial=.2,positive=None,negative=None):
    value=np.clip(initial,.001,.95)
    for _ in range(30):
        p=probabilities(logbf,value)
        if positive is not None:p[positive]=1
        if negative is not None:p[negative]=0
        revised=np.clip((p.sum()+1)/(len(p)+2),.0001,.98)
        if abs(revised-value)<1e-5:break
        value=revised
    return float(value)
