#!/usr/bin/env python3
"""Build a dated, source-linked public spacecraft registry without extrapolation.

One CelesTrak CSV snapshot per product; JPL requests are cached and bounded.
Includes unavailable catalogue records, never imaginary positions or status.
"""
import argparse
import concurrent.futures
import csv
import hashlib
import io
import json
import re
import time
import urllib.parse
import urllib.request
from datetime import datetime,timezone
from pathlib import Path
import numpy as np
from astropy.time import Time
from astropy.coordinates import TEME,GCRS,CartesianRepresentation
from astropy import units as u
from astropy.utils import iers
from sgp4.api import Satrec
from sgp4 import omm
ROOT=Path(__file__).resolve().parents[2]/'datasets/galaxy_atlas'
RAW=ROOT/'spacecraft_sources'
EPOCH='2026-12-27T00:00:00'
CAT='https://celestrak.org/pub/satcat.csv'
GP='https://celestrak.org/NORAD/elements/gp.php?GROUP=active&FORMAT=csv'
API='https://ssd.jpl.nasa.gov/api/horizons.api'
PLANETS={'Sun':10,'Earth':399,'Moon':301,'Mars':499,'Venus':299,'Mercury':199,'Jupiter':599,'Saturn':699,'Uranus':799,'Neptune':899,'Pluto':999,'Titan':606}

def fetch(url,path,refresh=False):
    if path.exists()and not refresh:return path.read_bytes()
    req=urllib.request.Request(url,headers={'User-Agent':'Starmaps-Spacecraft-Atlas/1.0'})
    with urllib.request.urlopen(req,timeout=60)as response:blob=response.read(25000001)
    if len(blob)>25000000:raise ValueError('Source exceeds 25 MB bound')
    path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(blob);return blob

def digest(blob):return hashlib.sha256(blob).hexdigest()

def state(target,jd,refresh=False):
    params=dict(format='json',COMMAND=f"'{target}'",CENTER="'500@10'",EPHEM_TYPE="'VECTORS'",TLIST=f"'{jd:.10f}'",REF_PLANE="'FRAME'",REF_SYSTEM="'ICRF'",OUT_UNITS="'KM-S'",CSV_FORMAT="'YES'",VEC_TABLE="'2'",VEC_CORR="'NONE'",OBJ_DATA="'YES'")
    url=API+'?'+urllib.parse.urlencode(params);path=RAW/f'position-{target}.json';blob=fetch(url,path,refresh);d=json.loads(blob);text=d.get('result','');source=dict(url=url,raw_file='spacecraft_sources/'+path.name,sha256=digest(blob),target_id=target,frame='Heliocentric ICRF, geometric, km',epoch_jd_tdb=jd)
    if '$$SOE'not in text:return None,source,(d.get('error')or text)[-1200:]
    if not re.search(r'Target body name:.*\('+str(target)+r'\)',text):return None,source,'Target identity mismatch'
    row=next(csv.reader(io.StringIO(text.split('$$SOE')[1].split('$$EOE')[0].strip())))
    return list(map(float,row[2:8])),source,None

