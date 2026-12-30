#!/usr/bin/env python3
"""Bounded full-sampling DTM/ortho and registered published HiRISE three-band colour."""
import hashlib
import json
import math
from pathlib import Path
import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.windows import from_bounds
from PIL import Image
from scipy.ndimage import gaussian_filter
from scipy.signal import fftconvolve
import requests
from mars_registration import register, warp_colour

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'datasets/mars_demo'
SRC = OUT / 'sources'
COLOUR_ID = 'ESP_068426_1985_COLOR'
RGB_URL = f'https://astrogeo-ard.s3-us-west-2.amazonaws.com/mars/mro/hirise/uncontrolled/{COLOUR_ID}/{COLOUR_ID}.tif'


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def crop(url, target, bounds, shape, bands=None):
    if not target.exists():
        print('Reading bounded window', target.name, flush=True)
        with rasterio.open(url) as source:
            data = source.read(bands, window=from_bounds(*bounds, transform=source.transform),
                               out_shape=shape, masked=True, resampling=Resampling.bilinear)
            missing=np.ma.getmaskarray(data)
            if missing.any():
                if 'dtm' in target.name or missing.sum()>32:
                    raise ValueError('The selected patch lacks measured source coverage')
                from scipy.ndimage import distance_transform_edt
                Image.fromarray(np.uint8(missing.any(axis=0))*255).save(target.with_suffix('.missing.png'))
                for band in range(len(data)):
                    nearest=distance_transform_edt(missing[band],return_distances=False,return_indices=True)
                    data[band][missing[band]]=data[band][tuple(nearest[:,missing[band]])]
                data=np.ma.array(data.data,mask=False)
            with rasterio.open(target, 'w', driver='GTiff', width=shape[-1], height=shape[-2],
                               count=shape[0], dtype=data.dtype, crs=source.crs,
                               transform=rasterio.transform.from_bounds(*bounds, shape[-1], shape[-2]),
                               compress='deflate') as dest:
                dest.write(data.filled(0))
                dest.scales = source.scales[:shape[0]]
                dest.offsets = source.offsets[:shape[0]]
    with rasterio.open(target) as source:
        return source.read().astype(float), source.scales, source.offsets


