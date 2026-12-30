"""Publish verified image upgrades and image-guided meshes without losing sources."""
import argparse
import json
import os
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from PIL import Image, ImageOps

from catalogue import DEFAULT_DATA, export_database, now, read_payload, sha256
from image_models import bake
from quality_images import acquire_all
from enrichment import TYPE_TEXT


def original_observation(g):
    return dict(id=f"original-{g['pgc']}-{g['image_sha256'][:10]}",title='Original Legacy survey cutout · 512px',
                path=g['image_path'],url=g['image_url'],source_page=g['image_url'],sha256=g['image_sha256'],
                width=512,height=512,credit=g['credit'],policy_url=g['policy_url'],license_url=g['license_url'],
                license_label='CC BY 4.0',band='Earlier optical survey composite',
                coverage='Previous prepared observation retained for comparison.',processing='Original archived JPEG, unchanged.',
                fov_width_deg=g['fov_deg'],fov_height_deg=g['fov_deg'],centre_ra_deg=g['ra_deg'],centre_dec_deg=g['dec_deg'],north_left_deg=0.)


def prepare(data=DEFAULT_DATA,output=None,require_complete=True):
    data=Path(data).resolve();output=Path(output).resolve() if output else data
    payload=read_payload(data/'galaxies.sqlite3')
    progress=json.loads((data/'image-quality-progress.json').read_text())
    records=progress['records']
    curated=json.loads((data/'curated-images.json').read_text())['records'] if (data/'curated-images.json').exists() else {}
    remaining=[g['pgc'] for g in payload['galaxies'] if g['pgc'] not in {2557,3085,17223} and str(g['pgc']) not in records]
    if require_complete and remaining:raise ValueError(f'{len(remaining)} image upgrades still pending; live database retained')
    output.mkdir(parents=True,exist_ok=True)
    if output!=data:
        for folder in ('images','models'):
            target=output/folder
            if not target.exists():target.symlink_to(data/folder,target_is_directory=True)
    temp=output/'galaxies.upgrading.sqlite3';temp.unlink(missing_ok=True)
    model_count=upgraded=retained=0;surveys={}
    with closing(sqlite3.connect(data/'galaxies.sqlite3')) as source,closing(sqlite3.connect(temp)) as db,db:
        source.backup(db)
        for g in payload['galaxies']:
            details=g.get('details',{})
            if g['pgc'] not in {2557,3085,17223}:details['description']=TYPE_TEXT.get(g['morphology'],TYPE_TEXT['Unknown'])
            record=records.get(str(g['pgc']))
            if record and 'path' in record:
                survey_photo={k:v for k,v in record.items() if k!='image_model'}
                outreach=curated.get(str(g['pgc']))
                photo=outreach if outreach and outreach.get('use_for_model',True) else survey_photo
                if sha256(data/photo['path'])!=photo['sha256']:raise ValueError('Upgrade source checksum mismatch')
                previous=details.get('observations',[]) or [original_observation(g)]
                observations=[]
                for variant in [photo,*([outreach] if outreach else []),survey_photo,*previous]:
                    if not any(p['id']==variant['id'] for p in observations):observations.append(variant)
                details['observations']=observations[:8]
                model=bake(g,photo,data)
                details['image_model']=model
                details['image_quality']=dict(preferred=photo['id'],choice=photo.get('choice','Larger observed source image'),originals_retained=True)
                preview=data/'images'/f"preview-{photo['id']}.jpg"
                with Image.open(data/photo['path']) as image:ImageOps.pad(image,(512,512),method=Image.Resampling.LANCZOS,color=(0,0,0)).save(preview,quality=94)
                db.execute('UPDATE images SET path=?,source_url=?,sha256=?,retrieved_at=?,survey=?,fov_deg=?,credit=?,license_url=?,policy_url=?,processing=?,qa_json=? WHERE pgc=?',
                           (str(preview.relative_to(data)),photo['url'],sha256(preview),photo['retrieved_at'],photo['layer'],max(photo['fov_width_deg'],photo['fov_height_deg']),photo['credit'],photo['license_url'],photo['policy_url'],
                            '512px aspect-preserving display rendition, letterboxed when necessary; new and previous originals retained.',json.dumps(photo['qa']),g['pgc']))
                upgraded+=1;model_count+=1;surveys[photo['layer']]=surveys.get(photo['layer'],0)+1
            elif g['pgc'] in {2557,3085,17223}:
                photo=details['observations'][0]
                details['image_model']=bake(g,photo,data);model_count+=1
            else:
                retained+=bool(record)
                if record:details['image_quality']=record
                photo=(details.get('observations') or [original_observation(g)])[0]
                if not details.get('observations'):details['observations']=[photo]
                details['image_model']=bake(g,photo,data);model_count+=1
            if details.get('image_model'):
                model=details['image_model']
                details['model']=dict(version=2,kind=g['morphology'],method=model['method'],source_observation_id=model['source_observation_id'],assumptions=model['assumptions'])
            db.execute('INSERT OR REPLACE INTO galaxy_details VALUES (?,?)',(g['pgc'],json.dumps(details,ensure_ascii=False)))
        if payload['metadata'].get('enrichment'):
            enrichment=dict(payload['metadata']['enrichment'])
            enrichment['observed_images']=sum(len(json.loads(row[0]).get('observations',[])) for row in db.execute('SELECT details_json FROM galaxy_details'))
            enrichment['image_sources']=['Legacy Surveys DR10 grz','CDS DSS2 colour','ESO VISTA/VMC','ESA/Hubble DSS2 and PHAT']
            enrichment['model_limitations']='Source-colour meshes retain observed image-plane structure. Depth, thickness and unseen sides remain illustrative; no individual stars or dynamical evolution are measured.'
            db.execute('INSERT OR REPLACE INTO metadata VALUES (?,?)',('enrichment',json.dumps(enrichment)))
        status=dict(version=2,created_at=now(),priority_existing_images=3,source_count_scope='Preferred upgraded images among the 500 non-priority galaxies',upgraded=upgraded,original_retained=retained,pending=len(remaining),
                    complete=not remaining,models=model_count,source_counts=surveys,original_images_preserved=True,
                    model_method='Source-colour textured meshes with registered image footprint, sky mask, approximate deprojection and inferred depth shells.',
                    license_note='Per-observation terms: DSS2 research/teaching/non-profit reuse; Legacy/ESO/ESA-Hubble CC BY 4.0 where recorded. No blanket relicensing.',
                    assumptions='Only image-plane structure and colour are observed; line-of-sight depth/unseen sides are model assumptions.')
        for key,value in [('created_at',now()),('image_upgrade',status),('storage_cap_mib',768),('image_license','Per-observation terms: Legacy/ESO/ESA-Hubble CC BY 4.0; CDS DSS2 research/teaching/non-profit terms. See each observation license_url.'),('image_policy','Per-observation policy_url; image_policies lists the original providers.'),('image_credit','Per-image full credits retained: Legacy Surveys / D. Lang; Digitized Sky Survey – STScI/NASA, Colored & Healpixed by CDS; ESO; NASA/ESA contributors.'),('image_limitations','Larger observed server JPEGs with per-source sampling, bands, footprint, credits and terms. Source RGB is retained in image-guided models, with separate masking and inferred depth. Photographic resolution is not CCD resolution; a single photo does not measure unseen 3D structure.'),('image_policies',['https://www.legacysurvey.org/acknowledgment/','https://www.eso.org/public/copyright/','https://esahubble.org/copyright/','https://archive.stsci.edu/dss/faq.html'])]:
            db.execute('INSERT OR REPLACE INTO metadata VALUES (?,?)',(key,json.dumps(value)))
        assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
    temp.replace(output/'galaxies.sqlite3')
    result=export_database(output)
    (output/'quality-upgrade.json').write_text(json.dumps(status,indent=2)+'\n')
    print(json.dumps(status,indent=2));return result


