"""Fuse measured Navcam surfaces into a single, textured, coverage-masked DTM.

The measured collider requires all nine observed sub-samples per 5 cm cell.
A separate display mesh can reconstruct bracketed gaps no farther than 12 cm
from an observation. Overlaps become one surface rather than camera wedges.
The separate backdrop is a labelled photograph, never collision geometry.
"""
from concurrent.futures import ThreadPoolExecutor
import gzip
import hashlib
import json
import math
from pathlib import Path
import struct

import numpy as np
from PIL import Image
from rasterio.features import rasterize
from rasterio.transform import from_origin
import requests
from scipy.spatial.transform import Rotation
from scipy.ndimage import binary_closing, distance_transform_edt, gaussian_filter, maximum_filter, minimum_filter, median_filter

try:
    from . import mars_pds_stereo as pds
except ImportError:
    import mars_pds_stereo as pds

SIZE=2048
EXTENT=50.
STEP=EXTENT/SIZE


def camera_vectors(label):
    camera=pds.group(label,'GROUP','GEOMETRIC_CAMERA_MODEL')
    if pds.field(camera,'MODEL_TYPE')!='CAHV':raise ValueError('Linearized CAHV camera required')
    vectors=np.array([pds.numbers(camera,'MODEL_COMPONENT_'+str(i)) for i in [2,3,4]])
    frame=pds.field(camera,'REFERENCE_COORD_SYSTEM_NAME')
    if frame in ['ROVER_FRAME','ROVER_NAV_FRAME']:
        rover=pds.group(label,'GROUP','ROVER_COORDINATE_SYSTEM')
        q=pds.numbers(rover,'ORIGIN_ROTATION_QUATERNION')
        vectors=Rotation.from_quat([*q[1:],q[0]]).apply(vectors)
    elif frame!='SITE_FRAME':raise ValueError('Unknown camera coordinate frame')
    return vectors


def measured_triangles(label,xyz,rover_radius,radius=24.):
    stride=2
    p=pds.xyz_enu(label,xyz)[::stride,::stride]
    valid=np.isfinite(p).all(2)&(np.abs(xyz[:,::stride,::stride]).sum(0)>0)
    radial=np.linalg.norm(p[:,:,:2],axis=2)
    valid&=(radial<radius)&(radial>rover_radius)&(p[:,:,2]>-30)&(p[:,:,2]<-1)
    rows,cols=valid.shape;ids=np.arange(rows*cols).reshape(rows,cols)
    a,b,c,d=(x.ravel() for x in (ids[:-1,:-1],ids[1:,:-1],ids[:-1,1:],ids[1:,1:]))
    faces=np.r_[np.c_[a,b,c],np.c_[c,b,d]]
    faces=faces[valid.ravel()[faces].all(1)];points=p.reshape(-1,3)
    t=points[faces];n=np.cross(t[:,1]-t[:,0],t[:,2]-t[:,0]);edge=np.linalg.norm(t-np.roll(t,1,axis=1),axis=2).max(1)
    good=(abs(n[:,2])>np.linalg.norm(n,axis=1)*.08)&(edge<.6)&(abs(n[:,2])>1e-12)
    faces=faces[good];t=t[good]
    yy,xx=np.divmod(faces,cols);uv=np.stack([(xx*stride+.5)/xyz.shape[2],(yy*stride+.5)/xyz.shape[1]],axis=2)
    return t,uv,edge[good]


