#!/usr/bin/env python3
"""Cache measured moon meshes, images and parent-centred dated ephemerides.

Existing bodies are preserved. New Saturn moon indices append after Hyperion.
Only bounded published meshes are used; no mesh deformation or random craters.
"""
import argparse
import concurrent.futures
import hashlib
import io
import json
import zipfile
import numpy as np
from acquire_solar_detail import ROOT,CACHE,ASSETS,DAY,request,horizons,vectors,texture
from irregular_moon_sources import SOURCES,SATURN_IDS
from build_solar_system import build

def read_obj(blob):
    v=[];f=[]
    for line in blob.decode().splitlines():
        a=line.split()
        if a and a[0]=='v':v.append(list(map(float,a[1:4])))
        elif a and a[0]=='f':
            if len(a)!=4:raise ValueError('Only triangular archived meshes are supported')
            f.append([int(x.split('/')[0])-1 for x in a[1:4]])
    v=np.array(v);f=np.array(f,dtype=np.uint32)
    if not 4<=len(v)<=50000 or not 4<=len(f)<=100000:raise ValueError('Mesh outside rendering bounds')
    if not np.isfinite(v).all()or f.max()>=len(v):raise ValueError('Invalid mesh geometry')
    return v,f

def archived(name,refresh=False):
    spec=SOURCES[name];url=spec['mesh_url'];path=CACHE/url.split('/')[-1];blob=request(url,path,refresh)
    provenance=dict(raw_file='solar_sources/'+path.name,sha256=hashlib.sha256(blob).hexdigest(),source=url,units='kilometres',coordinate_frame='Source body-fixed XYZ, north pole +Z; no scaling, displacement or PCA rotation')
    if path.suffix=='.zip':
        with zipfile.ZipFile(io.BytesIO(blob))as z:
            entries=z.infolist()
            if len(entries)!=1 or entries[0].file_size>15000000:raise ValueError('Unexpected mesh archive')
            provenance['archive_entry']=entries[0].filename;blob=z.read(entries[0])
        label_url=url.removesuffix('.obj.zip')+'.lbl';label=request(label_url,CACHE/label_url.split('/')[-1],refresh)
        if ('TARGET  = '+name.upper()).encode()not in label:raise ValueError('Mesh target mismatch')
        provenance['label_file']='solar_sources/'+label_url.split('/')[-1];provenance['label_sha256']=hashlib.sha256(label).hexdigest()
    v,f=read_obj(blob);provenance.update(original_vertices=len(v),original_triangles=len(f))
    return v,f,provenance

def acquire_one(name,refresh):
    spec=SOURCES[name];v,f,provenance=archived(name,refresh)
    image=texture(name+'-observation',spec['photo_url'],spec['photo_credit'],spec['photo_page'],refresh)
    image['note']='Original spacecraft observation retained in the panel. This photograph is not a global albedo map; registration, image illumination and enhanced colour may be approximate.'
    if name=='Atlas':image['note']+=' Source comparison shows Atlas, Daphnis and Pan; only the Atlas region is used for model colouring.'
    if name=='Daphnis':image['note']+=' The rings stay in this original context image; ring pixels are excluded from model colouring.'
    if name not in SATURN_IDS:return name,None,dict(observation=image)
    if name=='Daphnis':return name,None,None
    target=SATURN_IDS[name];rows,orbit_source,_=horizons(target,699,'ELEMENTS',refresh);r=rows[0]
    e,inc,node,w,n,mean,a,period=map(float,[r[2],r[4],r[5],r[6],r[8],r[9],r[11],r[13]])
    states,source,_=horizons(target,699,'VECTORS',refresh,'1 h')
    def q(value,column):return dict(value=value,error_plus=None,error_minus=None,reference='JPL Horizons osculating elements',reference_url=orbit_source['url'],source_column=column,origin='published')
    volume=abs(np.einsum('ij,ij->i',v[f[:,0]],np.cross(v[f[:,1]],v[f[:,2]])).sum()/6);radius=(volume*3/(4*np.pi))**(1/3)
    if not 2<radius<110:raise ValueError('Unexpected Saturn mesh units')
    radius_q=dict(value=radius/6378.1,error_plus=None,error_minus=None,reference=spec['credit'],reference_url=spec['source_page'],source_column='volume_equivalent_radius_from_archived_mesh_km / 6378.1',origin='shape_derived')
    body=dict(name=name,host_name='Saturn',body_class='moon',discovery_method=None,discovery_year=None,controversial=False,mass_kind=None,mass_earth=None,radius_earth=radius_q,semi_major_au=q(a,'parent_relative_a_au'),period_days=q(period,'osculating_period_days'),eccentricity=q(e,'osculating_e'),inclination_deg=q(inc,'J2000_ecliptic_inclination_deg'),solar_orbit=dict(elements=[a,e,inc,mean+w+node,w+node,node],rates=[0,0,0,n*36525,0,0],epoch_days=DAY),states=vectors(states),state_source=source,orbit_source=orbit_source,shape_axes_km=(np.ptp(v,axis=0)*.5).tolist(),shape_reference=spec['source_page'],display_rgb=[183,178,164],tidal_lock=True,moons=[],observation=image)
    print(name,len(v),len(f),'mean radius km',round(radius,3),'dated states',len(states),flush=True)
    return name,body,None

def main(refresh=False):
    CACHE.mkdir(exist_ok=True);ASSETS.mkdir(exist_ok=True)
    with concurrent.futures.ThreadPoolExecutor(3)as pool:rows=list(pool.map(lambda name:acquire_one(name,refresh),SOURCES))
    # Catalogue order is stable, independent of concurrent download completion.
    additions=[body for _,body,_ in rows if body];patches={n:patch for n,_,patch in rows if patch}
    product=dict(format='starmaps.irregular-moon-additions.v1',epoch_days=DAY,additions={'Saturn':additions},appearance_patches=patches,unavailable_moons=[dict(name='Daphnis',parent='Saturn',reason='JPL Horizons target 635 has no ephemeris after 2018-01-17; measured shape and context photograph cached, excluded from the dated orbital view.',shape_source=SOURCES['Daphnis']['source_page'],photo_source=SOURCES['Daphnis']['photo_page'])])
    (ROOT/'irregular-moon-additions.json').write_text(json.dumps(product,separators=(',',':'))+'\n')
    (ROOT/'solar-system.json').write_text(json.dumps(build(),separators=(',',':'))+'\n')
    print('Saved nine dated Saturn moons, two Mars observations, and the Daphnis ephemeris gap.',flush=True)
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--refresh',action='store_true');main(parser.parse_args().refresh)
