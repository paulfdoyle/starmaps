#!/usr/bin/env python3
"""Index bounded HiRISE route windows and real, source-linked panorama stops."""
import concurrent.futures
import hashlib
import io
import json
import math
import re
from pathlib import Path
from urllib.parse import urljoin
import numpy as np
import requests
from bs4 import BeautifulSoup
from PIL import Image

ROOT=Path(__file__).resolve().parents[2]
BASE=ROOT/'datasets/mars_demo/journeys'
RAW=BASE/'sources/surface'
OUT=BASE/'surface'
ASU='https://mastcamz.asu.edu/mastcam-zs-360-panorama-collection/'
R=3396190.;RAD=math.pi/180

def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def get(url,path,limit=20_000_000):
 if not path.exists():
  with requests.get(url,timeout=(15,75),stream=True)as response:
   response.raise_for_status();parts=[];size=0
   for chunk in response.iter_content(262144):
    size+=len(chunk)
    if size>limit:raise ValueError('Bounded download exceeded: '+url)
    parts.append(chunk)
   path.parent.mkdir(parents=True,exist_ok=True);temp=path.with_suffix(path.suffix+'.tmp');temp.write_bytes(b''.join(parts));temp.replace(path)
 return path.read_bytes()
def projection(m):
 w,s,e,n=m['context']['bounds_lon_lat'];return[(w+e)/2,(s+n)/2]
def xy(p,origin):return np.array([(p[0]-origin[0])*R*RAD*math.cos(origin[1]*RAD),(p[1]-origin[1])*R*RAD])
def nearest(m,lonlat=None,sol=None):
 origin=projection(m);best=None
 segments=m['segments'];matching=[(i,s)for i,s in enumerate(segments)if sol is not None and s['sol']is not None and abs(s['sol']-sol)<=2]
 candidates=matching or list(enumerate(segments))
 if lonlat is None:
  i,s=min(candidates,key=lambda v:abs((v[1]['sol']or 0)-(sol or 0)));p=s['coordinates'][0]
  return dict(segment=i,offset_m=0.,distance_m=s['distance_start_m'],location_lon_lat=p[:2],match='Nearest published sol; camera station not independently localized',sol_offset=abs((s['sol']or 0)-(sol or 0)))
 at=xy(lonlat,origin)
 for i,s in candidates:
  pts=np.array([xy(p,origin)for p in s['coordinates']]);a,b=pts[:-1],pts[1:];delta=b-a;length=np.linalg.norm(delta,axis=1);t=np.clip(np.sum((at-a)*delta,axis=1)/np.maximum(1e-20,length**2),0,1);d=np.linalg.norm(a+delta*t[:,None]-at,axis=1);j=int(d.argmin());score=float(d[j])
  if best is None or score<best[0]:best=(score,i,float(length[:j].sum()+length[j]*t[j]),s)
 d,i,offset,s=best
 return dict(segment=i,offset_m=offset,distance_m=s['distance_start_m']+offset,location_lon_lat=list(lonlat),match='Published waypoint matched to route polyline',route_offset_m=d)

def terrain_index(m):
 p=RAW/(m['id']+'-dtm-catalogue.json');url='https://stac.astrogeology.usgs.gov/api/collections/mro_hirise_socet_dtms/items?bbox='+','.join(map(str,m['context']['bounds_lon_lat']))+'&limit=100';catalogue=json.loads(get(url,p));features=catalogue['features'];sources={}
 # The endpoint can emit an empty continuation; follow only one bounded page.
 link=next((x['href']for x in catalogue.get('links',[])if x.get('rel')=='next'),None)
 if link:
  page=json.loads(get(link,RAW/(m['id']+'-dtm-page2.json')));features+=page.get('features',[])
 for f in features:
  assets=f['assets'];keys=[k for k,a in assets.items()if ('ortho_'in k or 'ORTHO'in k)and not any(x in k.lower()for x in ['label','thumbnail'])and '.tif'in a['href']]
  keys=[k for k in keys if 'RED'in assets[k]['title'].upper()or 'RED'in assets[k]['href'].upper()]
  if not keys:continue
  key='ortho_2'if 'ortho_2'in keys else next((k for k in keys if '_A_01_'in k),keys[0]);sources[f['id']]=dict(id=f['id'],bbox=f['bbox'],dtm_url=assets['dtm']['href'],ortho_url=assets[key]['href'],source_spacing_m=f['properties']['gsd'],source_url=f'https://stac.astrogeology.usgs.gov/api/collections/mro_hirise_socet_dtms/items/{f["id"]}')
 origin=projection(m);cells={}
 for i,s in enumerate(m['segments']):
  for j,p in enumerate(s['coordinates']):
   e,n=xy(p,origin);cell=(round(e/512),round(n/512))
   if cell not in cells:cells[cell]=(i,j,s['distance_start_m'],p)
 patches=[]
 for (x,y),(i,j,d,p)in cells.items():
  e,n=x*512.,y*512.;lon=e/(R*RAD*math.cos(origin[1]*RAD))+origin[0];lat=n/(R*RAD)+origin[1];candidates=[k for k,v in sources.items()if v['bbox'][0]<=lon<=v['bbox'][2]and v['bbox'][1]<=lat<=v['bbox'][3]]
  if not candidates:continue
  # Put the known landing-area DTM first, then newest source order.
  if m['id']=='perseverance':candidates.sort(key=lambda k:k!='DTEEC_045994_1985_046060_1985_U01')
  patches.append(dict(id=f'{m["id"]}-{x+1000}-{y+1000}',mission=m['id'],centre_east_north_m=[e,n],centre_lon_lat=[lon,lat],extent_m=1024.,grid_shape=[513,513],candidates=candidates,route=nearest(m,p[:2],m['segments'][i]['sol'])))
 return sources,patches

