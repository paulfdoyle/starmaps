"""Image-constrained emissive galaxy meshes; depth is explicitly illustrative.

RGBA retains source colour/structure while an isophotal mask removes sky. The
registered image is lifted into an approximately inclined disc / spheroid, with
three translucent depth shells. No unseen stars or dynamical evolution are fit.
"""
import hashlib
import gzip
import json
import math
import struct
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

from catalogue import now, sha256, storage_guard

VERSION='image-mesh-v2'
MAGIC=b'GMSH2\0\0\0'
# Pointings, FOV and north orientation from the individual publisher pages.
OUTREACH_WCS={
    'heic1502b':dict(centre_ra_deg=10.75225,centre_dec_deg=41.2608694444,
                     fov_width_deg=362/60,fov_height_deg=234.12/60,north_left_deg=1.9),
    'eso1914a':dict(centre_ra_deg=81.2940833333,centre_dec_deg=-70.0729861111,
                    fov_width_deg=461.90/60,fov_height_deg=515.88/60,north_left_deg=-2.4),
    'eso1714a':dict(centre_ra_deg=13.7631666667,centre_dec_deg=-72.9640472222,
                    fov_width_deg=354.37/60,fov_height_deg=313.48/60,north_left_deg=1.2),
}


def basis(ra,dec):
    a,d=np.radians([ra,dec])
    return (np.array([math.cos(d)*math.cos(a),math.cos(d)*math.sin(a),math.sin(d)]),
            np.array([-math.sin(a),math.cos(a),0.]),
            np.array([-math.sin(d)*math.cos(a),-math.sin(d)*math.sin(a),math.cos(d)]))


def registration(g,photo):
    if photo.get('id') in OUTREACH_WCS:
        return {**OUTREACH_WCS[photo['id']], 'source':photo['source_page'],
                'precision':'Approximate TAN registration from publisher pointing/FOV/orientation metadata.'}
    return dict(centre_ra_deg=photo.get('centre_ra_deg',g['ra_deg']),
                centre_dec_deg=photo.get('centre_dec_deg',g['dec_deg']),
                fov_width_deg=photo.get('fov_width_deg') or g['fov_deg'],
                fov_height_deg=photo.get('fov_height_deg') or g['fov_deg'],
                north_left_deg=photo.get('north_left_deg',0.),source=photo.get('url',g['image_url']),
                precision=photo.get('registration_precision','Coordinate-centred TAN cutout registration; north up, east left.'))


def sky_offsets(g,wcs,u,v):
    """Image UV -> tangent offsets in units of catalogue D25 semi-major radius."""
    centre,east,north=basis(wcs['centre_ra_deg'],wcs['centre_dec_deg'])
    line,ge,gn=basis(g['ra_deg'],g['dec_deg'])
    sx=2*math.tan(math.radians(wcs['fov_width_deg'])/2)
    sy=2*math.tan(math.radians(wcs['fov_height_deg'])/2)
    angle=math.radians(wcs['north_left_deg'])
    e=-(u-.5)*sx*math.cos(angle)+(v-.5)*sy*math.sin(angle)
    n=-(u-.5)*sx*math.sin(angle)-(v-.5)*sy*math.cos(angle)
    rays=centre+e[...,None]*east+n[...,None]*north
    radius=g['physical_diameter_kpc']/2000.
    factor=g['distance_mpc']/radius
    denominator=rays@line
    return (rays@ge)/denominator*factor,(rays@gn)/denominator*factor


