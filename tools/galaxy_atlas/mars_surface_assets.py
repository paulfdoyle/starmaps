"""Bounded, selected-window HiRISE cache for the localhost Mars companion.

Only IDs registered in surface/index.json can cause network reads. One selected
window is acquired at a time; requests never launch a mission-wide download.
"""
import hashlib
import json
import math
import threading
from pathlib import Path
import time

import numpy as np
import rasterio
from rasterio.crs import CRS
from rasterio.enums import Resampling
from rasterio.transform import from_bounds
from rasterio.windows import from_bounds as window_from_bounds
from rasterio.warp import reproject, transform_bounds
from PIL import Image

R=3396190.
GEOG=CRS.from_wkt('GEOGCS["Mars_2000",DATUM["Mars_2000",SPHEROID["Mars_2000",3396190,0]],PRIMEM["Reference_Meridian",0],UNIT["degree",0.0174532925199433]]')
LOCK=threading.Lock()
MAX_CACHE_BYTES=512_000_000

class SurfaceBusy(Exception):pass
def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def read_window(url,bounds,size):
 if not url.startswith('https://astrogeo-ard.s3-us-west-2.amazonaws.com/mars/mro/hirise/controlled/dtm/')or not url.endswith('.tif'):raise ValueError('Unregistered raster origin')
 with rasterio.open(url)as src:
  b=transform_bounds(GEOG,src.crs,*bounds,densify_pts=21);window=window_from_bounds(*b,transform=src.transform);window=rasterio.windows.Window(math.floor(window.col_off)-2,math.floor(window.row_off)-2,math.ceil(window.width)+4,math.ceil(window.height)+4)
  if window.width*window.height>30_000_000:raise ValueError('Native raster window exceeds bounded read')
  raw=src.read(1,window=window,boundless=True,masked=True,out_dtype='float32');data=raw.filled(np.nan)*src.scales[0]+src.offsets[0]
  target=np.full((size,size),np.nan,dtype='float32')
  reproject(data,target,src_transform=src.window_transform(window),src_crs=src.crs,src_nodata=np.nan,dst_transform=from_bounds(*bounds,size,size),dst_crs=GEOG,dst_nodata=np.nan,resampling=Resampling.bilinear,num_threads=1)
  return target,dict(source_pixel_size_m=[abs(src.transform.a),abs(src.transform.e)],scale=src.scales[0],offset=src.offsets[0],crs_wkt=src.crs.to_wkt(),read_window=[window.col_off,window.row_off,window.width,window.height])

def cached(folder):
 meta=folder/'manifest.json'
 if not meta.exists():return None
 m=json.loads(meta.read_text())
 for key in ['height','coverage','image']:
  p=folder/Path(m[key]['path']).name
  if not p.exists()or digest(p)!=m[key]['sha256']:return None
 meta.touch();return m

def trim(root,keep):
 folders=sorted((p for p in root.iterdir()if p.is_dir()),key=lambda p:(p/'manifest.json').stat().st_mtime if(p/'manifest.json').exists()else 0)
 sizes={p:sum(x.stat().st_size for x in p.iterdir()if x.is_file())for p in folders};total=sum(sizes.values())
 for folder in folders:
  if total<=MAX_CACHE_BYTES:break
  if folder==keep:continue
  for f in folder.iterdir():
   if f.is_file():f.unlink()
  folder.rmdir();total-=sizes[folder]

