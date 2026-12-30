#!/usr/bin/env python3
"""Add the five recognized dwarf planets and Charon to the pinned solar atlas.

Real spacecraft surface maps for Pluto/Charon/Ceres; unresolved Hubble observations
remain panel images for Eris/Haumea/Makemake, never fabricated surface textures.
"""
import argparse
import csv
import io
import json
import math
import re
import struct
import urllib.parse
from pathlib import Path
from acquire_solar_detail import ROOT,CACHE,ASSETS,JD,DAY,HORIZONS,request,texture,vectors
from build_solar_system import build
PHYSICAL='https://ssd.jpl.nasa.gov/planets/phys_par.html'
DATA=[('Pluto','999',1188.3,[1188.3]*3,1.6),('Ceres','1;',469.7,[482.1,482.1,445.9],None),('Eris','136199;',1163,[1163]*3,6),('Haumea','136108;',(1061*844*514)**(1/3),[1061,844,514],None),('Makemake','136472;',714,[714]*3,7)]
def ephemeris(name,command,center,kind,refresh):
    params=dict(format='json',COMMAND=f"'{command}'",CENTER=f"'500@{center}'",EPHEM_TYPE=f"'{kind}'",REF_PLANE="'FRAME'" if kind=='VECTORS' else "'ECLIPTIC'",REF_SYSTEM="'ICRF'",OUT_UNITS="'AU-D'",CSV_FORMAT="'YES'",OBJ_DATA="'YES'")
    if kind=='ELEMENTS':params['TLIST']=f"'{JD}'"
    else:params.update(START_TIME="'2026-12-26'",STOP_TIME="'2027-01-25'",STEP_SIZE="'1 h'" if name=='Charon' else "'6 h'",VEC_TABLE="'2'",VEC_CORR="'NONE'")
    url=HORIZONS+'?'+urllib.parse.urlencode(params);file=CACHE/f'dwarf-{name.lower()}-{kind.lower()}.json';payload=request(url,file,refresh);data=json.loads(payload);result=data.get('result','');target=re.search(r'Target body name:\s*([^\n]+)',result)
    if not target or not re.search(r'\b'+name+r'\b',target[1],re.I) or '$$SOE' not in result:raise ValueError(data.get('error',result[:1000]))
    import hashlib
    return list(csv.reader(io.StringIO(result.split('$$SOE')[1].split('$$EOE')[0].strip()))),dict(url=url,raw_file='solar_sources/'+file.name,sha256=hashlib.sha256(payload).hexdigest(),target_id=int(command.rstrip(';')),target_designation=command,target_name=name,center_id=center,epoch_jd_tdb=JD,frame='ICRF equatorial' if kind=='VECTORS' else 'J2000 ecliptic')
def make_body(name,command,radius,axes,error,refresh,parent='Sun',center=10):
    rows,elements=ephemeris(name,command,center,'ELEMENTS',refresh);r=rows[0];e,inc,node,w,n,mean,a,period=map(float,[r[2],r[4],r[5],r[6],r[8],r[9],r[11],r[13]])
    q=lambda value,column,ref='JPL Horizons osculating elements',url='https://ssd.jpl.nasa.gov/horizons/':dict(value=value,error_plus=None,error_minus=None,reference=ref,reference_url=url,source_column=column,origin='published')
    states,source=ephemeris(name,command,center,'VECTORS',refresh)
    radius_q=q(radius/6378.1,'volume_equivalent_radius_km / 6378.1','Published dwarf-planet physical parameters',PHYSICAL)
    if error is not None:radius_q.update(error_plus=error/6378.1,error_minus=-error/6378.1)
    if name=='Charon':radius_q.update(reference='JPL satellite physical parameters / Horizons PLU060',reference_url='https://ssd.jpl.nasa.gov/sats/phys_par/')
    if name=='Eris':radius_q.update(reference='Stellar-occultation radius · 1163 ± 6 km',reference_url='https://science.nasa.gov/dwarf-planets/eris/facts/')
    if name=='Haumea':radius_q.update(reference='Proudfoot et al. 2026 · volume-equivalent radius from inferred ellipsoid axes',reference_url='https://iopscience.iop.org/article/10.3847/2041-8213/aeace2');
    body=dict(name=name,host_name=parent,body_class='dwarf planet' if parent=='Sun' else 'moon',radius_earth=radius_q,semi_major_au=q(a,'semi_major_axis_au'),period_days=q(period,'osculating_period_days'),eccentricity=q(e,'osculating_e'),inclination_deg=q(inc,'J2000_ecliptic_inclination_deg'),mass_earth=None,mass_kind=None,discovery_method=None,discovery_year=None,controversial=False,solar_orbit=dict(elements=[a,e,inc,mean+w+node,w+node,node],rates=[0,0,0,n*36525,0,0],epoch_days=DAY),states=vectors(states),state_source=source,shape_axes_km=axes,display_rgb=[182,177,170],moons=[],surface_note='Published dimensions and dated Horizons orbit. Spin and map registration are approximate.')
    if name=='Pluto':body['pole_ra_dec']=[132.993,-6.163]
    if name=='Ceres':body['pole_ra_dec']=[291.418,66.764]
    return body