def raster_frame(tri,uv,edge,size=SIZE,extent=EXTENT):
    step=extent/size
    if not len(tri):return None
    lo=np.floor((tri[:,:,:2].min((0,1))+extent/2)/step).astype(int)
    hi=np.ceil((tri[:,:,:2].max((0,1))+extent/2)/step).astype(int)
    x0=max(0,lo[0]);x1=min(size,hi[0]+1);y0=max(0,size-hi[1]-1);y1=min(size,size-lo[1]+1)
    ids=rasterize((({'type':'Polygon','coordinates':[t[:,:2].tolist()]},i+1) for i,t in enumerate(tri)),out_shape=(y1-y0,x1-x0),transform=from_origin(-extent/2+x0*step,extent/2-y0*step,step,step),fill=0,dtype='int32')
    yy,xx=np.nonzero(ids);face=ids[yy,xx]-1;gx=xx+x0;gy=yy+y0
    q=np.c_[(gx+.5)*step-extent/2,extent/2-(gy+.5)*step];t=tri[face];a=t[:,0,:2];b=t[:,1,:2]-a;c=t[:,2,:2]-a;delta=q-a;den=b[:,0]*c[:,1]-b[:,1]*c[:,0]
    u=(delta[:,0]*c[:,1]-delta[:,1]*c[:,0])/den;v=(b[:,0]*delta[:,1]-b[:,1]*delta[:,0])/den
    height=t[:,0,2]+u*(t[:,1,2]-t[:,0,2])+v*(t[:,2,2]-t[:,0,2])
    tex=uv[face];tex=tex[:,0]+u[:,None]*(tex[:,1]-tex[:,0])+v[:,None]*(tex[:,2]-tex[:,0])
    central=np.sum((tex-.5)**2,axis=1)
    score=np.maximum(edge[face]**2,1e-5)*(1+central)
    return gy*size+gx,height.astype('f4'),tex,score.astype('f4')


def compose_measurements(heights,weight,scores,colours,raster,image):
    ids,z,uv,score=raster
    pix=image[np.clip((uv[:,1]*image.shape[0]).astype(int),0,image.shape[0]-1),np.clip((uv[:,0]*image.shape[1]).astype(int),0,image.shape[1]-1)]
    old=weight[ids]>0;gain=1.
    overlap=old&(abs(heights[ids]-z)<.12)&(pix>20)&(pix<235)&(colours[ids]>20)&(colours[ids]<235)
    if overlap.sum()>500:gain=float(np.clip(np.median(colours[ids[overlap]]/pix[overlap].astype(float)),.67,1.5))
    pix=np.clip(pix.astype(float)*gain,0,255).astype('u1')
    w=1/np.maximum(score,1e-5);same=old&(abs(heights[ids]-z)<.12)
    heights[ids[same]]=(heights[ids[same]]*weight[ids[same]]+z[same]*w[same])/(weight[ids[same]]+w[same])
    weight[ids[same]]+=w[same]
    # Distinct overlapping elevations represent occlusion: retain the observed
    # upper surface, rather than averaging a rock into the ground underneath.
    replace=(~old)|((~same)&(z>heights[ids]))
    heights[ids[replace]]=z[replace];weight[ids[replace]]=w[replace]
    best=(score<scores[ids])|replace
    colours[ids[best]]=pix[best];scores[ids[best]]=score[best]
    return gain


def fused_mesh(heights,mask,size=SIZE,extent=EXTENT):
    h=heights.reshape(size,size);m=mask.reshape(size,size)
    rows=len(range(0,size,2));cols=rows
    good=np.ones((rows-1,cols-1),bool)
    for y in range(3):
        for x in range(3):good&=m[y:y+2*(rows-1):2,x:x+2*(cols-1):2]
    yy,xx=np.nonzero(good);a=yy*cols+xx
    f=np.r_[np.c_[a,a+cols,a+1],np.c_[a+1,a+cols,a+cols+1]]
    used,inverse=np.unique(f,return_inverse=True);y,x=np.divmod(used,cols);step=extent/size
    p=np.c_[(x*2+.5)*step-extent/2,extent/2-(y*2+.5)*step,h[y*2,x*2]]
    uv=np.c_[(x*2+.5)/size,(y*2+.5)/size]
    vertices=np.c_[p,np.tile([0,0,1],(len(p),1)),uv,np.ones((len(p),4))].astype('<f4')
    faces=inverse.reshape(-1,3).astype('<u4')
    t=vertices[faces,:3];normal=np.cross(t[:,1]-t[:,0],t[:,2]-t[:,0])
    good=(np.linalg.norm(t-np.roll(t,1,axis=1),axis=2).max(1)<=.6)&(normal[:,2]>np.linalg.norm(normal,axis=1)*.02)
    faces=faces[good]
    used,inverse=np.unique(faces,return_inverse=True)
    return vertices[used],inverse.reshape(-1,3).astype('<u4')


