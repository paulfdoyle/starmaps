#!/usr/bin/env python3
"""Published rover routes and bounded orbital context, never a global download.

Coordinate samples are retained. The source route is not resampled onto an
invented road. Gaps remain separate, and sparse/localization-derived segments
are explicitly identified. Terrain is MOLA context, not wheel-scale stereo.
"""
import csv,hashlib,io,json,math,struct,zipfile
from datetime import datetime,timezone
from pathlib import Path
import concurrent.futures
import numpy as np
import requests
from PIL import Image
import rasterio
from rasterio.windows import from_bounds
from rasterio.enums import Resampling
from scipy.spatial import cKDTree

ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/'datasets/mars_demo/journeys';RAW=OUT/'sources';R=3396190.
MOLA='https://planetarymaps.usgs.gov/mosaic/Mars_MGS_MOLA_DEM_mosaic_global_463m.tif'
CTX='https://astro.arcgis.com/arcgis/rest/services/OnMars/CTX/MapServer/tile/{z}/{y}/{x}'
MISSIONS=[('perseverance','Perseverance','M20','2021-02-18T20:55:00Z','Jezero crater'),('curiosity','Curiosity','MSL','2012-08-06T05:17:57Z','Gale crater'),('spirit','Spirit','MERA','2004-01-04T04:35:00Z','Gusev crater'),('opportunity','Opportunity','MERB','2004-01-25T05:05:00Z','Meridiani Planum')]
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def fetch(url,path,limit=20_000_000):
 if not path.exists():
  response=requests.get(url,timeout=60);response.raise_for_status()
  if len(response.content)>limit:raise ValueError('Bounded source limit: '+url)
  path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(response.content)
 return path.read_bytes()
def distance(a,b):
 x=math.radians(b[0]-a[0])*math.cos(math.radians((a[1]+b[1])/2));y=math.radians(b[1]-a[1]);return math.hypot(x,y)*R
def coordinates(line):
 out=[]
 for p in line:
  if not all(math.isfinite(float(v))for v in p[:2]):raise ValueError('Nonfinite route')
  v=[float(p[0]),float(p[1]),float(p[2])if len(p)>2 and -10000<float(p[2])<20000 else None]
  if not out or distance(out[-1],v)>.005:out.append(v)
 return out
def shape_lines(path):
 z=zipfile.ZipFile(path);prj=z.read(next(n for n in z.namelist()if n.lower().endswith('.prj'))).decode();assert '3396190' in prj and 'GEOGCS' in prj
 b=z.read(next(n for n in z.namelist()if n.lower().endswith('.shp')));off=100;out=[]
 while off<len(b):
  _,words=struct.unpack_from('>2i',b,off);rec=b[off+8:off+8+words*2];off+=8+words*2;kind=struct.unpack_from('<i',rec)[0]
  if kind!=3:raise ValueError('Expected source geographic polylines')
  parts,count=struct.unpack_from('<2i',rec,36);starts=list(struct.unpack_from('<'+'i'*parts,rec,44))+[count];pts=np.frombuffer(rec,'<f8',offset=44+parts*4,count=count*2).reshape(-1,2)
  out.append([pts[starts[i]:starts[i+1]].tolist()for i in range(parts)])
 return out,prj
