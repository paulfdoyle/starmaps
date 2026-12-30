#!/usr/bin/env python3
"""Independent source-axis, count, actual GPU-pixel and Current-default checks."""
import json
from pathlib import Path
import subprocess
import sys

import numpy as np
from PIL import Image

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from starmaps.hipparcos_download import file_sha256
from starmaps.gaia_async import durable_json
from starmaps.galactic_acquisition import PROTECTED


def colour(count,maximum):
    anchors=np.array([[0,0,4],[28,16,68],[79,18,123],[129,37,129],[183,55,121],[230,93,93],[251,135,97],[254,203,141],[252,253,191]])
    if count==0:return np.array([6,10,14])
    value=np.log10(float(count))/max(1.,np.ceil(np.log10(maximum)))
    x=np.clip(value,0,1)*8;i=min(int(x),7);f=x-i
    return np.floor(anchors[i]*(1-f)+anchors[i+1]*f+.5).astype(int)


def verify():
    cache=ROOT/'datasets/catalogue-maps/gaia-full-v1';out=ROOT/'datasets/catalogue-maps/verification'
    out.mkdir(parents=True,exist_ok=True);manifest=json.loads((cache/'manifest.json').read_text())
    source=ROOT/'data/processed/galaxy_preview_verification/full-unthinned-20261225T172657Z'
    original=np.load(source/'count-maps.npz');reports={}
    for f in manifest['frames']:
        data=np.fromfile(cache/f['file'],dtype='<u8').reshape(f['height'],f['width'])
        assert np.array_equal(data.T,original[f['id']]) and int(data.sum())==f['records_in_frame']
        assert int(data.sum())+f['records_outside_frame']==975641818
        image=out/(f['id']+'.png')
        subprocess.run([str(ROOT/'target/release/starmaps-app'),'--map-frame',f['id'],
                        '--smoke-screenshot',str(image)],cwd=ROOT,check=True,timeout=120)
        frame=json.loads(image.with_suffix('.json').read_text());m=frame['full_catalogue_maps']
        assert frame['catalogue']=='legacy' and m['parent_rows']==975641818 and m['frame']['records_in_frame']==int(data.sum())
        assert m['pixel_filter']=='nearest' and not m['smoothing'] and not m['thinning']
        pixels=np.asarray(Image.open(image).convert('RGB')).astype(int);scale=frame['pixels_per_point']
        left,top,w,h=m['canvas'];checked=0;worst=0
        # Test bins away from reference markers and boundaries, including empty bins.
        for fx in np.linspace(.08,.92,9):
            for fy in np.linspace(.08,.92,9):
                ix=min(f['width']-1,int(fx*f['width']));iy=min(f['height']-1,int(fy*f['height']))
                if abs(fx-.5)<.1 and abs(fy-.5)<.1:continue
                x=int(round((left+(ix+.5)/f['width']*w)*scale))
                y=int(round((top+(1-(iy+.5)/f['height'])*h)*scale))
                want=colour(int(data[iy,ix]),f['maximum_pixel_count'])
                patch=pixels[max(0,y-1):y+2,max(0,x-1):x+2]
                error=int(np.abs(patch-want).max(axis=2).min())
                assert error<=3,(f['id'],ix,iy,want,pixels[y,x],error)
                checked+=1;worst=max(worst,error)
        reports[f['id']]={'in_frame':int(data.sum()),'outside':f['records_outside_frame'],
            'pixels_checked':checked,'max_rgb_error':worst,'source_axes_all_pixels_exact':True}
    image=out/'current-default.png'
    subprocess.run([str(ROOT/'target/release/starmaps-app'),'--smoke-screenshot',str(image)],cwd=ROOT,check=True,timeout=120)
    frame=json.loads(image.with_suffix('.json').read_text());assert frame['catalogue']=='legacy' and not frame['full_catalogue_maps']['open']
    for name,digest in PROTECTED.items():assert file_sha256(ROOT/name)==digest
    result={'status':'verified_full_native_count_images_and_GPU_pixels','frames':reports,
        'normal_startup_Current_maps_off':True,'protected_current_hashes_unchanged':True,
        'full_parent_eligible_sources':975641818,'new_native_download_or_archive_rescan_needed':False}
    durable_json(out/'verification.json',result);print(json.dumps(result,indent=2))


if __name__=='__main__':verify()
