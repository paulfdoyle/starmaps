#!/usr/bin/env python3
"""Acquire bounded, attributed Solar System imagery and dated Horizons products.

Reuses cached raw responses. --refresh explicitly re-fetches source products.
Rebuilds solar-system.json through the offline generator after acquisition.
"""
import argparse
import csv
import hashlib
import io
import json
import math
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path
from PIL import Image
from build_solar_system import build
ROOT = Path(__file__).resolve().parents[2] / 'datasets/galaxy_atlas'
CACHE = ROOT / 'solar_sources'
ASSETS = ROOT / 'solar_assets'
JD = 2461400.5  # 2026-12-26 00:00 TDB; actual, explicit shared epoch.
DAY = JD - 2451545.0
HORIZONS = 'https://ssd.jpl.nasa.gov/api/horizons.api'
MOONS = [
 ('Earth','Moon',301,1737.4,[1738.1,1738.1,1736.0],'moon'),
 ('Mars','Phobos',401,11.08,[13.0,11.4,9.1],'mar1kuu2'),('Mars','Deimos',402,6.2,[7.8,6.0,5.1],'mar2kuu2'),
 ('Jupiter','Io',501,1821.49,None,'jup1vss2'),('Jupiter','Europa',502,1560.8,None,'jup2vss2'),('Jupiter','Ganymede',503,2631.2,None,'jup3vss2'),('Jupiter','Callisto',504,2410.3,None,'jup4vss2'),
 ('Saturn','Mimas',601,198.2,[207.4,196.8,190.6],'sat1vss2'),('Saturn','Enceladus',602,252.1,[256.6,251.4,248.3],'sat2vss2'),('Saturn','Tethys',603,531.1,[538.4,528.3,526.3],'sat3vss2'),('Saturn','Dione',604,561.4,[563.4,561.3,559.6],'sat4vss2'),('Saturn','Rhea',605,763.8,[765.0,763.1,762.4],'sat5vss2'),('Saturn','Titan',606,2574.73,None,'titan'),('Saturn','Iapetus',608,734.5,[746.0,746.0,712.0],'sat8vss2'),
 ('Uranus','Miranda',705,235.8,[240.4,234.2,232.9],'ura5vuu2'),('Uranus','Ariel',701,578.9,[581.1,577.9,577.7],'ura1vuu2'),('Uranus','Umbriel',702,584.7,None,'ura2vuu2'),('Uranus','Titania',703,788.9,None,'ura3vuu2'),('Uranus','Oberon',704,761.4,None,'ura4vuu2'),('Neptune','Triton',801,1353.4,None,'nep1vuu2')]
PLANETS = dict(Mercury=199,Venus=299,Earth=399,Mars=499,Jupiter=599,Saturn=699,Uranus=799,Neptune=899)
CRAFT = [('Voyager 1',-31),('Voyager 2',-32),('New Horizons',-98),('James Webb Space Telescope',-170),('Parker Solar Probe',-96),('Solar Orbiter',-144),('Juno',-61),('Mars Reconnaissance Orbiter',-74),('Mars Odyssey',-53),('OSIRIS-APEX',-64),('Pioneer 10',-23),('Pioneer 11',-24)]
def request(url, path, refresh):
    if path.exists() and not refresh:
        return path.read_bytes()
    error = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'Starmaps-Solar-Atlas/1.0'}),timeout=90) as response:
                payload = response.read(40_000_001)
            if len(payload)>40_000_000: raise ValueError('Source exceeds 40 MB bound')
            path.write_bytes(payload)
            return payload
        except Exception as exc:
            error=exc
            if attempt<2: time.sleep(1+attempt)
    raise error

