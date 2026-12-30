#!/usr/bin/env python3
"""Build real Hyperion geometry and honestly labelled image-informed Pluto meshes.

Binary SURF01: 8-byte magic, uint32 vertex/face counts, float32 xyz km,
float32 normals, uint8 RGBA (A = photographic confidence), uint32 triangles.
The reference photographs and orbital/physical catalogue values are untouched.
"""
import argparse
import hashlib
import json
import math
import struct
from pathlib import Path
import numpy as np
from PIL import Image, ImageFilter, ImageDraw
from acquire_solar_detail import ROOT, CACHE, request
from build_solar_system import build
OUT = ROOT / 'solar_models'
HYPERION_URL = 'https://sbn.psi.edu/pds/shape-models/files/SATURN_SMALL_MOONS/hyperion_30k_plt.tab.obj'
HYPERION_SOURCE = 'https://sbn.psi.edu/pds/resource/doi/saturnsatshape_1.0.html'
SHAPE_SOURCE = 'https://iopscience.iop.org/article/10.3847/PSJ/acde77'
NAMES = ['Hyperion','Styx','Nix','Kerberos','Hydra']

def unit(a):
    return a / np.maximum(np.linalg.norm(a, axis=-1, keepdims=True), 1e-20)

def normals(v, f):
    face = np.cross(v[f[:,1]]-v[f[:,0]], v[f[:,2]]-v[f[:,0]])
    if np.einsum('ij,ij->i', face, v[f].mean(axis=1)).sum() < 0:
        f = f[:,[0,2,1]]
        face *= -1
    n = np.zeros_like(v)
    for k in range(3): np.add.at(n, f[:,k], face)
    return unit(n), f

def photo(name, file, crop=None):
    im = Image.open(file).convert('RGB')
    if crop is not None: im=im.crop(tuple(int(v*s)for v,s in zip(crop,[im.width,im.height,im.width,im.height])))
    if name == 'Hydra': im = im.crop((int(im.width*.53),0,im.width,im.height))
    im.thumbnail((768,768),Image.Resampling.LANCZOS)
    a = np.array(im).astype(float)
    lum = a @ np.array([.2126,.7152,.0722])
    border = np.r_[lum[:5].ravel(),lum[-5:].ravel(),lum[:,:5].ravel(),lum[:,-5:].ravel()]
    threshold = max(15.,float(np.percentile(border,90))+16.)
    mask = Image.fromarray((lum > threshold).astype('uint8')*255)
    # Retain dark crater interiors enclosed by the observed silhouette.
    flood = mask.copy(); ImageDraw.floodfill(flood,(0,0),128)
    mask = Image.fromarray((np.array(flood)!=128).astype('uint8')*255)
    y,x = np.nonzero(np.array(mask))
    cov = np.cov(np.stack((x,y))); _,vec = np.linalg.eigh(cov)
    axis = vec[:,-1]; angle = math.degrees(math.atan2(axis[1],axis[0]))
    im = im.rotate(angle,Image.Resampling.BICUBIC,expand=True)
    mask = mask.rotate(angle,Image.Resampling.NEAREST,expand=True)
    box = mask.getbbox(); im = im.crop(box); mask = mask.crop(box)
    a = np.array(im).astype(float); m = np.array(mask).astype(float)/255
    lum = a @ np.array([.2126,.7152,.0722])
    sigma = max(3.,min(im.size)/13.)
    def blur(a):return np.array(Image.fromarray(np.uint8(np.clip(a,0,255))).filter(ImageFilter.GaussianBlur(sigma))).astype(float)
    smooth = blur(lum*m)/np.maximum(blur(m*255)/255,.02)
    median = float(np.median(lum[m>.5])); base = np.median(a[(m>.5)&(lum>median*.7)],axis=0)
    flat = np.clip(a*(median/np.maximum(smooth,10))[...,None]**.65,0,245)
    contrast = np.clip((lum-smooth)/np.maximum(smooth,30),-.5,.5)
    confidence = np.array(mask.filter(ImageFilter.GaussianBlur(max(1.,min(im.size)/90.)))).astype(float)/255
    return dict(rgb=flat,mask=confidence,contrast=contrast,base=base,box=box,angle=angle,size=im.size)

def sample(a, x, y):
    h,w=a.shape[:2]; xx=np.clip((x+1)*.5*(w-1),0,w-1); yy=np.clip((1-y)*.5*(h-1),0,h-1)
    ix=xx.astype(int);iy=yy.astype(int);jx=np.minimum(ix+1,w-1);jy=np.minimum(iy+1,h-1);fx=xx-ix;fy=yy-iy
    if a.ndim==3:fx=fx[:,None];fy=fy[:,None]
    return a[iy,ix]*(1-fx)*(1-fy)+a[iy,jx]*fx*(1-fy)+a[jy,ix]*(1-fx)*fy+a[jy,jx]*fx*fy