def acquire_patch(surface_root,patch_id):
 root=Path(surface_root);index=json.loads((root/'index.json').read_text());patch=next((p for p in index['patches']if p['id']==patch_id),None)
 if patch is None:raise KeyError('Unknown terrain window')
 folder=root/'terrain'/patch_id;result=cached(folder)
 def current(m):
  if not m or m.get('processing_version')!=2:return False
  src=index['terrain_sources'].get(m.get('source_item'),{})
  return m.get('source_asset_urls')=={k:src.get(k)for k in ['dtm_url','ortho_url']}
 if current(result):return result
 if not LOCK.acquire(blocking=False):raise SurfaceBusy('Another selected terrain window is loading')
 try:
  result=cached(folder)
  if current(result):return result
  lon,lat=patch['centre_lon_lat'];extent=patch['extent_m'];dx=extent/(R*math.cos(math.radians(lat)))*180/math.pi;dy=extent/R*180/math.pi
  bounds=[lon-dx/2,lat-dy/2,lon+dx/2,lat+dy/2];grid=513
  # Extended by half a grid cell so the output pixel centres are mesh vertices.
  hbounds=[bounds[0]-dx/1024,bounds[1]-dy/1024,bounds[2]+dx/1024,bounds[3]+dy/1024]
  errors=[]
  with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN='EMPTY_DIR',CPL_VSIL_CURL_ALLOWED_EXTENSIONS='.tif',GDAL_HTTP_TIMEOUT='35',GDAL_HTTP_MAX_RETRY='1',CPL_VSIL_CURL_CHUNK_SIZE='262144',CPL_VSIL_CURL_CACHE_SIZE='33554432'):
   for candidate in patch['candidates'][:4]:
    source=index['terrain_sources'][candidate]
    try:
     heights,hinfo=read_window(source['dtm_url'],hbounds,grid);valid=np.isfinite(heights)&(heights>-10000)&(heights<20000)
     if not valid[256,256]or valid.mean()<.65:raise ValueError('Insufficient measured DTM coverage at this window')
     pixels,iinfo=read_window(source['ortho_url'],bounds,2048);iv=np.isfinite(pixels);row=np.rint(np.linspace(0,2047,513)).astype(int);valid&=iv[np.ix_(row,row)]
     if not valid[256,256]or valid.mean()<.65:raise ValueError('Insufficient co-registered orthophoto coverage')
     low,high=np.percentile(pixels[iv],[.5,99.5]);grey=np.uint8(np.clip((np.nan_to_num(pixels,nan=low)-low)/max(1e-9,high-low),0,1)*255)
     folder.mkdir(parents=True,exist_ok=True);heights[~valid]=0;(folder/'height.f32').write_bytes(heights.astype('<f4').tobytes());(folder/'coverage.u8').write_bytes(valid.astype('u1').tobytes());Image.fromarray(grey).save(folder/'ortho.jpg',quality=94)
     prefix='surface/terrain/'+patch_id+'/';m=dict(format='starmaps.mars-detail.v1',processing_version=2,source_asset_urls={k:source[k]for k in ['dtm_url','ortho_url']},id=patch_id,mission=patch['mission'],bounds_lon_lat=bounds,centre_east_north_m=patch['centre_east_north_m'],extent_m=extent,grid_shape=[513,513],sample_spacing_m=2.,valid_fraction=float(valid.mean()),source_item=candidate,source_url=source['source_url'],source_spacing_m=source['source_spacing_m'],vertical_datum='Mars aeroid; source scale and offset applied',height=dict(path=prefix+'height.f32',sha256=digest(folder/'height.f32'),acquisition=hinfo),coverage=dict(path=prefix+'coverage.u8',sha256=digest(folder/'coverage.u8')),image=dict(path=prefix+'ortho.jpg',sha256=digest(folder/'ortho.jpg'),size=[2048,2048],sample_spacing_m=.5,colour='Monochrome red-band HiRISE orthophoto',display_range=[float(low),float(high)],acquisition=iinfo),acquired_unix=time.time(),limits=['A sampled orbital DTM, not rover stereo or wheel-scale rock geometry.','Invalid DTM/ortho samples are masked, never filled.','Rendering joins measured HiRISE to measured MOLA in the outer 96 m margin; this transition is not an accuracy claim.'])
     tmp=folder/'manifest.tmp';tmp.write_text(json.dumps(m,indent=2)+'\n');tmp.replace(folder/'manifest.json');trim(root/'terrain',folder);return m
    except Exception as e:errors.append(candidate+': '+str(e))
  raise ValueError('No verified HiRISE coverage for this window. '+'; '.join(errors))
 finally:LOCK.release()