def photo_asset(entry,url):
 folder=OUT/'panoramas';folder.mkdir(exist_ok=True);path=folder/(entry['id']+'.jpg');meta=folder/(entry['id']+'.json')
 if path.exists()and meta.exists():
  previous=json.loads(meta.read_text())
  if previous['image']['source_url']==url:
   updated={**previous,**entry};meta.write_text(json.dumps(updated,indent=2)+'\n');return updated
 rawpath=RAW/(entry['id']+'.image');raw=get(url,rawpath,35_000_000)
 im=Image.open(io.BytesIO(raw));original=im.size
 if im.width>40000 or im.height>15000 or im.width*im.height>160_000_000:raise ValueError('Panorama decode budget exceeded')
 im.draft('RGB',(8192,4096));im=im.convert('RGB');im.thumbnail((8192,4096),Image.Resampling.LANCZOS);im.save(path,quality=94)
 result=dict(**entry,image=dict(path='surface/panoramas/'+path.name,sha256=sha(path),size=list(im.size),source_size=list(original),source_url=url,source_sha256=hashlib.sha256(raw).hexdigest()),display_policy='Photographic panorama crop; horizontal wrap only for published 360-degree mosaics. Image vertical panning, not inferred elevation calibration. No translational parallax or reconstructed hidden terrain.')
 meta.write_text(json.dumps(result,indent=2)+'\n');rawpath.unlink();return result

def asu_entries(m):
 soup=BeautifulSoup(get(ASU,RAW/'asu-panoramas.html'),'html.parser');choices={}
 for figure in soup.find_all('figure'):
  caption=figure.get_text(' ',strip=True);img=figure.find('img')
  if not img or 'natural color'not in caption.lower()or 'cylindrical'not in caption.lower():continue
  number=re.search(r'Panorama #0*(\d+)',caption);sol=re.search(r'sols?\s*(\d+)(?:\s*(?:-|–|and|to)\s*(\d+))?',caption,re.I)
  if not number or not sol or int(img.get('height',0))/max(1,int(img.get('width',1)))<.10:continue
  index=int(number[1])
  if index not in choices:choices[index]=(caption,img,int(sol[1]),int(sol[2]or sol[1]))
 entries=[]
 for index,(caption,img,sol,end_sol)in sorted(choices.items()):
  media_id=next(c.split('-')[-1]for c in img['class']if c.startswith('wp-image-'));media=json.loads(get('https://mastcamz.asu.edu/wp-json/wp/v2/media/'+media_id,RAW/('asu-media-'+media_id+'.json')));url=media['source_url'];entry=dict(id=f'perseverance-pano-{index:02}',mission='perseverance',title=caption.split('Panorama #',1)[1].split(',')[0].strip().rstrip('.'),capture_sol=sol,capture_sol_end=end_sol,source_url=ASU,credit='NASA/JPL-Caltech/ASU/MSSS',colour='Natural-colour Mastcam-Z team release',wrap=True,north_at_centre=True,route=nearest(m,sol=sol),station_policy='Associated with the nearest recorded mission sol; camera position may differ from that route position. Sol range and source page are retained.')
  # A waypoint in the stated observation sol range is a stronger station anchor.
  separation=lambda w:max(sol-w['sol'],w['sol']-end_sol,0)
  ws=[w for w in m['waypoints']if separation(w)<=2]
  if ws:
   w=min(ws,key=separation);entry['route']=nearest(m,w['coordinates'][:2],w['sol']);entry['route']['waypoint_sol']=w['sol'];entry['route']['capture_range_sol_offset']=separation(w)
  entries.append((entry,url))
 return entries

