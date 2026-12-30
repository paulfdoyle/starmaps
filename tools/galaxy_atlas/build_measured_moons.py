#!/usr/bin/env python3
"""Bake archived Mars/Saturn moon shapes without rescaling or inventing relief.

Uses the existing Mars mosaics over full longitude/latitude; other bodies use
an explicitly approximate one-sided photo projection and subdued unseen colour.
All raw body-fixed mesh positions, features and original spacecraft photos remain.
"""
import argparse
import hashlib
import json
import math
import struct
import numpy as np
from PIL import Image
from acquire_solar_detail import ROOT
from acquire_irregular_moons import archived
from irregular_moon_sources import SOURCES
from build_irregular_moons import photo,bake,normals,sample,unit
from build_solar_system import build

def locked_basis(state):
    p=np.array(state[1:4]);velocity=np.array(state[4:7]);x=unit(-p);z=unit(np.cross(p,velocity));return np.array([x,unit(np.cross(z,x)),z])

def inspection_basis(parent,moon):
    world=np.array(parent['states'][0][1:4])+np.array(moon['states'][0][1:4]);ra=math.atan2(world[1],world[0])+math.pi/6;dec=math.asin(world[2]/np.linalg.norm(world))
    return np.array([[math.sin(ra),-math.cos(ra),0],[-math.sin(dec)*math.cos(ra),-math.sin(dec)*math.sin(ra),math.cos(dec)],[-math.cos(dec)*math.cos(ra),-math.cos(dec)*math.sin(ra),-math.sin(dec)]])

def mapped_colours(v,f,body):
    texture=body['texture'];blob=(ROOT/texture['path']).read_bytes()
    if hashlib.sha256(blob).hexdigest()!=texture['sha256']:raise ValueError('Mosaic checksum mismatch')
    im=np.array(Image.open(ROOT/texture['path']).convert('RGB')).astype(float)
    u=np.mod(np.arctan2(v[:,1],v[:,0]),2*np.pi)/(2*np.pi);lat=np.arcsin(np.clip(v[:,2]/np.linalg.norm(v,axis=1),-1,1))
    rgb=sample(im,u*2-1,lat/(np.pi/2));n,f=normals(v,f)
    # Confidence indicates actual mosaic coverage, not measured global albedo.
    confidence=(rgb.max(1)>12)*255
    return n,f,np.c_[np.uint8(rgb),np.uint8(confidence)]

def main(refresh=False):
    d=build();lookup={m['name']:(p,m)for p in d['star']['planetary_system']for m in p.get('moons',[])}
    manifest=ROOT/'surface-models.json';patches=json.loads(manifest.read_text())['patches']if manifest.exists()else{}
    for name,spec in SOURCES.items():
        if name not in lookup:continue
        parent,body=lookup[name];v,f,provenance=archived(name,refresh);basis=inspection_basis(parent,body)
        if name in ['Phobos','Deimos']:
            n,f,colours=mapped_colours(v,f,body)
            method='NASA/JPL spacecraft mosaic sampled by body-fixed spherical longitude/latitude; same approximate registration convention as the existing viewer; no geometric displacement'
            processing=dict(method=method,texture_path=body['texture']['path'],texture_sha256=body['texture']['sha256'])
            note='Measured SPC shape from Ernst et al. (2023), in original body-fixed kilometres. NASA/JPL spacecraft mosaic supplies surface colours; mosaic registration and synchronous attitude are approximate. Colour enhancement, seams and coverage limitations are retained. No synthetic crater relief is added.'
        else:
            crop={'Atlas':[0,0,1,.43],'Pan':[0,0,.53,1],'Prometheus':[0,.24,1,1]}.get(name)
            ph=photo(name,ROOT/body['observation']['path'],crop)
            # Deep camera-space shadow/background supplies no surface albedo.
            # Fade it to inferred body colour instead of painting black holes.
            luminance=ph['rgb']@np.array([.2126,.7152,.0722]);reference=float(np.median(luminance[ph['mask']>.5]))
            confidence=np.clip((luminance-reference*.12)/max(reference*.33,1),0,1)
            ph['mask']*=confidence*confidence*(3-2*confidence)
            projection=locked_basis(body['states'][0])@basis.T
            projected=v@projection
            # Match the photograph's approximate long-axis registration without
            # rotating the archived mesh or changing its body-fixed frame.
            _,axes=np.linalg.eigh(np.cov(projected[:,:2].T));a=axes[:,-1];a*=1 if a[0]>=0 else -1
            rotation=np.array([[a[0],-a[1],0],[a[1],a[0],0],[0,0,1]])
            projection=projection@rotation
            n,f,colours=bake(v,f,ph,v@projection)
            processing=dict(method='Foreground-only one-sided spacecraft photograph; principal-axis registration and broad illumination flattening; inferred unseen-side and deep-shadow colour; geometry untouched',source_crop=crop,crop_box=ph['box'],rotation_deg=ph['angle'],projected_size=ph['size'],body_to_photo_projection=projection.tolist())
            note='Measured Cassini ISS/PDS shape in original body-fixed kilometres. Source photograph colours only the approximately registered observed side; unseen/deep-shadow colour and image registration are inferred. Synchronous attitude is approximate. No synthetic crater relief is added.'
        path=ROOT/'solar_models'/(name.lower()+'.smesh')
        blob=b'SURF01\0\0'+struct.pack('<II',len(v),len(f))+np.asarray(v,dtype='<f4').tobytes()+np.asarray(n,dtype='<f4').tobytes()+np.asarray(colours,dtype='u1').tobytes()+np.asarray(f,dtype='<u4').tobytes();path.write_bytes(blob)
        meta=dict(path='solar_models/'+path.name,sha256=hashlib.sha256(blob).hexdigest(),vertices=len(v),triangles=len(f),bounds_km=[v.min(0).tolist(),v.max(0).tolist()],max_radius_km=float(np.linalg.norm(v,axis=1).max()),kind=spec['kind'],source_page=spec['source_page'],credit=spec['credit'],note=note,basis_icrf=basis.tolist(),orientation='parent_locked',photo_source=body['observation']['source_page'],photo_sha256=body['observation']['sha256'],photo_vertex_fraction=float((colours[:,3]>127).mean()),provenance=provenance,photo_processing=processing)
        patches[name]=dict(surface_model=meta,surface_note=note+' The original photograph remains in the side panel.')
        print(name,len(v),len(f),meta['photo_vertex_fraction'],flush=True)
    manifest.write_text(json.dumps(dict(format='starmaps.surface-models.v1',patches=patches),indent=2)+'\n')
    (ROOT/'solar-system.json').write_text(json.dumps(build(),separators=(',',':'))+'\n')
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--refresh',action='store_true');main(parser.parse_args().refresh)