def route(mission):
 if mission in ['MERA','MERB']:
  page='https://an.rsl.wustl.edu/mera/AN/pages/mer/mer_traverse.htm';name='MERA_traverse'if mission=='MERA'else'MERB_traverse_5130';url='https://an.rsl.wustl.edu/mera/AN/meri/MER/traverse/'+name
  fetch(url+'.zip',RAW/(mission+'.zip'));fetch(url+'.csv',RAW/(mission+'.csv'));lines,prj=shape_lines(RAW/(mission+'.zip'));rows=list(csv.DictReader(io.StringIO((RAW/(mission+'.csv')).read_text())));assert len(rows)==len(lines)
  segments=[]
  for index,(parts,row)in enumerate(zip(lines,rows)):
   for part,line in enumerate(parts):
    c=coordinates(line)
    if len(c)>1:segments.append(dict(coordinates=c,sol=int(row['START_SOL']),end_sol=int(row['END_SOL']),source_index=index,part=part,site=int(row['SITE']),drive=int(row['DRIVE']),sequence='PDS corrected/interpolated site/drive track'))
  return segments,dict(url=page,files=[dict(path='sources/'+mission+'.'+ext,sha256=sha(RAW/(mission+'.'+ext)))for ext in ['zip','csv']],method='Geographic polylines from the PDS corrected traverse shapefile, joined by record index to its same-release CSV sol/site/drive table. Source interpolation and historic map registration are retained.',projection=prj),[]
 url=f'https://mars.nasa.gov/mmgis-maps/{mission}/Layers/json/{mission}_traverse.json';path=RAW/(mission+'-traverse.json')
 if not path.exists():
  existing=ROOT/'datasets/galaxy_atlas/spacecraft_sources'/(mission+'-traverse.json')
  if existing.exists():path.write_bytes(existing.read_bytes())
 geo=json.loads(fetch(url,path));wurl=f'https://mars.nasa.gov/mmgis-maps/{mission}/Layers/json/{mission}_waypoints.json';wp=RAW/(mission+'-waypoints.json');wg=json.loads(fetch(wurl,wp));waypoints=[]
 for f in wg['features']:
  p=f['properties'];c=f['geometry']['coordinates'];waypoints.append(dict(coordinates=c[:3],sol=int(p['sol']),site=int(p['site']),drive=int(p['drive']),rmc=p['RMC'],heading_deg=p.get('yaw'),images=p.get('images',[])))
 lat0=np.mean([p['coordinates'][1]for p in waypoints]);xy=lambda p:np.radians([p[0]*math.cos(math.radians(lat0)),p[1]])*R;tree=cKDTree([xy(p['coordinates'])for p in waypoints]);segments=[]
 features=sorted(enumerate(geo['features']),key=lambda f:f[1]['properties'].get('SCLK_START',f[0]))
 for index,f in features:
  g=f['geometry'];parts=g['coordinates']if g['type']=='MultiLineString'else[g['coordinates']]
  for part,line in enumerate(parts):
   c=coordinates(line)
   if len(c)<2:continue
   props=f['properties'];sol=props.get('sol');site=drive=None;match=None
   if mission=='MSL':
    d,j=tree.query(xy(c[0]));end_d,end_j=tree.query(xy(c[-1]));a=waypoints[int(j)];z=waypoints[int(end_j)];match=float(d)
    if d<2:sol=a['sol'];site=a['site'];drive=a['drive']
   segments.append(dict(coordinates=c,sol=int(sol)if sol is not None else None,end_sol=int(z['sol'])if mission=='MSL'and end_d<2 else sol,site=site,drive=drive,source_index=index,part=part,anchor_distance_m=match,sclk_start=props.get('SCLK_START'),sclk_end=props.get('SCLK_END'),sequence='NASA spacecraft-clock order'if mission=='M20'else'NASA source polyline order; sol labels only at matched waypoint anchors'))
 # NASA MSL lines are kept in source order. There is deliberately no assertion
 # that unlabeled line parts have known spacecraft-clock chronology.
 return segments,dict(url=url,files=[dict(path='sources/'+path.name,sha256=sha(path)),dict(path='sources/'+wp.name,sha256=sha(wp))],method='Unthinned NASA published coordinate polylines. Consecutive duplicates under 5 mm omitted. M20 uses published SCLK ordering. MSL keeps source feature/part ordering; nearest-waypoint sols are attached only within 2 m, without inventing timestamps.'),waypoints
def terrain(key,bounds):
 folder=OUT/key;folder.mkdir(exist_ok=True);heightfile=folder/'height.f32';imagefile=folder/'orbital.jpg';size=129
 # Longitude/latitude pixel-centre grid, with Mars radius rather than Earth CRS.
 west,south,east,north=bounds
 if not heightfile.exists():
  with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN='EMPTY_DIR',CPL_VSIL_CURL_ALLOWED_EXTENSIONS='.tif',GDAL_HTTP_TIMEOUT='60'):
   with rasterio.open(MOLA)as src:
    print(key,'MOLA bounded native window',flush=True)
    # The renderer uses vertices on the bounds, not raster-cell edges. Expand
    # the read by half an output cell so sample centres land on those vertices.
    dx=(east-west)/(size-1);dy=(north-south)/(size-1)
    corners=np.radians([west-dx/2,south-dy/2,east+dx/2,north+dy/2])*R;window=from_bounds(*corners,transform=src.transform);data=src.read(1,window=window,out_shape=(size,size),out_dtype='float32',resampling=Resampling.bilinear,masked=True)
    if np.ma.getmaskarray(data).any()or not np.isfinite(data).all():raise ValueError('MOLA coverage missing')
    heightfile.write_bytes(np.asarray(data,dtype='<f4').tobytes())
 if not imagefile.exists():
  z=11;cols=4096;rows=2048;span=360/cols;x0=math.floor((west+180)/span);x1=math.floor((east+180)/span);y0=math.floor((90-north)/span);y1=math.floor((90-south)/span)
  if (x1-x0+1)*(y1-y0+1)>64:raise ValueError('Route context exceeds bounded tile count')
  canvas=Image.new('RGB',((x1-x0+1)*512,(y1-y0+1)*512));jobs=[(x,y)for y in range(y0,y1+1)for x in range(x0,x1+1)]
  def tile(job):
   x,y=job;p=RAW/f'ctx-{z}-{y}-{x}.png';raw=fetch(CTX.format(z=z,x=x,y=y),p,3_000_000);im=Image.open(io.BytesIO(raw)).convert('RGB');assert im.size==(512,512);return(x,y,im)
  with concurrent.futures.ThreadPoolExecutor(4)as pool:
   for x,y,im in pool.map(tile,jobs):canvas.paste(im,((x-x0)*512,(y-y0)*512))
  left=((west+180)/span-x0)*512;top=((90-north)/span-y0)*512;right=((east+180)/span-x0)*512;bottom=((90-south)/span-y0)*512
  canvas=canvas.crop((round(left),round(top),round(right),round(bottom)));canvas.thumbnail((2048,2048));canvas.save(imagefile,quality=94)
  print(key,'CTX context',len(jobs),'tiles',canvas.size,flush=True)
 return dict(bounds_lon_lat=bounds,grid_shape=[size,size],height=dict(path=key+'/height.f32',sha256=sha(heightfile),source_url=MOLA,source_resolution_m=463.,vertical_datum='MOLA areoid',note='Regional context; 129 grid samples interpolate the native ~463 m MOLA model, not higher-resolution measurements.'),image=dict(path=key+'/orbital.jpg',sha256=sha(imagefile),source_url='https://trek.nasa.gov/tiles/apidoc/trekAPI.html?body=mars',layer='CTX_beta01_uncontrolled_5m_Caltech',note='NASA Mars Trek/Caltech uncontrolled CTX mosaic, displayed at ~10 m/pixel before bounded image resizing. Registration offsets relative to corrected rover tracks may remain. Monochrome visible imagery, not natural colour.'))