def publish(data=DEFAULT_DATA,output=None,require_complete=True):
    if output is not None:
        return prepare(data,output,require_complete)
    if not require_complete:
        raise ValueError('A partial draft requires a separate --output directory')
    data=Path(data).resolve()
    from quality_images import resolve_reviewed
    resolve_reviewed(data)
    # Verify a complete staging export before changing the live collection.
    # The manifest is the native reload signal and is replaced last.
    with tempfile.TemporaryDirectory(prefix='galaxy-quality-publish-',dir=data.parent) as temporary:
        staging=Path(temporary)
        result=prepare(data,staging,True)
        from atlas import verify
        verification=verify(staging)
        if not verification['ok']:
            raise ValueError('Prepared image upgrade failed verification: '+json.dumps(verification['errors']))
        for name in ('galaxies.sqlite3','galaxies.csv','galaxies.json','quality-upgrade.json','verification.json','manifest.json'):
            os.replace(staging/name,data/name)
    print(f"Verified and published {len(result['galaxies'])} image-based galaxy models",flush=True)
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['acquire','publish','draft','all'])
    parser.add_argument('--data',type=Path,default=DEFAULT_DATA)
    parser.add_argument('--output',type=Path)
    args=parser.parse_args()
    if args.command in ('acquire','all'):
        acquire_all(args.data)
        from curated_images import acquire_all as curated
        curated(args.data)
    if args.command in ('publish','draft','all'):publish(args.data,args.output,require_complete=args.command!='draft')
