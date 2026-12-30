#!/usr/bin/env python3
"""Bounded offline Mars sky: JPL DE440s/IAU Mars rotations and local BSC stars.

No live ephemeris service is needed by either viewer. The original SPICE kernels
are retained; a compact 3-hour table is validated against direct SPICE calls.
"""
import hashlib,json,math,struct,sys
from datetime import datetime,timezone
from pathlib import Path
import numpy as np
import requests
import spiceypy as spice
from scipy.spatial.transform import Rotation

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'datasets/mars_demo/journeys'
RAW=OUT/'sources'
AU=149597870.7
KERNELS={
 'de440s.bsp':'https://naif.jpl.nasa.gov/pub/naif/generic_kernels/spk/planets/de440s.bsp',
 'pck00011.tpc':'https://naif.jpl.nasa.gov/pub/naif/generic_kernels/pck/pck00011.tpc',
 'naif0012.tls':'https://naif.jpl.nasa.gov/pub/naif/generic_kernels/lsk/naif0012.tls',
}
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def unit(v):return v/np.linalg.norm(v)
def quat(q0,q1,f):
 q0=unit(q0);q1=unit(q1);d=np.dot(q0,q1)
 if d<0:q1=-q1;d=-d
 if d>.9995:return unit(q0*(1-f)+q1*f)
 a=math.acos(np.clip(d,-1,1));return (q0*math.sin((1-f)*a)+q1*math.sin(f*a))/math.sin(a)
def basis(lon,lat):
 a,h=np.radians([lon,lat]);return np.array([[-math.sin(a),math.cos(a),0],[-math.sin(h)*math.cos(a),-math.sin(h)*math.sin(a),math.cos(h)],[math.cos(h)*math.cos(a),math.cos(h)*math.sin(a),math.sin(h)]])
def sample(rows,start,step,utc,lon,lat):
 x=(utc-start)/step;i=min(len(rows)-2,max(0,int(x)));f=x-i;r=Rotation.from_quat(quat(rows[i,:4].astype(float),rows[i+1,:4].astype(float),f)).as_matrix();b=basis(lon,lat);at=b[2]*3396.19
 return [unit(b@(r@((rows[i,j:j+3].astype(float)*(1-f)+rows[i+1,j:j+3]*f)*AU)-at))for j in [4,7]]