def horizons(target, center, kind, refresh, step='6 h'):
    params=dict(format='json',COMMAND=f"'{target}'",CENTER=f"'500@{center}'",EPHEM_TYPE=f"'{kind}'",REF_PLANE="'FRAME'" if kind=='VECTORS' else "'ECLIPTIC'",REF_SYSTEM="'ICRF'",OUT_UNITS="'AU-D'",CSV_FORMAT="'YES'",OBJ_DATA="'YES'")
    if kind=='ELEMENTS':params['TLIST']=f"'{JD}'"
    else:params.update(START_TIME="'2026-12-26'",STOP_TIME="'2027-01-25'",STEP_SIZE=f"'{step}'",VEC_TABLE="'2'",VEC_CORR="'NONE'")
    url=HORIZONS+'?'+urllib.parse.urlencode(params)
    filename=f'horizons-{target}-{center}-{kind.lower()}'+(('-'+step.replace(' ','')) if kind=='VECTORS' and target in {-74,-61,-96} else '')+'.json'
    data=json.loads(request(url,CACHE/filename,refresh));result=data.get('result','')
    if '$$SOE' not in result:raise ValueError((data.get('error') or result)[-1000:])
    rows=list(csv.reader(io.StringIO(result.split('$$SOE')[1].split('$$EOE')[0].strip())))
    if not rows:raise ValueError('Empty Horizons result')
    # The selected numeric ID must be echoed by Horizons; reject ambiguous matches.
    if not re.search(r'Target body name:.*\('+str(target)+r'\)',result):raise ValueError('Horizons target identity mismatch')
    return rows,dict(url=url,raw_file='solar_sources/'+filename,target_id=target,center_id=center,epoch_jd_tdb=JD,frame='ICRF equatorial' if kind=='VECTORS' else 'J2000 ecliptic',sha256=hashlib.sha256((CACHE/filename).read_bytes()).hexdigest()),result

def vectors(rows):
    return [[float(r[0])-2451545.0]+[float(v) for v in r[2:8]] for r in rows]

def texture(name, url, credit, page, refresh):
    raw=CACHE/(name+'-source'+('.png' if '.png' in url else '.jpg'))
    payload=request(url,raw,refresh or (raw.exists() and raw.read_bytes()[:1]==b'<'))
    image=Image.open(io.BytesIO(payload)).convert('RGB')
    if image.width<64 or image.height<32:raise ValueError('Invalid map size')
    image.thumbnail((2048,1024),Image.Resampling.LANCZOS)
    filename=name.lower().replace(' ','-')+'.jpg';image.save(ASSETS/filename,quality=91)
    return dict(path='solar_assets/'+filename,url=url,source_page=page,credit=credit,width=image.width,height=image.height,sha256=hashlib.sha256((ASSETS/filename).read_bytes()).hexdigest(),note='Spacecraft-derived global map/composite; gaps or colour enhancement may be present. Atmospheric maps are representative, not live weather.')