def build():
    m = json.loads((OUT / 'manifest.json').read_text())
    bounds = m['source_assets']['dtm']['projected_bounds_m']
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN='EMPTY_DIR', GDAL_HTTP_TIMEOUT='25',
                      GDAL_HTTP_MAX_RETRY='4', GDAL_HTTP_RETRY_DELAY='1', CPL_VSIL_CURL_CHUNK_SIZE='1048576', CPL_VSIL_CURL_CACHE_SIZE='33554432', CPL_VSIL_CURL_ALLOWED_EXTENSIONS='.tif,.JP2'):
        hpath = SRC / 'dtm-769-crop.tif'
        d, scales, offsets = crop(m['source_assets']['dtm']['url'], hpath, bounds, (1, 769, 769), [1])
        heights = d[0] * scales[0] + offsets[0]
        opath = SRC / 'ortho-3072-crop.tif'
        d, scales, offsets = crop(m['source_assets']['ortho_2']['url'], opath, bounds, (1, 3072, 3072), [1])
        ortho = d[0] * scales[0] + offsets[0]
        low, high = np.percentile(ortho, [.5, 99.5])
        # Preserve source luminance contrast; sharper texture never invents relief.
        grey = np.clip((ortho - low) / (high - low), 0, 1)
        lon, lat = m['origin_lon_lat_deg']
        cosine=math.cos(math.radians(lat))
        cbounds=[bounds[0]-32/cosine,bounds[1]-32,bounds[2]+32/cosine,bounds[3]+32]
        colourpath=SRC / (COLOUR_ID+'-crop.tif')
        colour, colour_scales, colour_offsets=crop(RGB_URL,colourpath,cbounds,(3,1664,1664),[1,2,3])
        item_url=f'https://stac.astrogeology.usgs.gov/api/collections/mro_hirise_uncontrolled_observations/items/{COLOUR_ID}'
        item_path=SRC / (COLOUR_ID+'.json')
        if not item_path.exists():
            response=requests.get(item_url,timeout=30);response.raise_for_status();item_path.write_bytes(response.content)
    # Align to the orthorectified red frame using a constrained image translation.
    # Radiometric differences are reduced with local high-pass normalization.
    # The colour RDR is not itself a stereo-controlled orthophoto.
    physical=colour*np.asarray(colour_scales)[:,None,None]+np.asarray(colour_offsets)[:,None,None]
    # The published calibrated bands are near-IR, red and blue-green. Preserve
    # their relative values with a common display exposure, explicitly IRB false colour.
    # HiRISE's published visible-display recipe: RED, BG, and synthetic
    # blue = 2*BG - .3*RED, applied to common-scaled image DNs.
    visible=np.stack([colour[1],colour[2],np.maximum(2*colour[2]-.3*colour[1],0)])
    exposure=float(np.percentile(visible,99.9))*1.05
    rgb=np.moveaxis(np.clip(visible/exposure,0,1)**(1/2.2),0,2)
    target = np.asarray(Image.fromarray(np.uint8(grey * 255)).resize((1536, 1536), Image.Resampling.LANCZOS)) / 255
    luminance = physical[1]
    a = luminance - gaussian_filter(luminance, 6)
    b = target - gaussian_filter(target, 6)
    coarse_a,coarse_b=a[::4,::4],b[::4,::4]
    coarse=fftconvolve(coarse_a,coarse_b[::-1,::-1],mode='full')
    cy,cx=np.array(coarse_b.shape)-1
    search=coarse[cy-64:cy+97,cx-64:cx+97]
    ey,ex=np.unravel_index(search.argmax(),search.shape)
    coarse_dx,coarse_dy=(ex-64)*4,(ey-64)*4
    world_shift=[(coarse_dx-64)*.5,-(coarse_dy-64)*.5]
    if max(abs(world_shift[0]),abs(world_shift[1]))>8:
        print('Recentring uncontrolled colour frame, metres',world_shift,flush=True)
        shift_x,shift_y=world_shift[0]/cosine,world_shift[1]
        cbounds=[cbounds[0]+shift_x,cbounds[1]+shift_y,cbounds[2]+shift_x,cbounds[3]+shift_y]
        colourpath=SRC / (COLOUR_ID+'-registered-window.tif')
        with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN='EMPTY_DIR',GDAL_HTTP_TIMEOUT='25',CPL_VSIL_CURL_ALLOWED_EXTENSIONS='.tif'):
            colour,colour_scales,colour_offsets=crop(RGB_URL,colourpath,cbounds,(3,1664,1664),[1,2,3])
        physical=colour*np.asarray(colour_scales)[:,None,None]+np.asarray(colour_offsets)[:,None,None]
        visible=np.stack([colour[1],colour[2],np.maximum(2*colour[2]-.3*colour[1],0)])
        rgb=np.moveaxis(np.clip(visible/exposure,0,1)**(1/2.2),0,2)
        luminance=physical[1]
        a=luminance-gaussian_filter(luminance,6)
    scores = fftconvolve(a, b[::-1, ::-1], mode='valid')
    py, px = np.unravel_index(scores.argmax(), scores.shape)
    coords,registration=register(luminance,target,initial=(int(px),int(py)))
    registration['coarse_shift_m']=world_shift
    print('Accepted colour registration',registration['correlation'],registration['accepted_tie_points'],registration['inlier_rms_pixels'],flush=True)
    registered=warp_colour(rgb,coords,target.shape)
    registered_image = Image.fromarray(np.uint8(np.clip(registered, 0, 1) * 255))
    rgb_hi = np.asarray(registered_image.resize((3072, 3072), Image.Resampling.BICUBIC)).astype(float) / 255
    # Calibrated three-band chroma + controlled red luminance. This is a labelled
    # display fusion, not calibrated true colour or additional measured heights.
    lum = rgb_hi @ np.array([.2126, .7152, .0722])
    chroma = rgb_hi / np.maximum(lum[:, :, None], 1e-5)
    # Full registered orthophoto luminance preserves both broad rock/sand
    # contrast and fine texture; adding only a high-pass would wash relief out.
    display_luminance = .12 + .76 * grey
    fused = np.clip(chroma * display_luminance[:, :, None], 0, 1)
    texture = OUT / 'ortho.jpg'
    Image.fromarray(np.uint8(fused * 255)).save(texture, quality=96, subsampling=0)
    Image.fromarray(np.uint8(grey * 255)).save(OUT / 'ortho-mono.jpg', quality=96)
    (OUT / 'height.f32').write_bytes(np.asarray(heights, dtype='<f4').tobytes())
    m['grid_shape'] = [769, 769]
    m['sample_spacing_m'] = 768 / 769
    m['height'].update(sha256=sha(OUT / 'height.f32'), minimum_m=float(heights.min()), maximum_m=float(heights.max()))
    for key, path in [('dtm', hpath), ('ortho_2', opath)]:
        with rasterio.open(path) as source:
            m['source_assets'][key].update(crop_path='sources/' + path.name, crop_sha256=sha(path),
                                          crop_bytes=path.stat().st_size, shape=[source.height, source.width])
    missing_path=opath.with_suffix('.missing.png')
    missing_count=int(np.count_nonzero(np.asarray(Image.open(missing_path)))) if missing_path.exists() else 0
    m['texture'].update(missing_source_samples_interpolated=missing_count,sha256=sha(texture), size=[3072, 3072], source_sampling_m=.25,
                        natural_colour=False, kind='HiRISE approximate visible colour + controlled red-band detail',
                        source_url=item_url, band_mapping=['red','blue-green','synthetic blue: 2*BG - 0.3*RED'],colour_recipe_source='https://www.uahirise.org/pdf/color-products.pdf', colour_registration=registration,
                        colour_note='Approximate visible colour from HiRISE red and blue-green bands; blue is inferred with the published HiRISE recipe. Not calibrated true colour. Fine luminance is from the controlled red orthophoto; no synthetic rocks or displacement.')
    if missing_path.exists():
        m['source_assets']['ortho_2']['missing_source_mask']=dict(path='sources/'+missing_path.name,sha256=sha(missing_path),pixels=missing_count,handling='nearest valid image sample; terrain heights are never filled')
    m['source_assets']['colour'] = dict(url=RGB_URL, crop_path='sources/' + colourpath.name,
                                    crop_sha256=sha(colourpath), crop_bytes=colourpath.stat().st_size,
                                    shape=[3,1664,1664],projected_bounds_m=cbounds,
                                    scale=list(colour_scales),offset=list(colour_offsets),
                                    stac_item='sources/'+item_path.name,stac_item_sha256=sha(item_path),
                                    note='Calibrated HiRISE near-IR/red/blue-green I/F bands; common exposure and gamma display; not true colour.')
    m['limits'] = [v for v in m['limits'] if 'colour' not in v.lower()] + [m['texture']['colour_note']]
    (OUT / 'manifest.json').write_text(json.dumps(m, indent=2) + '\n')
    print('Upgraded measured terrain and published colour', texture.stat().st_size, flush=True)


if __name__ == '__main__':
    build()