def write_grid(g,wcs,alpha,smoothed,segments,data,path):
    size=segments+1
    v,u=np.meshgrid(np.linspace(0,1,size),np.linspace(0,1,size),indexing='ij')
    e,n=sky_offsets(g,wcs,u,v)
    native=json.loads(g['native_json'])
    pa=math.radians(float(native.get('PA') or 0))
    q=max(.08,min(1.,float(native.get('R2') or native['R1'])/float(native['R1'])))
    supplied=native.get('INCL')
    inc=float(supplied) if supplied not in (None,'','-') else math.degrees(math.acos(q))
    adopted=min(86.,max(0.,inc))
    b=e*math.cos(pa)-n*math.sin(pa)
    major=e*math.sin(pa)+n*math.cos(pa)
    radius2=major**2+(b/q)**2
    depth=np.clip(b*math.tan(math.radians(adopted)),-2.,2.)
    if g['morphology'] in ('Elliptical','Unknown'):depth=np.zeros_like(depth)
    line,east,north=basis(g['ra_deg'],g['dec_deg'])
    position=e[...,None]*east+n[...,None]*north+depth[...,None]*line
    sampled=np.asarray(Image.fromarray(smoothed).resize((size,size),Image.Resampling.BILINEAR),dtype=float)/255
    support=np.asarray(Image.fromarray(alpha).resize((size,size),Image.Resampling.BILINEAR),dtype=float)/255
    if g['morphology']=='Elliptical':
        thickness=.55*np.sqrt(np.maximum(0,1-radius2/1.5))
    elif g['morphology']=='Irregular':
        thickness=.10+.12*sampled
    else:
        bulge=.20*np.exp(-radius2/.12)*(sampled**.5)
        thickness=.024/max(math.cos(math.radians(adopted)),.15)+bulge
    thickness=np.minimum(.45,thickness)*support
    bound=float(max(np.abs(position).max(),thickness.max())+.001)
    packed=np.zeros((size,size,4),dtype='<i2')
    packed[:,:,:3]=np.round(np.clip(position/bound,-1,1)*32767).astype('<i2')
    packed[:,:,3]=np.round(np.clip(thickness/bound,0,1)*32767).astype('<i2')
    header=MAGIC+struct.pack('<IIf',segments,size*size,bound)
    path.write_bytes(gzip.compress(header+packed.tobytes(),compresslevel=6,mtime=0))
    decoded=packed[:,:,:3].astype(float)/32767*struct.unpack('<f',struct.pack('<f',bound))[0]
    residual=(decoded-position)
    sky_error=np.sqrt((residual@east)**2+(residual@north)**2)
    pixels_per_unit=alpha.shape[1]/(2*math.tan(math.radians(wcs['fov_width_deg'])/2)*g['distance_mpc']/(g['physical_diameter_kpc']/2000))
    return dict(path=str(path.relative_to(data)),sha256=sha256(path),segments=segments,vertices=size*size,
                max_projected_quantization_error_pixels=float(sky_error.max()*pixels_per_unit),
                adopted_inclination_deg=adopted)


def bake(g,photo,data):
    data=Path(data)
    source=data/photo['path']
    if sha256(source)!=photo['sha256']:raise ValueError('Model source checksum mismatch')
    wcs=registration(g,photo)
    fingerprint=hashlib.sha256(json.dumps(dict(version=VERSION,registration=wcs,coordinates=[g['ra_deg'],g['dec_deg'],g['distance_mpc'],g['physical_diameter_kpc']],morphology=g['morphology'],native=g['native_json']),sort_keys=True).encode()).hexdigest()
    prefix=f"pgc-{g['pgc']}-{photo['sha256'][:12]}-{VERSION}-{fingerprint[:10]}"
    folder=data/'models';folder.mkdir(exist_ok=True)
    sidecar=folder/(prefix+'.json')
    if sidecar.exists():
        saved=json.loads(sidecar.read_text())
        if saved.get('input_fingerprint')==fingerprint and all((data/saved[k]['path']).is_file() and sha256(data/saved[k]['path'])==saved[k]['sha256'] for k in ('texture','preview','detail')):
            return saved
    storage_guard(data,6*1024**2)
    wcs=registration(g,photo)
    with Image.open(source) as image:
        image=image.convert('RGB')
        image.thumbnail((1024,1024),Image.Resampling.LANCZOS)
        rgb=np.asarray(image).copy()
    height,width=rgb.shape[:2]
    v,u=np.meshgrid((np.arange(height)+.5)/height,(np.arange(width)+.5)/width,indexing='ij')
    e,n=sky_offsets(g,wcs,u,v)
    native=json.loads(g['native_json']);pa=math.radians(float(native.get('PA') or 0))
    q=max(.08,min(1.,float(native.get('R2') or native['R1'])/float(native['R1'])))
    radius=np.sqrt((e*math.sin(pa)+n*math.cos(pa))**2+((e*math.cos(pa)-n*math.sin(pa))/q)**2)
    lum=np.asarray(Image.fromarray(rgb).convert('L'),dtype=float)/255
    smooth=np.asarray(Image.fromarray((lum*255).astype('uint8')).filter(ImageFilter.GaussianBlur(max(1,width/256))),dtype=float)/255
    border=(u<.07)|(u>.93)|(v<.07)|(v>.93)
    background=float(np.quantile(smooth[border],.20))
    noise=float(np.quantile(np.abs(lum[border]-smooth[border]),.5))
    signal=np.maximum(0,smooth-background-max(.008,noise*1.5))
    alpha=np.clip(signal/.055,0,1)
    alpha*=np.clip((1.35-radius)/.22,0,1)
    edge=np.minimum.reduce([u,1-u,v,1-v])
    alpha*=np.clip(edge/.045,0,1)
    # Suppress compact high-contrast foreground peaks only outside the central
    # galaxy. This is display masking, not a membership/star catalogue.
    compact=(lum>smooth*3+.12)&(radius>.20)
    alpha[compact]*=.25
    alpha8=(alpha*255).astype('uint8')
    texture=folder/(prefix+'-alpha.png')
    Image.fromarray(alpha8).save(texture,optimize=True)
    smoothed=(smooth*255).astype('uint8')
    preview=write_grid(g,wcs,alpha8,smoothed,16,data,folder/(prefix+'-preview.gmesh'))
    detail=write_grid(g,wcs,alpha8,smoothed,96,data,folder/(prefix+'-detail.gmesh'))
    result=dict(version=2,method=VERSION,created_at=now(),source_observation_id=photo['id'],
                source_image_sha256=photo['sha256'],input_fingerprint=fingerprint,source_path=photo['path'],registration=wcs,
                texture=dict(path=str(texture.relative_to(data)),sha256=sha256(texture),width=width,height=height,
                             format='alpha-mask-png',rgb_path=photo['path'],rgb_sha256=photo['sha256']),
                preview=preview,detail=detail,layers=3,credit=photo['credit'],license_url=photo['license_url'],
                license_label=photo.get('license_label','CC BY 4.0'),
                processing='Unchanged source RGB plus a separate sky/isophotal alpha mask and conservative compact-peak suppression for the model only. Original observed images are unchanged.',
                assumptions='Approximate catalogue-guided deprojection; bounded line-of-sight depth and three emissive shells. Bulge/thickness/unseen sides are illustrative, not measured 3D structure or N-body dynamics.',
                background_level=background,mask_fraction=float((alpha>.02).mean()),compact_peak_pixels=int(compact.sum()))
    sidecar.write_text(json.dumps(result,indent=2)+'\n')
    return result


