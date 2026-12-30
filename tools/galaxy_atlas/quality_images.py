"""Bounded per-object image upgrades, keeping every original observation.

New cutouts are larger server renditions, not a claim of improved telescope
seeing. Use DSS2 for severe chromatic coadd artefacts and newer Legacy CCD data
otherwise. All originals, credits, sampling and source terms remain available.
"""
import argparse
import json
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from PIL import Image

from catalogue import (DEFAULT_DATA, IMAGE_BASE, IMAGE_CREDIT, IMAGE_POLICY,
                       LICENSE_URL, SurveyBackoff, download, now, read_payload,
                       sha256, storage_guard)

DSS_BASE='https://alasky.cds.unistra.fr/hips-image-services/hips2fits'
DSS_CREDIT='Digitized Sky Survey - STScI/NASA, Colored & Healpixed by CDS'
DSS_POLICY='https://archive.stsci.edu/dss/faq.html'
REVIEWED_QA=json.loads((DEFAULT_DATA / 'reviewed_image_qa.json').read_text())
SURVEY_PREFERENCES=json.loads((DEFAULT_DATA / 'reviewed_survey_preferences.json').read_text())


def chromatic_score(g,data):
    original=next((p['path'] for p in g.get('details',{}).get('observations',[]) if p.get('id','').startswith('original-')),g['image_path'])
    with Image.open(data/original) as image:a=np.asarray(image.convert('RGB').resize((128,128)),dtype=float)
    native=json.loads(g['native_json']);q=max(.08,float(native.get('R2') or native['R1'])/float(native['R1']))
    y,x=np.mgrid[:128,:128];x=(x-63.5)/64;y=(y-63.5)/64
    pa=np.radians(float(native.get('PA') or 0))
    major=-x*np.sin(pa)-y*np.cos(pa);minor=-x*np.cos(pa)+y*np.sin(pa)
    radius=max(.08,2*g['semi_major_arcmin']/60/g['fov_deg'])
    mask=(major/radius)**2+(minor/(radius*q))**2<1
    bad=(a.min(axis=2)<a.max(axis=2)*.2)&(a.max(axis=2)>130)&(np.ptp(a,axis=2)>90)
    return float(bad[mask].mean())


def quality(path,dss=False):
    with Image.open(path) as image:
        image.load()
        if image.format!='JPEG' or image.size!=(1024,1024):raise ValueError('Expected original 1024px survey JPEG')
        a=np.asarray(image.convert('RGB').resize((256,256)))
    grey=(a.max(axis=2)==a.min(axis=2))&(a[:,:,0]>=8)&(a[:,:,0]<=64)
    counts=np.bincount(a[:,:,0][grey],minlength=256)
    fill=float(counts.max()/256**2);black=float((a.max(axis=2)<3).mean())
    review=REVIEWED_QA.get(sha256(path)) if fill>.03 else None
    grey_limit=min(.04,review['maximum_uniform_grey_fraction']) if review else .03
    if fill>grey_limit or black>(.95 if dss else .35) or a.std()<3:
        raise ValueError(f'Missing image coverage: grey={fill:.3f}, black={black:.3f}')
    return dict(width=1024,height=1024,review=review,uniform_grey_fraction=fill,black_fraction=black,
                hard_colour_fraction=float(((a.max(axis=2)>245)&(a.min(axis=2)<10)).mean()),pixel_stddev=float(a.std()))


def request(g,layer):
    if layer=='dss2':
        return DSS_BASE+'?'+urllib.parse.urlencode(dict(hips='CDS/P/DSS2/color',width=1024,height=1024,projection='TAN',coordsys='icrs',ra=g['ra_deg'],dec=g['dec_deg'],fov=g['fov_deg'],format='jpg'))
    return IMAGE_BASE+'?'+urllib.parse.urlencode(dict(ra=g['ra_deg'],dec=g['dec_deg'],layer=layer,pixscale=f"{g['fov_deg']*3600/1024:.8f}",size=1024,bands='grz'))


def observation(g,layer,path,url,qa,choice):
    dss=layer=='dss2';key=path.stem
    return dict(id=key,title='DSS2 photographic survey · 1024px' if dss else 'Legacy Surveys · DR10 grz · 1024px',
                            band='Optical photographic B/R colour composite' if dss else 'Optical / near infrared g/r/z CCD composite',
                            url=url,source_page='https://aladin.cds.unistra.fr/hips/' if dss else 'https://www.legacysurvey.org/dr10/description/',
                            path='images/'+path.name,sha256=sha256(path),retrieved_at=now(),
                            credit=DSS_CREDIT if dss else IMAGE_CREDIT,policy_url=DSS_POLICY if dss else IMAGE_POLICY,
                            license_url=DSS_POLICY if dss else LICENSE_URL,
                            license_label='DSS research/teaching/non-profit terms' if dss else 'CC BY 4.0',
                            width=1024,height=1024,layer=layer,fov_width_deg=g['fov_deg'],fov_height_deg=g['fov_deg'],
                            centre_ra_deg=g['ra_deg'],centre_dec_deg=g['dec_deg'],north_left_deg=0.,
                            coverage='Coordinate-centred observed survey cutout. Sampling may exceed native resolution; foreground stars, companions or survey artefacts may remain.',
                            processing='Original server JPEG; no local recolouring, sharpening or AI enhancement.',qa=qa,
                            choice=choice)