def main(refresh=False):
    import hashlib
    CACHE.mkdir(exist_ok=True);ASSETS.mkdir(exist_ok=True);bodies=[]
    for name,command,radius,axes,error in DATA:
        print(name,flush=True);body=make_body(name,command,radius,axes,error,refresh)
        if name=='Pluto':
            body['texture']=texture('Pluto','https://assets.science.nasa.gov/dynamicimage/assets/science/psd/photojournal/pia/pia20/pia20658/PIA20658.jpg?fit=clip&w=2048','NASA/Johns Hopkins APL/SwRI · New Horizons LORRI mosaic','https://science.nasa.gov/photojournal/pluto-a-global-perspective/',refresh)
            body['texture']['note']='Real New Horizons panchromatic global map. Resolution varies greatly; unmapped southern terrain remains blank. Not a complete colour surface reconstruction.'
            charon=make_body('Charon','901',606,[606]*3,.5,refresh,'Pluto',999);charon['tidal_lock']=True
            charon['texture']=texture('Charon','https://d2pn8kiwq2w21t.cloudfront.net/original_images/jpegPIA19866.jpg','NASA/Johns Hopkins APL/SwRI · New Horizons LORRI mosaic','https://www.jpl.nasa.gov/images/pia19866-global-map-of-plutos-moon-charon/',refresh);charon['texture']['note']='Real New Horizons simple cylindrical map; gaps and variable resolution are retained.';body['moons']=[charon]
        elif name=='Ceres':
            url='https://assets.science.nasa.gov/content/dam/science/psd/solar/2023/09/c/Ceres_1_1000.glb';payload=request(url,CACHE/'Ceres-NASA.glb',refresh);length,kind=struct.unpack_from('<II',payload,12);model=json.loads(payload[20:20+length]);start=20+length;blen,bkind=struct.unpack_from('<II',payload,start);binary=payload[start+8:start+8+blen]
            index=model['materials'][0]['pbrMetallicRoughness']['baseColorTexture']['index'];image=model['images'][model['textures'][index]['source']];view=model['bufferViews'][image['bufferView']];offset=view.get('byteOffset',0);raw=binary[offset:offset+view['byteLength']];source=CACHE/'Ceres-map-extracted.jpg';source.write_bytes(raw)
            # Preserve the embedded observational map; only bound dimensions/JPEG encode as elsewhere.
            from PIL import Image
            im=Image.open(io.BytesIO(raw)).convert('RGB');im.thumbnail((2048,1024),Image.Resampling.LANCZOS);file=ASSETS/'ceres.jpg';im.save(file,quality=91)
            body['texture']=dict(path='solar_assets/ceres.jpg',url=url,source_page='https://science.nasa.gov/resource/ceres-3d-model/',credit='NASA/JPL-Caltech · Dawn map from NASA Ceres 3D resource',width=im.width,height=im.height,sha256=hashlib.sha256(file.read_bytes()).hexdigest(),note='Dawn-derived map extracted from NASA’s Ceres model; applied to a physical oblate ellipsoid. Gaps and varying image resolution are retained.')
        else:
            if name=='Eris':url='https://assets.science.nasa.gov/dynamicimage/assets/science/psd/solar/2023/09/h/HubbleviewErisDysnomia.jpg?fit=clip&w=1280';page='https://science.nasa.gov/resource/hubble-view-of-eris-and-dysnomia/';credit='NASA/ESA/M. Brown · Hubble observation of Eris and Dysnomia'
            elif name=='Haumea':url='https://assets.science.nasa.gov/dynamicimage/assets/science/cds/general/images/2024/03/haumea-30jun2015-22-28ok2-final-16x9-1.jpg?fit=clip&w=1280';page='https://science.nasa.gov/dwarf-planets/haumea/';credit='NASA/ESA/D. Ragozzine · Hubble; processing G. Kober'
            else:url='https://assets.science.nasa.gov/dynamicimage/assets/science/psd/solar/internal_resources/5067/Makemake_moon-1.jpeg?fit=clip&w=1280';page='https://science.nasa.gov/dwarf-planets/makemake/';credit='NASA/ESA/A. Parker/M. Buie · Hubble observation of Makemake and moon'
            body['observation']=texture(name+'-observation',url,credit,page,refresh);body['observation']['note']='Real telescope image; the body is unresolved. This image is kept in the information panel, not wrapped onto the model as a fictitious surface.'
            body['surface_note']='No resolved surface map is available. The neutral physical ellipsoid is a size/shape model, not an observed terrain reconstruction.'
            if name=='Haumea':body['surface_note']+=' Axes 1061 × 844 × 514 km are a published inferred shape (Proudfoot et al. 2026); shape orientation and rotation are illustrative.'
        bodies.append(body)
    product=dict(format='starmaps.dwarf-planets.v1',epoch_days=DAY,dwarf_planets=bodies)
    (ROOT/'dwarf-planets.json').write_text(json.dumps(product,separators=(',',':'))+'\n');(ROOT/'solar-system.json').write_text(json.dumps(build(),separators=(',',':'))+'\n');print('Saved five dwarf planets and Charon.',flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--refresh',action='store_true');main(p.parse_args().refresh)
