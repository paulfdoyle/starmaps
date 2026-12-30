#!/usr/bin/env python3
"""Cache official NASA visualization models and bake bounded coloured mesh LODs.

Models are normalized for inspection, not claimed as engineering dimensions.
Original GLBs, commit IDs, thumbnails and hashes remain available for provenance.
"""
import argparse
import concurrent.futures
import hashlib
import io
import json
import re
import struct
import threading
import urllib.parse
from pathlib import Path
import numpy as np
import trimesh
from PIL import Image
from acquire_spacecraft import ROOT,RAW,fetch,digest
CONVERT_LOCK=threading.Lock()
COMMIT='11ebb4ee043715aefbba6aeec8a61746fad67fa7'
BASE='https://raw.githubusercontent.com/nasa/NASA-3D-Resources/'+COMMIT+'/'
# Exact mission/family aliases, never fuzzy matching a model onto another craft.
CHOICES={
 'voyager':('Voyager Probe (B)',r'Voyager [12]'),
 'pioneer':('Pioneer 10',r'Pioneer (10|11)'),
 'jwst':('James Webb Space Telescope (B)',r'(James Webb Space Telescope|JWST)'),
 'juno':('Juno (B)',r'Juno'),
 'iss':('International Space Station (ISS) (B)',r'(ISS \(ZARYA\)|International Space Station|ISS)'),
 'hubble':('Hubble Space Telescope (A)',r'(HST|Hubble Space Telescope)'),
 'lro':('Lunar Reconnaissance Orbiter (A)',r'(LRO|Lunar Reconnaissance Orbiter)'),
 'mro':('Mars Reconnaissance Orbiter (MRO) (C)',r'(MRO|Mars Reconnaissance Orbiter)'),
 'parker':('Parker Solar Probe',r'(Parker Solar Probe|Solar Probe Plus)'),
 'osiris':('Origins, Spectral Interpretation, Resource Identification, and Security - Regolith Explorer (OSIRIS-REx)',r'(OSIRIS-REx|OSIRIS-APEX)'),
 'dawn':('Dawn',r'Dawn'),
 'kepler':('Kepler (A)',r'Kepler'),
 'tess':('Transiting Exoplanet Survey Satellite (TESS) (A)',r'TESS'),
 'soho':('Solar and Heliospheric Observatory',r'(SOHO|Solar and Heliospheric Observatory)'),
 'stereo':('Solar TErrestrial RElations Observatory (STEREO)',r'STEREO-[AB]'),
 'wind':('Wind',r'Wind'),
 'ace':('Advanced Composition Explorer',r'(ACE|Advanced Composition Explorer)'),
 'dscovr':('Deep Space Climate Observatory (DSCOVR) (Triana)',r'(DSCOVR|Deep Space Climate Observatory)'),
 'sdo':('Solar Dynamics Observatory',r'(SDO|Solar Dynamics Observatory)'),
 'themis':('Time History of Events and Macroscale Interactions During Substorms (THEMIS)',r'THEMIS-[ABCDE]'),
 'chandra':('Chandra X-ray Observatory',r'(CHANDRA|Chandra X-ray Observatory)'),
 'swift':('Swift',r'(SWIFT|Swift)'),
 'fermi':('Fermi Gamma-ray Large Area Space Telescope',r'(FERMI|Fermi|GLAST)'),
 'aqua':('Aqua (B)',r'AQUA'),
 'terra':('Terra',r'TERRA'),
 'aura':('Aura (A)',r'AURA'),
 'icesat':('Ice, Clouds, and Land Elevation Satellite-2 (ICESat-2) (A)',r'ICESAT-2'),
 'grace':('Gravity Recovery and Climate Experiment (GRACE) (A)',r'GRACE [AB]'),
 'rossetta':('Rosetta',r'Rosetta'),
 'cassini':('Cassini-Huygens (B)',r'Cassini'),
 'huygens':('Cassini-Huygens (A)',r'Huygens'),
 'apollo':('Apollo Lunar Module',r'Apollo (11|12|14|15|16|17) (lander|Lunar Module)'),
 'viking':('Viking Lander',r'Viking [12] lander'),
 'insight':('InSight Cruise Lander',r'InSight'),
 'perseverance':('Mars 2020 Perseverance Rover',r'(Perseverance|Mars 2020 Perseverance Rover)'),
 'opportunity':('Mars Exploration Rover - Opportunity (MER-B)',r'(Opportunity|Spirit)'),
 'ingenuity':('Ingenuity Mars Helicopter',r'Ingenuity'),
}
SPECIFIC_FILES={'huygens':'Cassini-Huygens (A) (without Cassini).glb','insight':'InSight Cruise Lander (panels deployed).glb'}