def irregular(name, axes, ph):
    rows,cols=(24,48)if name=='Styx'else(72,144)
    t=np.cos(np.linspace(math.pi,0,rows+1))[:,None]*np.ones((1,cols))
    theta=np.ones((rows+1,1))*np.arange(cols)[None,:]*2*math.pi/cols
    shell=np.sqrt(np.maximum(0,1-t*t))
    if name=='Kerberos':
        large=np.sqrt(np.maximum(0,1-((t+.42)/.58)**2))
        small=.7*np.sqrt(np.maximum(0,1-((t-.48)/.52)**2))
        shell=(large**8+small**8)**(1/8)
    elif name=='Hydra':shell*=1-.28*np.exp(-((t-.05)/.2)**2)+.09*np.sin(2.6*math.pi*t)
    elif name=='Nix':shell*=1-.13*t-.055*np.cos(3.1*math.pi*t)
    else:shell*=1-.11*t+.035*np.cos(3*math.pi*t)
    rough=(.045*np.sin(3*theta+2*t)+.028*np.cos(5*theta-3*t))*shell
    x=axes[0]*t
    y=axes[1]*shell*(1+rough)*np.cos(theta)
    z=axes[2]*shell*(1-rough*.7)*np.sin(theta)
    v=np.stack((x,y,z),axis=-1).reshape(-1,3)
    # Only the observed side receives low-amplitude, explicitly inferred contrast relief.
    if name!='Styx':
        q=v/np.array(axes)
        weight=np.clip((q[:,2]+.03)/.5,0,1)*sample(ph['mask'],q[:,0],q[:,1])
        relief=sample(ph['contrast'],q[:,0],q[:,1])*weight*axes[0]*.028
        v+=unit(v)*relief[:,None]
    f=[]
    for i in range(rows):
        for j in range(cols):
            a=i*cols+j;b=i*cols+(j+1)%cols;c=a+cols;d=b+cols
            f.extend([[a,c,b],[b,c,d]])
    f=np.array(f,dtype=np.uint32)
    # Weld the axial poles so the surface is closed and normals remain continuous.
    _,keep,remap=np.unique(np.round(v,10),axis=0,return_index=True,return_inverse=True)
    v=v[keep]; f=remap[f].astype(np.uint32)
    area=np.linalg.norm(np.cross(v[f[:,1]]-v[f[:,0]],v[f[:,2]]-v[f[:,0]]),axis=1)
    f=f[area>1e-10]
    # Keep the existing published approximate dimensions, without enlarging bodies.
    lo=v.min(0);hi=v.max(0);v=(v-(lo+hi)/2)/(hi-lo)*2*np.array(axes)
    return v,f

def hyperion(refresh):
    path=CACHE/'hyperion_30k_plt.tab.obj'
    data=request(HYPERION_URL,path,refresh)
    v=[];f=[]
    for line in data.decode().splitlines():
        p=line.split()
        if p and p[0]=='v':v.append(list(map(float,p[1:4])))
        elif p and p[0]=='f':f.append([int(q.split('/')[0])-1 for q in p[1:4]])
    v=np.array(v);f=np.array(f,dtype=np.uint32)
    # Rigidly rotate the archive coordinates to principal axes for approximate photo registration.
    _,axes=np.linalg.eigh(np.cov(v.T));matrix=axes[:,::-1]
    if np.linalg.det(matrix)<0:matrix[:,-1]*=-1
    return v@matrix,f,dict(raw_file='solar_sources/'+path.name,sha256=hashlib.sha256(data).hexdigest(),rotation=matrix.tolist(),original_vertices=len(v),original_triangles=len(f),source=HYPERION_SOURCE)