def acquire(g,data):
    score=chromatic_score(g,data)
    preference=SURVEY_PREFERENCES.get(str(g['pgc']))
    preferred=preference['layer'] if preference else ('dss2' if score>.02 else 'ls-dr10-grz')
    layers=[preferred,'ls-dr10-grz' if preferred=='dss2' else 'dss2']
    attempts=[]
    for layer in layers:
        dss=layer=='dss2';key=f"quality-{layer}-{g['pgc']}-1024"
        path=data/'images'/f'{key}.jpg';meta=path.with_suffix('.json');url=request(g,layer)
        if path.exists() and meta.exists():
            saved=json.loads(meta.read_text())
            if saved.get('url')==url and saved.get('sha256')==sha256(path):quality(path,dss);return saved
        if path.exists() and (review:=REVIEWED_QA.get(sha256(path))) and review['pgc']==g['pgc'] and review['layer']==layer:
            qa=quality(path,dss)
            result=observation(g,layer,path,url,qa,dict(rule='Exact-image visual review',review=review))
            meta.write_text(json.dumps(result,indent=2)+'\n');return result
        for attempt in range(4):
            try:
                storage_guard(data,4*1024**2)
                download(url,path,4*1024**2,timeout=60)
                qa=quality(path,dss)
                if not dss and qa['hard_colour_fraction']>.035:
                    attempts.append(dict(layer=layer,error='Severe hard chromatic patches remain; compare DSS2'))
                    break
                result=observation(g,layer,path,url,qa,dict(original_chromatic_patch_score=score,preferred=preferred,reviewed_preference=preference,attempts=attempts,
                            rule='Recorded visual source preference first; otherwise DSS2 when original severe chromatic score > 0.02, DR10 grz otherwise. Footprint/colour failures try the other survey. Automatic QA is not expert vetting.'))
                meta.write_text(json.dumps(result,indent=2)+'\n');return result
            except SurveyBackoff:
                if attempt==3:raise RuntimeError('Survey still requests a pause; acquisition stopped with cache preserved')
            except (OSError,ValueError) as error:
                attempts.append(dict(layer=layer,error=str(error)))
                if isinstance(error,ValueError) or attempt>=1:break
                time.sleep(2)
    return dict(pgc=g['pgc'],status='original_retained',attempts=attempts,reason='No usable new image; original retained, not labelled as upgraded.')


def acquire_all(data=DEFAULT_DATA,limit=None):
    data=Path(data).resolve()
    rows=[g for g in read_payload(data/'galaxies.sqlite3')['galaxies'] if g['pgc'] not in {2557,3085,17223}]
    for g in rows:
        original=next((p for p in g.get('details',{}).get('observations',[]) if p.get('id','').startswith('original-')),None)
        if original:g['fov_deg']=original['fov_width_deg']
    if limit is not None:rows=rows[:limit]
    records={};state=data/'image-quality-progress.json'
    with ThreadPoolExecutor(max_workers=2) as pool:
        iterator=iter(rows)
        pending={pool.submit(acquire,g,data):g for g in [next(iterator,None),next(iterator,None)] if g is not None}
        while pending:
            done,_=wait(pending,return_when=FIRST_COMPLETED)
            for future in done:
                g=pending.pop(future)
                result=future.result();records[str(g['pgc'])]=result
                if 'path' in result:
                    from image_models import bake
                    result['image_model']=bake(g,result,data)
                progress=dict(updated_at=now(),target=len(rows),processed=len(records),upgraded=sum('path' in r for r in records.values()),original_retained=sum('path' not in r for r in records.values()),records=records)
                state.with_suffix('.json.part').write_text(json.dumps(progress,indent=2)+'\n');state.with_suffix('.json.part').replace(state)
                print(f"[{len(records)}/{len(rows)}] {g['name']}: {result.get('layer',result.get('status'))}",flush=True)
                following=next(iterator,None)
                if following is not None:pending[pool.submit(acquire,following,data)]=following
    return records


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--data',type=Path,default=DEFAULT_DATA);parser.add_argument('--limit',type=int)
    args=parser.parse_args();acquire_all(args.data,args.limit)


def resolve_reviewed(data):
    """Promote only exact cached JPEGs with recorded visual QA; no network I/O."""
    data=Path(data).resolve();state=data/'image-quality-progress.json';progress=json.loads(state.read_text())
    rows={g['pgc']:g for g in read_payload(data/'galaxies.sqlite3')['galaxies']};changed=False
    for digest,review in REVIEWED_QA.items():
        key=str(review['pgc']);old=progress['records'].get(key)
        if not old or 'path' in old:continue
        path=data/review['path']
        if not path.is_file() or sha256(path)!=digest:continue
        g=rows[review['pgc']];layer=review['layer'];qa=quality(path,layer=='dss2')
        photo=observation(g,layer,path,request(g,layer),qa,dict(rule='Exact-image visual review',review=review,previous_attempts=old.get('attempts',[])))
        photo['retrieved_at']=datetime.fromtimestamp(path.stat().st_mtime,timezone.utc).isoformat()
        path.with_suffix('.json').write_text(json.dumps(photo,indent=2)+'\n')
        from image_models import bake
        photo['image_model']=bake(g,photo,data)
        progress['records'][key]=photo;changed=True
        print(f"Reviewed {g['name']}: accepted exact cached {layer} image; original retained",flush=True)
    if changed:
        progress['upgraded']=sum('path' in r for r in progress['records'].values())
        progress['original_retained']=sum('path' not in r for r in progress['records'].values())
        progress['updated_at']=now()
        state.with_suffix('.json.part').write_text(json.dumps(progress,indent=2)+'\n');state.with_suffix('.json.part').replace(state)
    return progress