def build(refresh=False):
    RAW.mkdir(exist_ok=True);t=Time(EPOCH,scale='utc');jd=float(t.tdb.jd)
    seed=Path('/tmp/starmaps-spacecraft')
    for key,name in [('satcat.csv','satcat.csv'),('earth-active','active.csv'),('horizons-list','horizons-list.json')]:
        if(seed/key).exists()and not(RAW/name).exists():(RAW/name).write_bytes((seed/key).read_bytes())
    cat_blob=fetch(CAT,RAW/'satcat.csv',refresh);gp_blob=fetch(GP,RAW/'active.csv',refresh)
    cat=list(csv.DictReader(io.StringIO(cat_blob.decode())));gp=list(csv.DictReader(io.StringIO(gp_blob.decode())))
    if len(cat)<1000 or len(gp)<1000:raise ValueError('Unexpected public catalogue response')
    bodies={}
    for name,target in PLANETS.items():
        point,source,error=state(target,jd,refresh)
        if error:raise ValueError(name+': '+error)
        bodies[name]=dict(position_km=point[:3],source=source)
    for name,radius in dict(Earth=6371.0084,Moon=1737.4,Mars=3389.5,Venus=6051.8,Mercury=2439.4,Jupiter=69911,Saturn=58232,Uranus=25362,Neptune=24622,Pluto=1188.3,Titan=2574.73,Sun=695700).items():bodies[name]['radius_km']=radius
    iers.conf.auto_download=False;matrix=TEME(CartesianRepresentation(np.eye(3)*u.km),obstime=t).transform_to(GCRS(obstime=t)).cartesian.xyz.to_value(u.km)
    assert np.max(abs(matrix.T@matrix-np.eye(3)))<1e-8
    source_gp=dict(url=GP,raw_file='spacecraft_sources/active.csv',sha256=digest(gp_blob),method='SGP4 OMM; TEME rotated to GCRS/J2000-aligned axes with Astropy at the UTC snapshot epoch',teme_to_gcrs=matrix.tolist())
    records={};by_designator={};earth=np.array(bodies['Earth']['position_km']);propagated=0
    for c in cat:
        if c['OBJECT_TYPE']!='PAY'or c['DECAY_DATE']:continue
        identifier='norad:'+c['NORAD_CAT_ID'];center={'EA':'Earth','MO':'Moon','MA':'Mars','VE':'Venus','SS':'Solar system'}.get(c['ORBIT_CENTER'],'Solar system')
        rec=dict(id=identifier,name=c['OBJECT_NAME'],designator=c['OBJECT_ID'],norad_id=int(c['NORAD_CAT_ID']),group=center,kind='spacecraft',status=c['OPS_STATUS_CODE']or'unknown',status_source='CelesTrak SATCAT operational status code',owner=c['OWNER'],launch_date=c['LAUNCH_DATE'],position_km=None,relative_position_km=None,position_note='No public orbital elements matched in the acquired active GP set.',source_url='https://celestrak.org/satcat/records.php?CATNR='+c['NORAD_CAT_ID'],model_key=None,image=None)
        records[identifier]=rec;by_designator[c['OBJECT_ID']]=identifier
    for row in gp:
        identifier='norad:'+row['NORAD_CAT_ID']
        if identifier not in records:continue
        rec=records[identifier]
        try:
            age=float(t.utc.jd-Time(row['EPOCH'],scale='utc').jd);rec['elements_epoch_utc']=row['EPOCH'];rec['elements_age_days']=round(age,6)
            if abs(age)>7:rec['position_note']='Element epoch is more than seven days from the snapshot; position withheld.';continue
            sat=Satrec();omm.initialize(sat,row);error,pos,velocity=sat.sgp4(float(t.utc.jd1),float(t.utc.jd2))
            if error:rec['position_note']='SGP4 propagation error '+str(error);continue
            relative=matrix@np.array(pos)
            if not np.isfinite(relative).all()or np.linalg.norm(relative)<6300:rec['position_note']='Invalid or below-surface orbital solution; position withheld.';continue
            rec.update(group='Earth',relative_position_km=np.round(relative,4).tolist(),position_km=np.round(earth+relative,4).tolist(),position_note='Dated SGP4 snapshot, not live telemetry. No extrapolation is performed by the viewer.',position_source='CelesTrak GP / SGP4 / Astropy GCRS',inclination_deg=float(row['INCLINATION']),period_minutes=1440/float(row['MEAN_MOTION']));propagated+=1
        except Exception as exc:rec['position_note']='Could not validate orbital solution: '+str(exc)[:160]
    list_url=API+'?format=json&COMMAND=%27*%27&MAKE_EPHEM=%27NO%27';listing=json.loads(fetch(list_url,RAW/'horizons-list.json',refresh))['result'];candidates=[]
    for line in listing.splitlines():
        m=re.match(r'^\s*(-\d+)\s+(.+)',line)
        if not m:continue
        target=int(m[1]);rest=m[2];designation=re.search(r'\b\d{4}-\d{3}[A-Z0-9]+',rest);name=re.split(r'\s{2,}',rest)[0];name=re.sub(r'\s*\(spacecraft.*','',name).strip();candidates.append((target,name,designation.group()if designation else'',line.strip()))
    def acquire(candidate):
        target,name,designation,line=candidate
        try:point,source,error=state(target,jd,refresh)
        except Exception as exc:point,source,error=None,dict(url=API),str(exc)
        time.sleep(.15)
        print(target,name,'available'if point else'unavailable',flush=True)
        return candidate,point,source,error
    available=0
    with concurrent.futures.ThreadPoolExecutor(3)as pool:
        for (target,name,designation,line),point,source,error in pool.map(acquire,candidates):
            identifier=by_designator.get(designation)or('horizons:'+str(target));rec=records.get(identifier)
            if rec is None:
                rec=dict(id=identifier,name=name,designator=designation,group='Solar system',kind='spacecraft',status='unknown',status_source='Operational status not inferred from trajectory availability',position_km=None,relative_position_km=None,model_key=None,image=None,source_url='https://ssd.jpl.nasa.gov/horizons/');records[identifier]=rec
            rec.update(horizons_id=target,horizons_name=name,horizons_catalogue_line=line,horizons_source=source)
            # Keep recent public Earth tracking in preference to a potentially
            # stale independent spacecraft trajectory from Horizons.
            if rec.get('position_km')is not None:continue
            if point:
                p=np.array(point[:3]);distances={n:float(np.linalg.norm(p-b['position_km']))for n,b in bodies.items()if n!='Sun'};group='Solar system'
                for n,limit in [('Moon',100000),('Earth',2000000),('Mars',2000000),('Venus',2000000),('Mercury',500000),('Jupiter',50000000),('Saturn',60000000),('Uranus',60000000),('Neptune',60000000),('Pluto',10000000)]:
                    if distances[n]<limit:group=n;break
                parent='Sun'if group=='Solar system'else group
                rec.update(group=group,position_km=point[:3],relative_position_km=(p-bodies[parent]['position_km']).tolist(),position_note='Dated JPL geometric trajectory snapshot; may contain predictions. Trajectory availability is not evidence that a mission is operational.',position_source='JPL Horizons',velocity_km_s=point[3:]);available+=1
            else:rec['position_note']='No validated trajectory at the snapshot epoch: '+(error or'unknown reason')[-500:]
    provenance=dict(celestrak_catalogue=dict(url=CAT,raw_file='spacecraft_sources/satcat.csv',sha256=digest(cat_blob)),celestrak_elements=source_gp,horizons_catalogue=dict(url=list_url,raw_file='spacecraft_sources/horizons-list.json',sha256=digest((RAW/'horizons-list.json').read_bytes())))
    dataset=dict(format='starmaps.spacecraft.v1',epoch_utc=EPOCH+'Z',epoch_jd_tdb=jd,downloaded_utc=datetime.now(timezone.utc).isoformat(),coordinate_frame='Heliocentric ICRF-aligned Cartesian kilometres. Earth SGP4 states transformed TEME to GCRS before heliocentric translation.',coverage_note='Public catalogue snapshot, not an exhaustive inventory of all spacecraft or live tracking. Non-payload objects and decayed SATCAT records are excluded. Objects without validated coordinates remain searchable and unplaced. Operational status and model availability are separate.',bodies=bodies,sources=provenance,statistics=dict(satcat_rows=len(cat),undecayed_payloads=sum(r['OBJECT_TYPE']=='PAY'and not r['DECAY_DATE']for r in cat),gp_rows=len(gp),sgp4_positions=propagated,horizons_candidates=len(candidates),additional_horizons_positions=available),records=list(records.values()))
    (ROOT/'spacecraft.json').write_text(json.dumps(dataset,separators=(',',':'))+'\n');print(json.dumps(dataset['statistics']),flush=True)
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--refresh',action='store_true');build(parser.parse_args().refresh)