def main(refresh=False):
    CACHE.mkdir(exist_ok=True);ASSETS.mkdir(exist_ok=True)
    result=dict(format='starmaps.solar-detail.v1',epoch='2026-12-26 00:00 TDB',epoch_days=DAY,valid_days=[DAY,DAY+30],planet_patches={},spacecraft=[],unavailable_spacecraft=[],sources=[])
    sss='https://www.solarsystemscope.com/textures/download/'
    maps=dict(Mercury='2k_mercury.jpg',Venus='2k_venus_atmosphere.jpg',Earth='2k_earth_daymap.jpg',Mars='2k_mars.jpg',Jupiter='2k_jupiter.jpg',Saturn='2k_saturn.jpg',Uranus='2k_uranus.jpg',Neptune='2k_neptune.jpg')
    poles=dict(Mercury=[281.01,61.45],Venus=[272.76,67.16],Earth=[0,90],Mars=[317.68143,52.8865],Jupiter=[268.0566,64.4953],Saturn=[40.589,83.537],Uranus=[257.311,-15.175],Neptune=[299.36,43.46])
    axes=dict(Mercury=[2440.53,2440.53,2438.3],Venus=[6051.8]*3,Earth=[6378.1366,6378.1366,6356.7519],Mars=[3396.19,3396.19,3376.2],Jupiter=[71492,71492,66854],Saturn=[60268,60268,54364],Uranus=[25559,25559,24973],Neptune=[24764,24764,24341])
    for name,target in PLANETS.items():
        print('Planet',name,flush=True)
        rows,provenance,_=horizons(target,10,'VECTORS',refresh)
        result['planet_patches'][name]=dict(states=vectors(rows),state_source=provenance,texture=texture(name,sss+maps[name],'Solar System Scope / INOVE · NASA-derived · CC BY 4.0','https://www.solarsystemscope.com/textures/',refresh),shape_axes_km=axes[name],pole_ra_dec=poles[name],moons=[])
    for parent,name,target,radius,axes_km,map_name in MOONS:
        print('Moon',name,flush=True)
        rows,provenance,raw=horizons(target,PLANETS[parent],'ELEMENTS',refresh)
        r=rows[0];e,inc,node,w,n,mean,a,period=map(float,[r[2],r[4],r[5],r[6],r[8],r[9],r[11],r[13]])
        q=lambda value,column:dict(value=value,error_plus=None,error_minus=None,reference='JPL Horizons / satellite physical parameters',reference_url='https://ssd.jpl.nasa.gov/sats/phys_par/',source_column=column,origin='published')
        states,sp,_=horizons(target,PLANETS[parent],'VECTORS',refresh,'15 m' if name=='Phobos' else '1 h')
        body=dict(name=name,host_name=parent,discovery_method=None,discovery_year=None,controversial=False,mass_kind=None,radius_earth=q(radius/6378.1,'mean_radius_km / 6378.1'),semi_major_au=q(a,'parent_relative_a_au'),period_days=q(period,'osculating_period_days'),eccentricity=q(e,'osculating_e'),inclination_deg=q(inc,'J2000_ecliptic_inclination_deg'),mass_earth=None,solar_orbit=dict(elements=[a,e,inc,mean+w+node,w+node,node],rates=[0,0,0,n*36525,0,0],epoch_days=DAY),states=vectors(states),state_source=sp,shape_axes_km=axes_km or [radius]*3,display_rgb=[190,185,173],tidal_lock=True,moons=[])
        if map_name=='moon':url=sss+'2k_moon.jpg';page='https://www.solarsystemscope.com/textures/';credit='Solar System Scope / INOVE · NASA-derived · CC BY 4.0'
        elif map_name=='titan':url='https://assets.science.nasa.gov/dynamicimage/assets/science/psd/photojournal/pia/pia19/pia19658/PIA19658.jpg?fit=clip&w=2048';page='https://science.nasa.gov/photojournal/titan-global-map-june-2015/';credit='NASA/JPL-Caltech/Space Science Institute/USGS · Cassini near-infrared mosaic'
        else:url='https://maps.jpl.nasa.gov/tmaps/pix/'+map_name+'.jpg';page='https://maps.jpl.nasa.gov/tmaps/'+parent.lower()+'.html';credit='NASA/JPL-Caltech/USGS · Voyager/Viking spacecraft mosaic'
        body['texture']=texture(name,url,credit,page,refresh)
        if name=='Titan':body['texture']['uv_rect']=[83/1843,94/1024,1788/1843,946/1024];body['texture']['note']='Cassini 938 nm near-infrared surface map; shown beneath haze for exploration, not a visible-light view.'
        result['planet_patches'][parent]['moons'].append(body)
    for name,target in CRAFT:
        print('Spacecraft',name,flush=True)
        try:
            rows,source,raw=horizons(target,10,'VECTORS',refresh,'5 m' if target==-74 else '15 m' if target in {-61,-96} else '6 h')
            result['spacecraft'].append(dict(name=name,horizons_id=target,states=vectors(rows),source=source,note='Dated JPL trajectory solution, including predictions; not live telemetry. Screen marker is symbolic, not physical spacecraft size.'))
        except Exception as exc:result['unavailable_spacecraft'].append(dict(name=name,horizons_id=target,reason=str(exc)))
    result['rings']=dict(planet='Saturn',pole_ra_dec=[40.589,83.537],bands_km=[[74658,91975,.35],[91975,117507,.88],[122340,133410,.65],[133735,136487,.65],[136529,136780,.6],[139800,139850,.4]],source='https://nssdc.gsfc.nasa.gov/planetary/factsheet/satringfact.html',note='Physical C/B/A/F ring bands, Cassini division and major gaps; radial brightness is illustrative.')
    result['belts']=[dict(name='Main asteroid belt',inner_au=2.2,outer_au=3.2,half_thickness_au=.5,count=2400,rgb=[158,132,100],source='https://science.nasa.gov/mission/dawn/faq/'),dict(name='Kuiper belt',inner_au=30,outer_au=50,half_thickness_au=5,count=4800,rgb=[103,151,179],source='https://science.nasa.gov/solar-system/kuiper-belt/facts/')]
    result['belt_note']='Illustrative, deterministic population samples in observed belt regions, not individual catalogued objects; symbol sizes do not represent body sizes. The Kuiper belt has a broad inclined population, not a solid ring.'
    (ROOT/'solar-details.json').write_text(json.dumps(result,separators=(',',':'))+'\n')
    print('Saved solar-details.json',len(result['spacecraft']),'spacecraft;',len(result['unavailable_spacecraft']),'unavailable',flush=True)
    (ROOT/'solar-system.json').write_text(json.dumps(build(),separators=(',',':'))+'\n')
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--refresh',action='store_true');main(parser.parse_args().refresh)
