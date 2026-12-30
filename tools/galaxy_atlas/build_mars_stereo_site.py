#!/usr/bin/env python3
"""Bounded, provenance-pinned Mastcam-Z stereo site; preserve the source mesh/UVs.
No procedural relief, no extrapolated collision surface outside source triangles.
"""
import hashlib,json,struct
from pathlib import Path
import numpy as np
import requests,trimesh
from PIL import Image
from rasterio.features import rasterize
from rasterio.transform import from_origin
try:
 from .mars_terrain_cleanup import ground_faces,refine
except ImportError:
 from mars_terrain_cleanup import ground_faces,refine

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'datasets/mars_demo/stereo'
REV='011cedb11e876d5f9019da0b55637f32727eee16'
STATION='Sol0011_S003D0000_Z34'
BASE=f'https://huggingface.co/datasets/ctate7163/rpp-rpv/resolve/{REV}/{STATION}/'

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def acquire(name,section='record'):
 p=OUT/'sources'/name;p.parent.mkdir(parents=True,exist_ok=True)
 if not p.exists():
  r=requests.get(BASE+section+'/'+name,timeout=120);r.raise_for_status();p.write_bytes(r.content)
 return p

def build(out=OUT,station_id=STATION,origin_lon_lat=None,acquire_asset=None,include_reference=True):
 OUT=Path(out);OUT.mkdir(parents=True,exist_ok=True)
 STATION=station_id
 BASE=f'https://huggingface.co/datasets/ctate7163/rpp-rpv/resolve/{REV}/{STATION}/'
 acquire=acquire_asset or globals()['acquire']
 source=acquire(STATION+'_station_mesh.glb','viewer')
 station=json.loads(acquire('station.json').read_text());ods=json.loads(acquire('ods.json').read_text());acquire('tone_levels.json')
 scene=trimesh.load(source,force='scene',process=False)
 m=scene.geometry['terrain'] # explicitly exclude photographed/meshed original rover
 # RPP glTF is (east,up,south), metres relative to mast pivot. ENU remains local.
 p=np.asarray(m.vertices)[:,[0,2,1]]*np.array([1,-1,1]);f=np.asarray(m.faces)
 n=np.asarray(m.vertex_normals)[:,[0,2,1]]*np.array([1,-1,1])
 uv=np.c_[m.visual.uv[:,0],1-m.visual.uv[:,1]]
 v=np.c_[p,n,uv,np.ones((len(p),4))].astype('<f4')
 good=ground_faces(v,f)
 def write_mesh(name,vertices,faces):
  (OUT/name).write_bytes(b'MARSMSH1'+struct.pack('<II',len(vertices),len(faces))+vertices.astype('<f4').tobytes()+faces.astype('<u4').tobytes())
 write_mesh('terrain.mesh',v,f[good])
 rv,rf=refine(v,f[good]);write_mesh('terrain-render.mesh',rv,rf)
 # The embedded skin is the author's standard RGB camera mosaic, not DCS or an
 # enhanced-local product. Preserve it exactly; do not recolour Mars orange.
 m.visual.material.baseColorTexture.convert('RGB').save(OUT/'surface.jpg',quality=96,subsampling=0)
 size=500;step=.1;extent=50.
 tri=p[f];cross=np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0]);area=np.abs(cross[:,2]);slope=cross[:,2]/np.maximum(np.linalg.norm(cross,axis=1),1e-12)
 edges=np.max(np.linalg.norm(tri-np.roll(tri,1,axis=1),axis=2),axis=1)
 good=ground_faces(v,f)
 # Rasterize triangle IDs, then evaluate the SAME triangle plane at each cell
 # centre. Bilinear queries require all four measured cells; holes stay holes.
 ids=rasterize((( {'type':'Polygon','coordinates':[t[:,:2].tolist()]},int(i)+1) for i,t in enumerate(tri) if good[i]),out_shape=(size,size),transform=from_origin(-25,25,step,step),fill=0,dtype='int32')
 yy,xx=np.indices(ids.shape);q=np.c_[(xx.ravel()+.5)*step-25,25-(yy.ravel()+.5)*step]
 t=tri[np.maximum(ids.ravel()-1,0)];a=t[:,0,:2];b=t[:,1,:2]-a;c=t[:,2,:2]-a;d=q-a;den=b[:,0]*c[:,1]-b[:,1]*c[:,0];den=np.where(abs(den)>1e-12,den,1)
 u=(d[:,0]*c[:,1]-d[:,1]*c[:,0])/den;w=(b[:,0]*d[:,1]-b[:,1]*d[:,0])/den
 heights=(t[:,0,2]+u*(t[:,1,2]-t[:,0,2])+w*(t[:,2,2]-t[:,0,2])).reshape(size,size)
 mask=ids>0;heights[~mask]=0
 (OUT/'height.f32').write_bytes(heights.astype('<f4').tobytes());(OUT/'coverage.u8').write_bytes(mask.astype('u1').tobytes())
 # Map uses source UVs interpolated on the collision triangles, not a spherical
 # panorama projection. Unknown ground is dark and cannot be driven on.
 uvtri=uv[f[np.maximum(ids.ravel()-1,0)]];uvq=uvtri[:,0]+u[:,None]*(uvtri[:,1]-uvtri[:,0])+w[:,None]*(uvtri[:,2]-uvtri[:,0]);im=np.array(Image.open(OUT/'surface.jpg'));h,wd=im.shape[:2];tex=im[np.clip((uvq[:,1]*h).astype(int),0,h-1),np.clip((uvq[:,0]*wd).astype(int),0,wd-1)].reshape(size,size,3);tex[~mask]=[28,30,31];Image.fromarray(tex).save(OUT/'ortho.jpg',quality=95)
 route=[dict(east_m=8.,north_m=5.,sol=11),dict(east_m=8.,north_m=6.,sol=11)]
 asset=lambda name,**kw:dict(path=name,sha256=sha(OUT/name),**kw)
 meta=dict(format='starmaps.mars-driving.v1',title='Octavia E. Butler · Mastcam-Z stereo site',extent_m=[50,50],grid_shape=[size,size],sample_spacing_m=step,origin_lon_lat_deg=[77.45088573,18.44462715],source_sphere_radius_m=3396190,height=asset('height.f32'),coverage=asset('coverage.u8'),texture=asset('ortho.jpg',kind='source_rgb_camera_mosaic',source_url='https://huggingface.co/datasets/ctate7163/rpp-rpv'),surface=asset('surface.jpg'),mesh=asset('terrain.mesh'),local_frame='east/north/up in metres, origin at fitted Mastcam-Z pivot; heights relative to pivot, not aeroid',route=dict(points=route,source_url='https://huggingface.co/datasets/ctate7163/rpp-rpv',note='Free exploration start positions, not a recorded mission traverse.'),source_url='https://huggingface.co/datasets/ctate7163/rpp-rpv',source_item=STATION,credit='Images NASA/JPL-Caltech/ASU/MSSS; reconstruction Christian Tate / RPP (CC BY 4.0)',limits=['50 m site envelope; source stereo mesh radius 20 m. Unknown ground is excluded from wheel contact and driving.','Independent stereo/photogrammetric reconstruction, not a mission-certified engineering terrain model; occlusions and reconstruction artefacts remain.','RGB mosaic from calibrated Mastcam-Z RAD products, with the source white balance, tone and exposure. Approximate natural appearance, not an absolute human-eye colour measurement; no decorrelation or false-colour stretch.','Some source texture texels are filled by the upstream reconstruction. Runtime contact uses exact upper-facing stereo triangles, rejecting downward-facing closure faces and edges over 0.6 m. The 10 cm grid is a coverage map, not the wheel collider.','Landing-site geographic coordinates are contextual only; mesh uses its own local frame and is not registered to the regional orbital DTM.','Kinematic rocker-bogie contact and Ackermann steering; no validated soil deformation, slip, dynamic rollover or mission navigation.'],provenance=dict(revision=REV,source_url=BASE+'viewer/'+source.name,source_sha256=sha(source),source_triangles=len(f),source_vertices=len(v),frame_count=station['n_images'],source_images=station['images'],station=station,photometry=ods.get('linear16'),source_texture=ods['station_mesh'],collision_coverage_fraction=float(mask.mean()),collision_surface_m2=float(mask.sum()*step**2),height_range_m=[float(heights[mask].min()),float(heights[mask].max())]))
 sky_source=acquire(STATION+'_360_3DTD.jpg','viewer')
 im=Image.open(sky_source);im=im.crop((0,0,im.width,im.height//2));im.thumbnail((4096,2048));im.save(OUT/'sky.jpg',quality=95)
 natural_url='https://mcz-images.sese.asu.edu/Mastcam-Z_360_Butler_Landing_1_Sols03-11_L0_natural_vertical_50m.jpg'
 natural=OUT/'sources/natural-vertical-50m.jpg'
 if include_reference and not natural.exists():
  response=requests.get(natural_url,timeout=90);response.raise_for_status();natural.write_bytes(response.content)
 if include_reference:
  im=Image.open(natural);im.thumbnail((2048,2048));im.save(OUT/'natural-reference.jpg',quality=95)
 meta['render_mesh']=asset('terrain-render.mesh')
 meta['terrain_cleanup']=dict(source_faces=len(f),retained_faces=int(good.sum()),removed_faces=int((~good).sum()),render_faces=len(rf),render_vertices=len(rv),max_render_edge_m=.12,method='Upward upper-ground faces only: normal.z > 0.02 of normal length, edges <= 0.6 m, all vertices below -1 m in the fitted mast-pivot frame. Rejects downward closures, vertical curtains and elevated reconstruction debris. Render-only conforming edge subdivision preserves source triangle planes and UV interpolation; no gap filling.')
 meta['limits'][-1]='Kinematic rover and illustrative soil traction/deformation. Simulated ruts are separate from the measured base; no calibrated soil strength, validated vehicle dynamics or mission navigation.'
 meta['sky']=asset('sky.jpg',source_url=BASE+'viewer/'+STATION+'_360_3DTD.jpg',source_sha256=sha(sky_source),note='Photographic background only, fixed to capture-site directions; no driveable geometry.')
 if include_reference:meta['natural_reference']=asset('natural-reference.jpg',source_url=natural_url,source_sha256=sha(natural),credit='NASA/JPL-Caltech/ASU/MSSS',note='Official natural-colour vertical projection, sols 3 & 11. Reference only, not a stereo height map.')
 meta['rock_drive_demo']={'start_east_north_m': [4.962486, -13.45], 'heading_rad': 0, 'length_m': 5.5, 'rock_east_north_m': [4.25, -10.45], 'rock_local_relief_m': 0.34220171, 'best_rear_wheel_position_m': 4.7, 'camera_yaw_rad': 1.35, 'note': 'Hypothetical straight simulation route over a real feature in the upper stereo mesh; not a recorded mission traverse. No procedural rock or exaggerated relief.'}
 if origin_lon_lat is not None:
  meta['origin_lon_lat_deg']=origin_lon_lat
  meta['title']=STATION+' · rover stereo terrain'
  meta.pop('rock_drive_demo',None)
  # Choose a well-supported start, away from the original rover's masked hole.
  from scipy.ndimage import distance_transform_edt
  clearance=distance_transform_edt(mask)*step
  candidates=np.argwhere(clearance>2.3)
  if not len(candidates):raise ValueError('No sufficiently supported rover start in this reconstruction')
  j,i=min(candidates,key=lambda q:((q[1]+.5)*step-25)**2+(25-(q[0]+.5)*step+8)**2)
  meta['route']['points']=[dict(east_m=float((i+.5)*step-25),north_m=float(25-(j+.5)*step),sol=int(station['sols'][0]))]
  meta['corridor_site']=True
  meta['limits'][0]=f"50 m local coordinate envelope; source stereo mesh radius {ods['station_mesh']['radius_m']} m. Unknown ground is excluded from wheel contact and driving."
  meta['limits'][2]='Source RGB rover-camera mosaic, retaining the upstream white balance, tone and exposure; no decorrelation or false-colour stretch. Appearance and filled source texels are not absolute colour measurements.'
  meta['limits'][4]='Geographic position is associated by exact NASA site/drive (RMC). This local mesh is NOT co-registered to adjacent reconstructions or the orbital DTM; transfers across gaps are explicit.'
 (OUT/'manifest.json').write_text(json.dumps(meta,indent=2)+'\n')
 return meta
if __name__=='__main__':build()