def reconstructed_display(height,mask,rgb,size=SIZE,extent=EXTENT):
    """Interpolate only short, bracketed gaps on locally consistent terrain.

    Observed samples are never changed. This is a separate display surface;
    it never replaces the measured collider or the source observation mask.
    """
    h=height.reshape(size,size);m=mask.reshape(size,size);spacing=extent/size
    radius=max(1,int(.12/spacing));distance,indices=distance_transform_edt(~m,return_indices=True)
    closed=binary_closing(m,iterations=radius)
    high=maximum_filter(np.where(m,h,-np.inf),size=radius*2+1)
    low=minimum_filter(np.where(m,h,np.inf),size=radius*2+1)
    filled=(~m)&closed&(distance*spacing<=.12)&((high-low)<.2)
    weight=gaussian_filter(m.astype('f4'),1.8)
    estimate=gaussian_filter(np.where(m,h,0),1.8)/np.maximum(weight,1e-8)
    out=h.copy();out[filled]=estimate[filled]
    colour=rgb.copy();nearest=rgb[indices[0],indices[1]]
    # Existing camera texels are retained; only empty texture texels borrow
    # adjacent observed colour across these same sub-12-cm reconstructed gaps.
    empty=np.max(colour,axis=2)-np.min(colour,axis=2)>1
    colour[filled&empty]=nearest[filled&empty]
    return out.ravel(),(m|filled).ravel(),colour,int(filled.sum())*spacing**2


def write_mesh(folder,name,v,f):
    raw=b'MARSMSH1'+struct.pack('<II',len(v),len(f))+v.astype('<f4').tobytes()+f.astype('<u4').tobytes()
    encoded=gzip.compress(raw,compresslevel=5,mtime=0);(folder/name).write_bytes(encoded)
    return dict(path=name,encoding='gzip',sha256=hashlib.sha256(encoded).hexdigest(),decoded_size=len(raw),decoded_sha256=hashlib.sha256(raw).hexdigest())