def build():
 RAW.mkdir(parents=True,exist_ok=True)
 for name,url in KERNELS.items():
  p=RAW/name
  if not p.exists():
   response=requests.get(url,timeout=90);response.raise_for_status()
   if len(response.content)>40_000_000:raise ValueError('Kernel exceeds bounded download')
   p.write_bytes(response.content)
  spice.furnsh(str(p))
 start=datetime(1997,1,1,tzinfo=timezone.utc).timestamp();stop=datetime(2031,1,1,tzinfo=timezone.utc).timestamp();step=10800.;count=round((stop-start)/step)+1
 rows=np.empty((count,10),dtype='<f4');path=OUT/'sky.bin'
 if path.exists() and path.stat().st_size==32+count*40:
  raw=path.read_bytes();rows=np.frombuffer(raw,'<f4',offset=32).reshape(-1,10).copy();print('Using cached Mars sky table',len(rows),flush=True)
 else:
  for i in range(count):
   utc=datetime.fromtimestamp(start+i*step,timezone.utc).strftime('%Y-%m-%dT%H:%M:%S');et=spice.str2et(utc)
   rows[i,:4]=Rotation.from_matrix(spice.pxform('J2000','IAU_MARS',et)).as_quat()
   for j,target in [(4,'SUN'),(7,'EARTH')]:rows[i,j:j+3]=np.array(spice.spkezr(target,et,'J2000','LT+S','MARS BARYCENTER')[0][:3])/AU
   if i%10000==0:print('Mars sky table',i,'/',count,flush=True)
  temp=path.with_suffix('.tmp');temp.write_bytes(b'MARSSKY1'+struct.pack('<ddII',start,step,count,10)+rows.tobytes());temp.replace(path)
 # Independent direct topocentric SPICE comparisons, off the stored time grid.
 checks=[]
 for lon,lat,date in [(77.45,18.44,'2021-03-05T05:23:17'),(137.44,-4.59,'2014-06-07T17:43:01'),(175.48,-14.57,'2006-08-03T03:12:34'),(-5.53,-1.95,'2018-03-04T22:17:12'),(109.93,25.07,'2026-12-27T09:32:18')]:
  unix=datetime.fromisoformat(date).replace(tzinfo=timezone.utc).timestamp();et=spice.str2et(date);r=spice.pxform('J2000','IAU_MARS',et);b=basis(lon,lat);values=sample(rows,start,step,unix,lon,lat)
  for actual,target in zip(values,['SUN','EARTH']):
   p=spice.spkcpo(target,et,'J2000','OBSERVER','LT+S',b[2]*3396.19,'MARS BARYCENTER','IAU_MARS')[0][:3];expected=unit(b@r@p);error=math.degrees(math.atan2(np.linalg.norm(np.cross(actual,expected)),np.dot(actual,expected)))*3600
   checks.append(dict(target=target,utc=date,lon=lon,lat=lat,error_arcsec=error,expected_enu=expected.tolist(),table_enu=actual.tolist()))
 if max(c['error_arcsec']for c in checks)>3:raise ValueError('Interpolated sky differs by more than 3 arcsec from direct topocentric SPICE')
 # Read only the existing public bright-star source; do not touch active catalogues.
 sys.path.insert(0,str(ROOT/'src'))
 from starmaps.catalog_download import parse_bsc_export
 from astropy.coordinates import SkyCoord,FK5
 from astropy import units as u
 source=ROOT/'data/raw/heasarc_bsc5p.tdat.gz';table,_=parse_bsc_export(source.read_bytes())
 good=np.array([not np.ma.is_masked(v)and math.isfinite(float(v))and float(v)<=6.5 for v in table['vmag']]);t=table[good];valid=np.array([not np.ma.is_masked(r)and not np.ma.is_masked(d)for r,d in zip(t['ra'],t['dec'])]);t=t[valid]
 directions=SkyCoord(ra=np.array(t['ra'])*u.deg,dec=np.array(t['dec'])*u.deg,frame=FK5(equinox='J2000')).icrs.cartesian.xyz.value.T
 def colour(bv):
  if np.ma.is_masked(bv):return [235,239,255]
  bv=float(np.clip(bv,-.35,2.));temp=4600*(1/(.92*bv+1.7)+1/(.92*bv+.62));w=np.array([700.,546.,435.])*1e-9
  rgb=np.expm1(.01438777/(w*6500.))/np.expm1(.01438777/(w*temp));rgb=np.power(rgb/max(rgb),1/2.2);return np.uint8(np.clip(rgb,0,1)*255).tolist()
 stars=[dict(id=int(row['hr']),name=str(row['alt_name'])if not np.ma.is_masked(row['alt_name'])else str(row['name']),direction=d.tolist(),magnitude=float(row['vmag']),rgb=colour(row['bv_color']))for row,d in zip(t,directions)]
 (OUT/'stars.json').write_text(json.dumps(dict(format='starmaps.mars-stars.v1',source_url='https://heasarc.gsfc.nasa.gov/W3Browse/star-catalog/bsc5p.html',source_sha256=sha(source),coordinate_policy='FK5 J2000 transformed to ICRS with Astropy. Fixed native-epoch directions; no unmeasured proper motion or extinction is invented.',colour_policy='Approximate blackbody appearance from B-V; not calibrated display photometry.',stars=stars),separators=(',',':')))
 meta=dict(format='starmaps.mars-sky.v1',table=dict(path='sky.bin',sha256=sha(path),start_unix=start,stop_unix=stop,step_seconds=step,rows=count,columns=['q_x','q_y','q_z','q_w','sun_x_au','sun_y_au','sun_z_au','earth_x_au','earth_y_au','earth_z_au']),stars=dict(path='stars.json',sha256=sha(OUT/'stars.json'),count=len(stars)),kernels=[dict(path='sources/'+n,url=url,sha256=sha(RAW/n))for n,url in KERNELS.items()],method='JPL DE440s light-time and stellar-aberration-corrected Mars-barycentric vectors; IAU_MARS rotations from NAIF pck00011. Runtime subtracts a 3396.19 km spherical surface observer. Mars-system barycentre approximates Mars centre. Star directions fixed at J2000; no terrestrial refraction.',limits=['Geometric reference horizon. Local mountains, dust and refraction change visible sunrise/sunset.','Colour, atmosphere and terrain illumination are illustrative; source ground photographs retain baked-in lighting.','Surface rotational aberration is omitted by the compact table; validation against direct SPICE bounds the tested Sun/Earth error.','Future UTC follows the pinned leap-second kernel; future leap seconds are not predicted.'],validation=dict(maximum_error_arcsec=max(c['error_arcsec']for c in checks),checks=checks))
 (OUT/'sky.json').write_text(json.dumps(meta,indent=2)+'\n');print({'rows':count,'bytes':path.stat().st_size,'stars':len(stars),'max_error_arcsec':meta['validation']['maximum_error_arcsec']},flush=True)
if __name__=='__main__':build()
