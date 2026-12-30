#!/usr/bin/env python3
"""Independent native identity, byte-fidelity and captured image WCS checks."""
import csv
import hashlib
import json
import math
from pathlib import Path
import sys
import time
from urllib.parse import parse_qs,urlsplit
import numpy as np
from astropy.coordinates import SkyCoord
from astropy.wcs import WCS
import astropy.units as u
from PIL import Image

ROOT=Path(__file__).resolve().parents[1]
WORK=ROOT/'datasets/galaxy-images'
STORE=Path('/Volumes/STARMAP/starmaps-data/catalogues/galaxy-images/v1')
sys.path.insert(0,str(ROOT/'tools/galaxy_atlas'))
from verify_native import project as atlas_project


def sha(path):
    with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


def main():
    native=ROOT/'datasets/galaxy_atlas/raw/HECATE_v1.1.csv'
    print('Checking source catalogue and reading sealed observation receipts',flush=True)
    assert sha(native)=='5fdac28e04939c815ce3ddca2307ab26546255dd7526ec34a902908e9556fa7f'
    receipts={}
    for path in STORE.glob('verified/*/*.json'):
        if path.name.startswith('._'):continue
        r=json.loads(path.read_text());pgc=r['pgc'];assert pgc not in receipts
        receipts[pgc]=r
    rows={};native_ids=set()
    for row in csv.DictReader(native.open(newline='',encoding='utf-8-sig')):
        pgc=int(row['PGC']);assert pgc not in native_ids;native_ids.add(pgc)
        if pgc in receipts:rows[pgc]=row
    assert len(native_ids)==204733 and set(rows)==set(receipts)
    print(f'Verifying {len(receipts)} actual image files against native rows',flush=True)
    for number,(pgc,r) in enumerate(receipts.items()):
        if number%100==0:print(f'Image integrity {number}/{len(receipts)}: PGC {pgc}',flush=True)
        assert r['native_row']==rows[pgc]
        assert r['ra_deg']==float(rows[pgc]['RA']) and r['dec_deg']==float(rows[pgc]['DEC'])
        d=rows[pgc]['D'];assert r['distance_mpc']==(float(d) if d not in ['','-','?'] else None)
        image=(STORE/r['image_path']).resolve();assert image.is_relative_to((STORE/'images').resolve())
        assert image.stat().st_size==r['bytes'] and 0<r['bytes']<=4*2**20
        assert sha(image)==r['image_sha256']
        with Image.open(image) as im:assert im.format=='JPEG' and im.size==(r['qa']['width'],r['qa']['height'])
        assert r['credit'] and r['policy_url'].startswith('https://')
    print('Checking native GPU image projections against Astropy WCS',flush=True)
    captures=[]
    for path in sorted((ROOT/'assets/images/generated/galaxy-images').glob('*.json')):
        capture=json.loads(path.read_text())
        if 'extragalactic' not in capture:
            assert capture.get('catalogue')=='legacy'
            continue
        view=capture['extragalactic']
        native_mode=view.get('representation')=='native_catalogue_centres_gpu'
        sky=view.get('sky',view.get('view')=='sky')
        images=view.get('galaxy_images') or view.get('catalogue_layers',{}).get('galaxy_images',{})
        checks=images.get('checks',[])
        if not checks:continue
        errors=[]
        for check in checks:
            r=receipts[check['pgc']];n=r['qa']['width'];params=parse_qs(urlsplit(r['url']).query)
            assert check['native_ra_deg']==r['ra_deg'] and check['native_dec_deg']==r['dec_deg']
            assert check['image_sha256']==r['image_sha256'] and not check['generated_depth']
            w=WCS(naxis=2);w.wcs.ctype=['RA---TAN','DEC--TAN'];w.wcs.crval=[r['ra_deg'],r['dec_deg']]
            if r['provider']=='legacy':
                w.wcs.crpix=[(n+1)/2,(n+1)/2];scale=float(params['pixscale'][0])/3600
            else:
                w.wcs.crpix=[n/2,n/2];scale=math.degrees(2*math.tan(math.radians(r['fov_deg'])/2))/n
            w.wcs.cdelt=[-scale,scale]
            lon,lat=w.all_pix2world([-.5,n-.5,n-.5,-.5],[n-.5,n-.5,-.5,-.5],0)
            rays=SkyCoord(lon*u.deg,lat*u.deg).cartesian.xyz.value.T
            line=SkyCoord(r['ra_deg']*u.deg,r['dec_deg']*u.deg).cartesian.xyz.value
            distance=1 if sky else check['native_distance']
            expected=rays/(rays@line)[:,None]*distance
            actual=np.array(check['corners_world'])
            np.testing.assert_allclose(actual,expected,rtol=0,atol=abs(distance)*2e-10)
            np.testing.assert_allclose(check['centre_world'],line*distance,rtol=0,atol=abs(distance)*2e-12)
            rect=np.array(view['plot_rect']);size=rect[2:];corners=[]
            for world in actual:
                if native_mode:
                    camera=np.array(view['camera_rows']);q=camera@(world if sky else world-np.array(view['target_mpc']))
                    factor=max(size)/(2*math.tan(math.radians(view['fov_deg'])/2))/q[2] if sky else min(size)*1.32/(3*view['view_scale_mpc']+q[2])
                    xy=rect[:2]+size/2+q[:2]*factor
                else:
                    xy=np.array(atlas_project(world/1e6,view,'sky' if sky else 'map'))
                corners.append(xy)
            error=np.max(np.abs(np.array(corners)-np.array(check['native_corners_logical'])))
            assert error<.002,(path,error)
            errors.append(float(error))
        replaced=view.get('point_markers_replaced_by_images',view.get('catalogue_layers',{}).get('duplicate_galaxy_dots_suppressed',0))
        assert replaced>=images['drawn_images']
        captures.append({'capture':str(path.relative_to(ROOT)),'images_drawn':images['drawn_images'],
                         'reference_images_checked':len(checks),'maximum_corner_error_pixels':max(errors,default=0),
                         'duplicate_dots_suppressed':replaced})
    report={'status':'verified','verified_unix':time.time(),'sealed_observations':len(receipts),
            'reused_observations':sum(bool(r.get('reused_existing_observation')) for r in receipts.values()),
            'unchanged_native_rows':len(native_ids),'captures':captures,
            'scope':'All sealed IDs, native rows, coordinates, distances, image hashes/dimensions and credits checked. Independent Astropy WCS and projection checks cover captured images. Display enlargement is recorded separately; no generated depth.'}
    (WORK/'verification.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))


if __name__=='__main__':main()