def decode_grid(path):
    raw=Path(path).read_bytes()
    if len(raw)>2*1024**2:raise ValueError('Grid compressed size exceeds cap')
    import io
    with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
        decoded=stream.read(20+129*129*8+1)
    if len(decoded)<20 or decoded[:8]!=MAGIC:raise ValueError('Invalid grid header')
    segments,count,bound=struct.unpack('<IIf',decoded[8:20])
    if not 4<=segments<=128 or count!=(segments+1)**2 or not math.isfinite(bound) or not 0<bound<128 or len(decoded)!=20+count*8:
        raise ValueError('Invalid grid dimensions/extent/payload')
    values=np.frombuffer(decoded,dtype='<i2',offset=20).reshape(count,4).astype(float)/32767*bound
    if np.any(values[:,3]<0) or np.any(values[:,3]>2):raise ValueError('Invalid grid thickness')
    return segments,values


def verify_model(g,model,data):
    data=Path(data).resolve()
    if model['method']!=VERSION or model['version']!=2 or model['layers']!=3:raise ValueError('Unsupported image model')
    if not model['credit'] or not model['license_url']:raise ValueError('Missing model attribution')
    if not any(p['sha256']==model['source_image_sha256'] and p['path']==model['texture']['rgb_path'] for p in g['details']['observations']):
        raise ValueError('Model source is not an attributed observation')
    for key in ('texture','preview','detail'):
        asset=model[key];relative=Path(asset['path']);path=(data/relative).resolve()
        if '..' in relative.parts or relative.parts[0]!='models' or not path.is_relative_to((data/'models').resolve()) or not path.is_file() or sha256(path)!=asset['sha256']:
            raise ValueError('Model asset path/checksum mismatch')
        if key=='texture':
            with Image.open(path) as mask:
                if mask.format!='PNG' or mask.mode!='L' or mask.size!=(asset['width'],asset['height']) or max(mask.size)>1024:
                    raise ValueError('Invalid alpha mask')
                mask.load()
        else:
            segments,values=decode_grid(path)
            if segments!=asset['segments'] or len(values)!=asset['vertices']:raise ValueError('Grid metadata mismatch')
    source=(data/model['texture']['rgb_path']).resolve()
    if not source.is_relative_to((data/'images').resolve()) or sha256(source)!=model['source_image_sha256'] or model['texture']['rgb_sha256']!=model['source_image_sha256']:
        raise ValueError('Model source checksum/path mismatch')
    return True