def nasa_entry(m,slug,sol,title,colour='Monochrome Navcam mosaic',wrap=True):
 url='https://science.nasa.gov/resource/'+slug+'/';p=RAW/(m['id']+'-'+str(sol)+'.html');soup=BeautifulSoup(get(url,p),'html.parser');links=[a['href']for a in soup.find_all('a',href=True)if re.search(r'\.(png|jpe?g)(\?|$)',a['href'],re.I)]
 image=next((h for h in links if '/deepzooms/'in h),next((h for h in links if '/detail_files/'in h),next((h for h in links if 'PIA16440'in h),links[-1]if links else None)))
 if m['id']=='spirit':image='https://assets.science.nasa.gov/content/dam/science/psd/photojournal/pia/pia16/pia16440/PIA16440.jpg';url='https://science.nasa.gov/photojournal/spirit-mars-rover-in-mcmurdo-panorama/'
 if not image:raise ValueError('No documented image on '+url)
 entry=dict(id=f'{m["id"]}-pano-{sol}',mission=m['id'],title=title,capture_sol=sol,source_url=url,credit='NASA/JPL-Caltech'+('/Cornell/ASU'if m['id']in['spirit','opportunity']else''),colour=colour,wrap=wrap,north_at_centre=False,route=nearest(m,sol=sol),station_policy='Photo associated with nearest published sol; exact camera position and vertical angular calibration are not independently established.')
 if m['id']=='curiosity':
  match=re.search(r'drive\s+([\d,]+),\s*site number\s+([\d,]+)',soup.get_text(' ',strip=True),re.I)
  if match:
   drive,site=[int(v.replace(',',''))for v in match.groups()];w=next((w for w in m['waypoints']if w['site']==site and w['drive']==drive),None)
   if w:entry['route']=nearest(m,w['coordinates'][:2],w['sol']);entry['route']['rmc']=w['rmc'];entry['station_policy']='Published panorama site/drive matched to NASA waypoint and route.'
 return entry,image

def build():
 RAW.mkdir(parents=True,exist_ok=True);OUT.mkdir(exist_ok=True);missions=json.loads((BASE/'journeys.json').read_text())['missions'][:4];sources={};patches=[];photos=[];errors=[]
 for m in missions:
  s,p=terrain_index(m);sources.update(s);patches+=p
  print(m['id'],len(p),'detail windows indexed',flush=True)
 entries=asu_entries(missions[0]);print(len(entries),'Mastcam-Z natural-colour panoramas indexed',flush=True)
 for sol in [351,2032,3962,4813,4874]:
  slug=f'sol-{sol:04}-right-navigation-camera-cylindrical-'+('perspective'if sol in[351,2032]else'projection')
  try:entries.append(nasa_entry(missions[1],slug,sol,f'Navcam panorama · sol {sol}'))
  except Exception as e:errors.append(str(e))
 try:entries.append(nasa_entry(missions[2],'spirit-mars-rover-in-mcmurdo-panorama-2',814,'McMurdo · Low Ridge · sols 814–980','Pancam approximate true-colour composite; source sky seams edited'))
 except Exception as e:errors.append(str(e))
 for mission,sol,title,url,image,colour in [
  (missions[3],2811,'Greeley Haven · sols 2811–2947','https://science.nasa.gov/photojournal/greeley-panorama-from-opportunitys-fifth-martian-winter-false-color/','https://assets.science.nasa.gov/content/dam/science/psd/photojournal/pia/pia15/pia15689/PIA15689.jpg','Enhanced / false-colour Pancam release'),
  (missions[1],2597,'Glen Torridon · November 2019','https://www.usgs.gov/media/images/curiosity-rover-panorama-glen-torridon','https://assets.science.nasa.gov/content/dam/science/psd/photojournal/pia/pia23/pia23623/PIA23623.jpg','NASA Mastcam colour composite, as published')]:
  entries.append((dict(id=f'{mission["id"]}-pano-{sol}',mission=mission['id'],title=title,capture_sol=sol,source_url=url,credit='NASA/JPL-Caltech/MSSS'if mission['id']=='curiosity'else'NASA/JPL-Caltech/Cornell/ASU',colour=colour,wrap=True,north_at_centre=False,route=nearest(mission,sol=sol),station_policy='Associated with the nearest published sol; camera station not independently localized.'),image))
 def acquire(pair):
  entry,url=pair
  try:
   result=photo_asset(entry,url);print('Panorama ready',entry['id'],result['image']['size'],flush=True);return result
  except Exception as e:print('Panorama unavailable',entry['id'],str(e),flush=True);errors.append(entry['id']+': '+str(e));return None
 with concurrent.futures.ThreadPoolExecutor(3)as pool:photos=[v for v in pool.map(acquire,entries)if v]
 out=dict(format='starmaps.mars-surface.v1',terrain_sources=sources,patches=patches,panoramas=photos,terrain_policy='Bounded 1024 m HiRISE DTM/ortho windows. Native ~1–2 m source heights sampled at 2 m, red-band orthophoto sampled at 0.5 m. No synthetic rocks or missing height filling. Coarse measured MOLA remains outside valid HiRISE coverage; a 96 m rendering margin joins the measured surfaces.',panorama_policy='Real published mosaics at discrete observation stops. No continuous image coverage or parallax is inferred between stations. Capture sol can span several days and the route association can be approximate.',unavailable=errors)
 (OUT/'index.json').write_text(json.dumps(out,separators=(',',':'))+'\n');print('Wrote surface/index.json',len(patches),'patches',len(photos),'photos',flush=True)
if __name__=='__main__':build()