def landscape_alpha(panorama):
    """Keep the photographed landscape; let the calculated sky show above it.

    This is only a display mask. It supplies neither heights nor visibility
    constraints to the stereo reconstruction or its measured collider.
    """
    height,width=panorama.shape[:2];luma=gaussian_filter(panorama[:,:,:3].mean(2).astype('f4'),(1,4))
    gradient=np.abs(np.gradient(luma,axis=0));valid=minimum_filter((panorama[:,:,3]>250).astype('u1'),size=(9,3))>0
    lo=int(height*(.5-15/180));hi=int(height*(.5+8/180));candidate=(gradient[lo:hi]>3)&valid[lo:hi]
    found=candidate.any(0);line=np.where(found,lo+candidate.argmax(0),height//2);line=median_filter(line,size=25,mode='wrap')
    yy=np.arange(height)[:,None];feather=np.clip((yy-line[None,:]+1)/3,0,1)
    out=panorama.copy();out[:,:,3]=(out[:,:,3]*feather).astype('u1');return out


def build(folder,entry):
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    pin_path=folder.parent.parent/'sources'/(entry['id']+'-pds-pins.json')
    if pin_path.exists():
        pins=json.loads(pin_path.read_text());old={a['url']:a for f in pins['frames'] for a in f.values()}
        for f in entry['frames']:
            for a in f.values():
                if a['url'] in old:a.update(size=old[a['url']]['size'],sha256=old[a['url']]['sha256'])
    height=np.zeros(SIZE*SIZE,'f4');weight=height.copy();scores=np.full(SIZE*SIZE,np.inf,'f4');colour=np.zeros(SIZE*SIZE,'u1')
    pano_size=(2048,1024);yy,xx=np.indices((pano_size[1],pano_size[0]));az=(xx+.5)/pano_size[0]*2*np.pi;el=np.pi/2-(yy+.5)/pano_size[1]*np.pi
    directions=np.stack([np.cos(az)*np.cos(el),np.sin(az)*np.cos(el),-np.sin(el)],axis=2).reshape(-1,3)
    pano=np.zeros((len(directions),4),'u1');pano_score=np.zeros(len(directions),'f4')
    sources=[];labels=[];total_faces=0;failures=[];levels=None
    def fetch(frame):
        return frame,pds.read_image(pds.download(frame['xyz'])),pds.read_image(pds.download(frame['image']))
    # Three in-flight pairs cap network concurrency and buffer memory, while
    # rasterization processes the previous result. No full-mission download.
    with ThreadPoolExecutor(max_workers=3)as pool:
        iterator=iter(entry['frames']);pending=[]
        for _ in range(3):
            f=next(iterator,None)
            if f:pending.append(pool.submit(fetch,f))
        while pending:
            job=pending.pop(0);nxt=next(iterator,None)
            if nxt:pending.append(pool.submit(fetch,nxt))
            try:frame,(label,xyz),(photo_label,photo)=job.result()
            except requests.HTTPError as exc:
                if exc.response.status_code in (404,410):failures.append(str(exc));continue
                raise
            host='MSL' if entry['mission']=='curiosity' else 'MER2' if entry['mission']=='spirit' else 'MER1'
            if pds.field(label,'INSTRUMENT_HOST_ID')!=host:raise ValueError('Wrong mission in XYZ source')
            for meta in [label,photo_label]:
                if [int(v) for v in pds.numbers(meta,'ROVER_MOTION_COUNTER')[:2]]!=entry['rmc_values'] or pds.field(meta,'GEOMETRY_PROJECTION_TYPE')!='LINEARIZED':raise ValueError('Unmatched station or image projection')
            if photo.shape[1:]!=xyz.shape[1:]:raise ValueError('Unmatched texture dimensions')
            tri,uv,edge=measured_triangles(label,xyz,1.9 if entry['mission']=='curiosity' else 1.3)
            total_faces+=len(tri);raster=raster_frame(tri,uv,edge)
            image=photo[0].astype(float)
            if pds.field(pds.group(photo_label,'OBJECT','IMAGE'),'SAMPLE_BITS')=='8':image=np.clip(image,0,255).astype('u1');tone='original 8-bit values; no second gamma curve'
            else:
                if levels is None:levels=np.percentile(image[np.isfinite(image)&(image>0)],[.5,99.5])
                image=(np.clip((image-levels[0])/max(1e-10,levels[1]-levels[0]),0,1)**(1/1.8)*255).astype('u1');tone='shared linear display stretch, gamma 1.8'
            gain=compose_measurements(height,weight,scores,colour,raster,image) if raster else 1.
            try:
                vectors=camera_vectors(label);project=directions@vectors.T;axis=project[:,0];px=project[:,1]/np.maximum(axis,1e-10);py=project[:,2]/np.maximum(axis,1e-10)
                good=(axis>0)&(px>=0)&(py>=0)&(px<image.shape[1])&(py<image.shape[0])&(axis>pano_score)
                pano[good,:3]=np.clip(image[py[good].astype(int),px[good].astype(int),None]*gain,0,255).astype('u1');pano[good,3]=255;pano_score[good]=axis[good]
            except ValueError:pass  # No guessed orientation for an unknown camera.
            sources.append(frame);labels.append(dict(product_id=pds.field(label,'PRODUCT_ID'),rmc=entry['rmc_values'],source_pixel_stride=2,display=tone,exposure_gain=gain))
            print(entry['id'],len(sources),'frames fused;',int(np.count_nonzero(weight)),'observed samples',flush=True)
    mask=weight>0;area=float(mask.sum()*STEP**2)
    if area<20:raise ValueError(f'Insufficient measured stereo ground: {area:.1f} square metres')
    v,f=fused_mesh(height,mask)
    if len(v)>1_500_000 or len(f)>2_000_000 or len(f)<1000:raise ValueError('Fused geometry outside budget')
    mesh=write_mesh(folder,'terrain.mesh.gz',v,f)
    rgb=np.repeat(colour.reshape(SIZE,SIZE,1),3,axis=2);rgb[~mask.reshape(SIZE,SIZE)]=[28,30,31]
    visual_h,visual_mask,rgb,reconstructed_area=reconstructed_display(height,mask,rgb)
    rv,rf=fused_mesh(visual_h,visual_mask)
    render_mesh=write_mesh(folder,'terrain-render.mesh.gz',rv,rf)
    Image.fromarray(rgb).save(folder/'surface.jpg',quality=97,subsampling=0)
    Image.fromarray(landscape_alpha(pano.reshape(pano_size[1],pano_size[0],4))).save(folder/'context.webp',quality=94)
    # Legacy 10 cm arrays describe coverage only; actual contact uses the mesh.
    yy,xx=np.indices((500,500));ix=np.clip(((xx+.5)/500*SIZE).astype(int),0,SIZE-1);iy=np.clip(((yy+.5)/500*SIZE).astype(int),0,SIZE-1)
    h=height.reshape(SIZE,SIZE)[iy,ix];coverage=mask.reshape(SIZE,SIZE)[iy,ix]
    (folder/'height.f32').write_bytes(h.astype('<f4').tobytes());(folder/'coverage.u8').write_bytes(coverage.astype('u1').tobytes())
    Image.fromarray(rgb).resize((500,500)).save(folder/'ortho.jpg',quality=95)
    def asset(name,**kw):return dict(path=name,sha256=hashlib.sha256((folder/name).read_bytes()).hexdigest(),**kw)
    m=dict(format='starmaps.mars-driving.v1',mission=entry['mission'],title=entry['id']+' · fused Navcam stereo',extent_m=[50,50],grid_shape=[500,500],sample_spacing_m=.1,origin_lon_lat_deg=entry['lon_lat'],source_sphere_radius_m=3396190,source_radius_m=24,source_item=entry['id'],source_url=entry['source_url'],credit='NASA/JPL-Caltech · original PDS Navcam XYZ and linearized images',local_frame='ENU metres; labelled rover origin shifted vertically by -3 m',route={'points':[]},corridor_site=True,mesh=mesh,render_mesh=render_mesh,height=asset('height.f32'),coverage=asset('coverage.u8'),texture=asset('ortho.jpg'),surface=asset('surface.jpg'),sky=asset('context.webp'),backdrop=asset('context.webp'),provenance=dict(revision=pds.REVISION,frames=sources,labels=labels,source_pixel_stride=2,source_triangles=total_faces,render_triangles=len(rf),measured_sample_spacing_m=STEP,render_spacing_m=STEP*2,collision_surface_m2=area,collision_coverage_fraction=float(mask.mean()),height_range_m=[float(height[mask].min()),float(height[mask].max())],reconstructed_display_area_m2=reconstructed_area,display_gap_limit_m=.12,fusion='Measured upper surface, confidence-weighted agreement within 12 cm. Observed collider cells require all nine observed sub-samples. Separate display mesh reconstructs only short locally bracketed gaps; overlap is fused, not layered.',missing_source_products=failures),limits=['Metric Navcam stereo resampled at 2.44 cm; display grid 4.88 cm. Source sampling limits still apply.','Monochrome source photographs. Eight-bit pixels retain their original curve; higher-bit images share a display stretch. Overlap exposure matching is recorded.','Measured collision surface remains masked. A separate display surface reconstructs only bracketed gaps within 12 cm of measurements and with less than 20 cm local relief. Larger holes stay open.','Approximate RMC translation and display height registration, not a mission-certified navigation model.','Photographic distant scenery is a fixed capture-site panorama, with no translational parallax and no driveable geometry. Missing photographic directions stay transparent.','Rover footprint/attitude is illustrative; free-drive suspension remains in the Perseverance lab.'])
    pin_path.parent.mkdir(exist_ok=True);temp=pin_path.with_suffix('.tmp');temp.write_text(json.dumps(dict(id=entry['id'],frames=sources),indent=2)+'\n');temp.replace(pin_path)
    return m