def build():
 OUT.mkdir(parents=True,exist_ok=True);RAW.mkdir(exist_ok=True);missions=[]
 for key,name,mission,landing,site in MISSIONS:
  segments,source,waypoints=route(mission);total=0.;last=None;sols=[];allpoints=[]
  for s in segments:
   s['length_m']=sum(distance(a,b)for a,b in zip(s['coordinates'],s['coordinates'][1:]));s['distance_start_m']=total;s['gap_before_m']=distance(last,s['coordinates'][0])if last else 0.;total+=s['length_m'];last=s['coordinates'][-1];allpoints.extend(s['coordinates']);
   if s['sol']is not None:sols.append(s['sol'])
  p=np.array([v[:2]for v in allpoints]);bounds=[float(p[:,0].min()-.012),float(p[:,1].min()-.012),float(p[:,0].max()+.012),float(p[:,1].max()+.012)];context=terrain(key,bounds)
  missions.append(dict(id=key,name=name,mission=mission,site=site,landing_utc=landing,route_available=True,segments=segments,waypoints=waypoints,length_m=total,sol_range=[min(sols),max(sols)],source=source,context=context,model_key='opportunity'if key=='spirit'else key,route_policy='Published positions are retained. Playback interpolates along each published line at an illustrative speed. Gaps over 5 m pause playback; they are never driven across as invented straight lines. This is a route reconstruction, not continuous wheel telemetry.',terrain_policy='Full-route context uses coarse global MOLA relief and uncontrolled CTX imagery. Wheel-scale 3D terrain remains a separate measured stereo site; fine terrain is not extrapolated across the mission.'))
  print(name,len(segments),'segments',len(allpoints),'points',round(total,1),'m',flush=True)
 for key,name,lon,lat,date,url in [('sojourner','Sojourner',326.52,19.30,'1997-07-04T16:56:55Z','https://pds-geosciences.wustl.edu/missions/mpf/'),('zhurong','Zhurong',109.925,25.066,'2021-05-14T23:18:00Z','https://www.cnsa.gov.cn/english/')]:
  missions.append(dict(id=key,name=name,route_available=False,location_lon_lat=[lon,lat],landing_utc=date,source=dict(url=url),note='Landing-site sky is available. A sufficiently documented machine-readable traverse has not been imported; no route is fabricated.'))
 meta=dict(format='starmaps.mars-journeys.v1',acquired_utc=datetime.now(timezone.utc).isoformat(),radius_m=R,missions=missions,credit='Route data NASA/JPL-Caltech and PDS Geosciences Node; CTX NASA/JPL/MSSS/Caltech via Mars Trek; MOLA NASA GSFC/USGS. Original source coordinates and provenance retained.',sky=dict(manifest='sky.json'),limits=['Published rover routes are localization reconstructions, not exact continuous wheel tracks.','MSL source polylines do not supply SCLK or per-line sols; source order and matched waypoint labels are exposed instead of fabricated chronology.','Sojourner and Zhurong are landing-site sky entries pending imported route data.','Sky UTC is an independently selectable simulated clock, not a reconstruction of actual exposure or drive time.'])
 (OUT/'journeys.json').write_text(json.dumps(meta,separators=(',',':'))+'\n');print('Wrote journeys.json',flush=True)
if __name__=='__main__':build()