def bake(v,f,ph,projection_vertices=None):
    n,f=normals(v,f);projected=v if projection_vertices is None else projection_vertices;lo=projected.min(0);hi=projected.max(0);q=(projected-(lo+hi)/2)/(hi-lo)*2
    front=np.clip((q[:,2]+.05)/.55,0,1);front=front*front*(3-2*front)
    weight=front*sample(ph['mask'],q[:,0],q[:,1])
    observed=sample(ph['rgb'],q[:,0],q[:,1])
    fallback=ph['base'][None,:]*(.93+.055*np.sin(q[:,0]*13+q[:,1]*7)*np.cos(q[:,2]*11))[:,None]
    colors=observed*weight[:,None]+fallback*(1-weight[:,None])
    # Mesh concavity supplies gentle cavity darkening, not painted specular highlights.
    mean=np.zeros_like(v);count=np.zeros(len(v))
    for a,b in [(0,1),(1,2),(2,0),(1,0),(2,1),(0,2)]:np.add.at(mean,f[:,a],v[f[:,b]]);np.add.at(count,f[:,a],1)
    delta=np.einsum('ij,ij->i',v-mean/np.maximum(count[:,None],1),n)
    ao=np.exp(np.minimum(0,delta)/max(np.ptp(v,axis=0)) * 30).clip(.60,1)
    colors=np.uint8(np.clip(colors*ao[:,None],0,255))
    return n,f,np.c_[colors,np.uint8(np.clip(weight*255,0,255))]

def main(refresh=False):
    OUT.mkdir(exist_ok=True)
    d=build();parents=d['star']['planetary_system'];lookup={m['name']:(p,m)for p in parents for m in p.get('moons',[])}
    manifest=ROOT/'surface-models.json';patches=json.loads(manifest.read_text())['patches'] if manifest.exists()else{}
    for name in NAMES:
        parent,body=lookup[name];ph=photo(name,ROOT/body['observation']['path']);print(name,ph['size'],flush=True)
        if name=='Hyperion':v,f,provenance=hyperion(refresh);kind='archived_cassini_shape';note='Cassini-derived PDS shape mesh (Thomas et al. 2018), kept in physical kilometres. Photograph projected onto the approximate observed side; image registration and unseen-side colouring are inferred.'
        else:
            v,f=irregular(name,body['shape_axes_km'],ph);provenance=dict(source=SHAPE_SOURCE);kind='image_informed_approximation'
            note='Image-informed irregular shape constrained to the published approximate dimensions. Photograph projected onto one side; unseen shape/colour and contrast-derived relief are inferred, not a measured terrain model.'
            if name=='Styx':note='Coarse image-informed irregular shape constrained to published dimensions. Styx is only a few resolved pixels across; no small craters or fine measured terrain are claimed.'
        n,f,colors=bake(v,f,ph)
        file=OUT/(name.lower()+'.smesh')
        blob=b'SURF01\0\0'+struct.pack('<II',len(v),len(f))+np.asarray(v,dtype='<f4').tobytes()+np.asarray(n,dtype='<f4').tobytes()+np.asarray(colors,dtype='u1').tobytes()+np.asarray(f,dtype='<u4').tobytes()
        file.write_bytes(blob)
        world=np.array(parent['states'][0][1:4])+np.array(body['states'][0][1:4]);ra=math.atan2(world[1],world[0])+math.pi/6;dec=math.asin(world[2]/np.linalg.norm(world))
        basis=[[math.sin(ra),-math.cos(ra),0],[-math.sin(dec)*math.cos(ra),-math.sin(dec)*math.sin(ra),math.cos(dec)],[-math.cos(dec)*math.cos(ra),-math.cos(dec)*math.sin(ra),-math.sin(dec)]]
        meta=dict(path='solar_models/'+file.name,sha256=hashlib.sha256(blob).hexdigest(),vertices=len(v),triangles=len(f),bounds_km=[v.min(0).tolist(),v.max(0).tolist()],max_radius_km=float(np.linalg.norm(v,axis=1).max()),kind=kind,source_page=HYPERION_SOURCE if name=='Hyperion'else SHAPE_SOURCE,credit='Thomas, Joseph & Ansty / NASA PDS / Cassini ISS' if name=='Hyperion'else 'Starmaps image-informed approximation / New Horizons / published dimensions',note=note,basis_icrf=basis,photo_source=body['observation']['source_page'],photo_sha256=body['observation']['sha256'],photo_vertex_fraction=float((colors[:,3]>127).mean()),provenance=provenance,photo_processing=dict(crop_box=ph['box'],rotation_deg=ph['angle'],projected_size=ph['size'],method='Foreground crop; principal-axis alignment; broad illumination flattening; projected vertex colour; no image-plane billboard'))
        patches[name]=dict(surface_model=meta,surface_note=note+' Actual tumbling attitude is not predicted. Real source photographs remain in the panel.')
    (ROOT/'surface-models.json').write_text(json.dumps(dict(format='starmaps.surface-models.v1',patches=patches),indent=2)+'\n')
    (ROOT/'solar-system.json').write_text(json.dumps(build(),separators=(',',':'))+'\n')
    print('Saved five irregular surface meshes.',flush=True)
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--refresh',action='store_true');main(parser.parse_args().refresh)