def convert(blob, target_faces=16000, weld=False):
    scene=trimesh.load(io.BytesIO(blob),file_type='glb',force='scene',process=False)
    geometries=[];original_faces=0
    for node in scene.graph.nodes_geometry:
        transform,key=scene.graph[node];m=scene.geometry[key].copy()
        if not isinstance(m,trimesh.Trimesh)or not len(m.faces):continue
        original_faces+=len(m.faces)
        try:colours=np.asarray(m.visual.to_color().vertex_colors)[:,:3]
        except Exception:
            colour=getattr(m.visual,'vertex_colors',None);colours=np.asarray(colour)[:,:3]if colour is not None else np.tile([170,175,180],(len(m.vertices),1))
        if len(colours)!=len(m.vertices):colours=np.tile([170,175,180],(len(m.vertices),1))
        m.apply_transform(transform)
        # Preserve UV/material colour before a geometry LOD operation.
        geometries.append((np.asarray(m.vertices),np.asarray(m.faces),colours))
    if not geometries:raise ValueError('No triangle geometry in official model')
    vertices=[];faces=[];colours=[];start=0
    for v,f,c in geometries:vertices.append(v);faces.append(f+start);colours.append(c);start+=len(v)
    v=np.concatenate(vertices);f=np.concatenate(faces);c=np.concatenate(colours);centre=(v.max(0)+v.min(0))/2;radius=np.linalg.norm(v-centre,axis=1).max();v=(v-centre)/radius
    if weld:
        # Artist material/UV seams can duplicate every triangle vertex. Weld
        # coincident geometry before decimation so body panels remain surfaces.
        _,first,inverse=np.unique(np.round(v,9),axis=0,return_index=True,return_inverse=True)
        v,c,f=v[first],c[first],inverse[f]
    simplified=False
    if len(v)>49000 or len(f)>95000:
        import fast_simplification
        from scipy.spatial import cKDTree
        lod,tri=fast_simplification.simplify(v,f,target_count=min(target_faces,len(f)-1))
        used,remap=np.unique(tri,return_inverse=True);lod=lod[used];tri=remap.reshape(-1,3)
        nearest=cKDTree(v).query(lod)[1]
        v,f,c=lod,tri,c[nearest];simplified=True
    from build_irregular_moons import normals
    n,f=normals(v,f);lengths=np.linalg.norm(n,axis=1);valid=lengths>1e-15;n[valid]/=lengths[valid,None];n[~valid]=[0,0,1]
    if not np.isfinite(v).all()or not np.isfinite(n).all()or not np.isfinite(radius)or radius<=1e-10:raise ValueError('Invalid or undecoded artist geometry')
    if len(v)>50000 or len(f)>100000:raise ValueError('Model exceeds bounded renderer')
    rgba=np.c_[np.uint8(c),np.full(len(v),255,dtype='u1')]
    binary=b'SURF01\0\0'+struct.pack('<II',len(v),len(f))+np.asarray(v,dtype='<f4').tobytes()+np.asarray(n,dtype='<f4').tobytes()+rgba.tobytes()+np.asarray(f,dtype='<u4').tobytes()
    return binary,dict(vertices=len(v),triangles=len(f),source_triangles=original_faces,lod_simplified=simplified,source_radius_units=float(radius),source_centre_units=centre.tolist())

def main(refresh=False):
    target=ROOT/'spacecraft_models';target.mkdir(exist_ok=True);images=ROOT/'spacecraft_images';images.mkdir(exist_ok=True)
    tree_path=RAW/'nasa-tree.json'
    if not tree_path.exists():fetch('https://api.github.com/repos/nasa/NASA-3D-Resources/git/trees/'+COMMIT+'?recursive=1',tree_path)
    tree=json.loads(tree_path.read_text())['tree'];models={};errors=[]
    def one(item):
        key,(folder,pattern)=item;prefix='3D Models/'+folder+'/'
        candidates=[f for f in tree if f['path'].startswith(prefix)and f['path'].endswith('.glb')]
        if key in SPECIFIC_FILES:candidates=[f for f in candidates if f['path'].endswith('/'+SPECIFIC_FILES[key])]
        if not candidates:return key,None,'No matching GLB in pinned NASA release'
        asset=min(candidates,key=lambda f:f.get('size',10**9));url=BASE+urllib.parse.quote(asset['path']);path=RAW/(key+'.glb')
        try:
            blob=fetch(url,path,refresh)
            with CONVERT_LOCK:binary,meta=convert(blob,target_faces=45000 if key=='perseverance' else 16000,weld=key=='perseverance')
            file=target/(key+'.smesh');file.write_bytes(binary)
            result=dict(key=key,path='spacecraft_models/'+file.name,sha256=digest(binary),source_url='https://github.com/nasa/NASA-3D-Resources/blob/'+COMMIT+'/'+urllib.parse.quote(asset['path']),download_url=url,source_glb='spacecraft_sources/'+path.name,source_sha256=digest(blob),nasa_commit=COMMIT,credit='NASA 3D Resources; original contributors credited in the NASA asset directory',licence_url='https://www.nasa.gov/nasa-brand-center/images-and-media/',match_pattern=pattern,units='Normalized artist visualization units',note='Official visualization model normalized for close inspection. Display size and attitude are illustrative; engineering dimensions and current hardware configuration are not inferred. Texture/material colours are sampled onto mesh vertices.',**meta)
            pictures=[f for f in tree if f['path'].startswith(prefix)and f['path'].lower().endswith(('.png','.jpg'))]
            if pictures:
                preview=min(pictures,key=lambda f:f.get('size',10**9));raw=fetch(BASE+urllib.parse.quote(preview['path']),RAW/(key+'-preview'+Path(preview['path']).suffix),refresh);im=Image.open(io.BytesIO(raw)).convert('RGB');im.thumbnail((800,600));ip=images/(key+'.jpg');im.save(ip,quality=88);result['image']=dict(path='spacecraft_images/'+ip.name,sha256=digest(ip.read_bytes()),credit='NASA 3D Resources preview',source_url=result['source_url'],kind='Model preview, not a spacecraft photograph')
            print(key,meta,flush=True);return key,result,None
        except Exception as exc:return key,None,str(exc)
    with concurrent.futures.ThreadPoolExecutor(3)as pool:
        for key,result,error in pool.map(one,CHOICES.items()):
            if result:models[key]=result
            else:errors.append(dict(key=key,error=error));print(key,error,flush=True)
    (ROOT/'spacecraft-models.json').write_text(json.dumps(dict(format='starmaps.spacecraft-models.v1',models=models,unavailable=errors),indent=2)+'\n')
    print('Saved',len(models),'official models;',len(errors),'unavailable',flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--refresh',action='store_true');main(p.parse_args().refresh)
