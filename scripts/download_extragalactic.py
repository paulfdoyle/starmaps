#!/usr/bin/env python3
"""Verified native galaxy and Messier acquisition, separate from stellar views."""
import argparse
import csv
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import re
import sys
import time

import duckdb
import pyarrow.parquet as pq
import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from starmaps.extragalactic_acquisition import parse_tdat, write_exact, convert_csv, convert_ned, verify_git_blob
from starmaps.gaia_async import durable_json
from starmaps.galactic_acquisition import guard, literal, validate_range, PROTECTED
from starmaps.hipparcos_download import file_sha256

WORK = ROOT / 'datasets/extragalactic-acquisition'
STORE = Path('/Volumes/STARMAP/starmaps-data/catalogues/extragalactic-catalogues')


def now():
    return datetime.now(timezone.utc).isoformat()


def ready():
    if (WORK / 'STOP').exists() or (WORK / 'scientific-review-blocker.json').exists():
        raise OSError('Explicit STOP/scientific blocker present')
    guard(WORK, 4 * 2**20)
    guard(STORE, 128 * 2**20)


def make_plan():
    ready()
    if (WORK / 'plan.json').exists():
        raise ValueError('Pinned extragalactic plan already exists')
    sources = WORK / 'sources'
    messier = sources / 'heasarc_messier.tdat.gz'
    native = parse_tdat(messier.read_bytes(), 'heasarc_messier', 109)
    if set(native['name'].to_pylist()) != {f'M {i:03d}' for i in range(1,111) if i != 102}:
        # HEASARC whitespace is not the identity; validate explicitly below.
        numbers = {int(re.fullmatch(r'M\s*(\d+)', n.strip())[1]) for n in native['name'].to_pylist()}
        if numbers != set(range(1,111)) - {102}:
            raise ValueError('Changed native Messier membership')
    jobs = [{'key':'messier-heasarc','catalogue_id':'messier-heasarc-20220203','kind':'tdat',
        'url':json.loads(messier.with_name(messier.name+'.http.json').read_text())['url'],
        'cached_source':str(messier),'name':'heasarc_messier.tdat.gz','bytes':messier.stat().st_size,
        'sha256':file_sha256(messier),'rows':109,'identity':'name',
        'source_documentation':'https://heasarc.gsfc.nasa.gov/W3Browse/all/messier.html',
        'limits':'HEASARC omits M102 as a duplicate of M101. No manufactured110th measured record, distances or individual stars.'}]
    commit = json.loads((sources/'openngc-commit.json').read_text())['sha']
    inventory = json.loads((sources/'openngc-data-inventory.json').read_text())
    for spec in inventory:
        if spec['name'] not in ['NGC.csv','addendum.csv']:
            continue
        path = sources/('openngc-'+spec['name'])
        verify_git_blob(path, spec['sha'])
        with path.open(newline='') as stream:
            reader=csv.reader(stream,delimiter=';'); names=next(reader); rows=sum(1 for _ in reader)
        jobs.append({'key':'openngc-'+spec['name'][:-4].lower(),'kind':'csv','catalogue_id':'openngc-'+commit,
            'url':spec['download_url'],'cached_source':str(path),'name':'openngc-'+spec['name'],
            'bytes':spec['size'],'sha256':file_sha256(path),'git_blob':spec['sha'],'rows':rows,
            'columns':names,'delimiter':';','identity':'Name','license':'CC-BY-SA-4.0',
            'source_guide':(sources/'openngc-NGC_guide.txt').read_text(),
            'limits':'Mixed NGC/IC/addendum object catalogue; original sources/notes and type codes retained. No inferred distances or Gaia matches.'})
    hecate=ROOT/'datasets/galaxy_atlas/raw/HECATE_v1.1.csv'
    if file_sha256(hecate)!='5fdac28e04939c815ce3ddca2307ab26546255dd7526ec34a902908e9556fa7f':
        raise ValueError('Previously verified HECATE source changed')
    with hecate.open(newline='') as stream:
        reader=csv.reader(stream); columns=next(reader); count=sum(1 for _ in reader)
    if count!=204733:
        raise ValueError('Full HECATE inventory changed')
    jobs.append({'key':'hecate','kind':'csv','catalogue_id':'hecate-v1.1','cached_source':str(hecate),
        'url':'https://hecate.ia.forth.gr/assets/files/HECATE_v1.1.csv','name':'HECATE_v1.1.csv',
        'bytes':hecate.stat().st_size,'sha256':file_sha256(hecate),'rows':count,'columns':columns,
        'delimiter':',','identity':'PGC','reuse_native_in_place':True,
        'limits':'All204733 native rows, no brightness/size/image selection. CSV lexical values, empty strings and sentinel tokens stay intact. Native distances/intervals remain measurements.'})
    profile=json.loads((sources/'ned-lvs-native-profile.json').read_text())
    http=json.loads((sources/'ned-lvs-head.json').read_text())
    jobs.append({'key':'ned-lvs','kind':'fits','catalogue_id':'ned-lvs-20261216','name':'NEDLVS_20261216.fits',
        'url':http['final_url'],'bytes':int(http['headers']['Content-Length']),
        'last_modified':http['headers']['Last-Modified'],'content_disposition':http['headers']['Content-Disposition'],
        'version':'2026-12-16','rows':profile['rows'],'fields':profile['fields'],
        'native_table_header':profile['table_header'],'identity':'objname','doi':'10.26132/NED8',
        'limits':'Mixed preferred object types include systems. Preserve redshift quality/methods, photometric versus spectroscopic redshifts, independent distances and errors. No new cosmology or spatial coordinates inferred. No publisher checksum supplied: TLS, version/length/header validation plus local SHA256, not a claimed publisher checksum.'})
    budget=4*sum(j['bytes'] for j in jobs)
    guard(STORE,budget)
    plan={'format':'starmaps.extragalactic-native-plan.v1','created_utc':now(),'jobs':jobs,
        'native_bytes':sum(j['bytes'] for j in jobs),'conservative_peak_bytes':budget,
        'store':str(STORE),'writer_reserve_bytes':20*2**30,
        'selection':'All pinned native rows; no artificial filling, geometry or source matching.',
        'current_default':'legacy','existing_viewer_unchanged':True,
        'limits':'Native catalogue entries and source types are distinct from unique physical galaxies. Overlap between releases is retained. Measured distances are not automatically comoving radii; no rendering importer runs here.'}
    durable_json(WORK/'plan.json',plan)
    return plan


def download(job):
    target=STORE/job['name']; receipt_path=target.with_name(target.name+'.http.json')
    if target.exists() and receipt_path.exists():
        receipt=json.loads(receipt_path.read_text())
        if target.stat().st_size!=job['bytes'] or receipt['source_job']!=job:
            raise ValueError('Changed completed native checkpoint')
        return target,receipt
    partial=target.with_name(target.name+'.part'); identity=partial.with_name(partial.name+'.source.json')
    if partial.exists() and (not identity.exists() or json.loads(identity.read_text())!=job):
        raise ValueError('Native partial source identity changed')
    durable_json(identity,job)
    offset=partial.stat().st_size if partial.exists() else 0
    if offset>job['bytes']:
        raise ValueError('Oversized native partial')
    if job.get('cached_source'):
        source=Path(job['cached_source'])
        if file_sha256(source)!=job['sha256']:
            raise ValueError('Cached source changed')
        if job.get('reuse_native_in_place'):
            return source,{'source_job':job,'sha256':job['sha256'],'reused_existing_native':True}
        with source.open('rb') as src, partial.open('ab' if offset else 'wb') as dest:
            src.seek(offset)
            while block:=src.read(2**20):
                ready(); dest.write(block)
            dest.flush();os.fsync(dest.fileno())
    else:
        start=time.monotonic(); base_offset=offset
        while offset<job['bytes']:
            ready(); end=min(offset+16*2**20,job['bytes'])-1
            headers={'Range':f'bytes={offset}-{end}','Accept-Encoding':'identity'}
            if job.get('last_modified'):headers['If-Unmodified-Since']=job['last_modified']
            if job.get('etag'):headers['If-Match']=job['etag']
            durable_json(WORK/'transfer.json',{'phase':'requesting','key':job['key'],'updated_utc':now(),'bytes':offset,'expected_bytes':job['bytes']})
            with requests.get(job['url'],headers=headers,stream=True,timeout=(15,60)) as response:
                response.raise_for_status()
                if response.headers.get('Content-Encoding','identity')!='identity':raise ValueError('Encoded native byte-range response')
                for native,field in [('Last-Modified','last_modified'),('Content-Disposition','content_disposition'),('ETag','etag')]:
                    if job.get(field) and response.headers.get(native)!=job[field]:raise ValueError('Native remote version changed: '+native)
                continuation=validate_range(response.status_code,response.headers.get('Content-Range'),offset,job['bytes'],end)
                if not continuation or response.status_code==200:offset=0;end=job['bytes']-1;base_offset=0
                if int(response.headers.get('Content-Length',-1))!=end-offset+1:raise ValueError('Native response length mismatch')
                with partial.open('ab' if offset else 'wb') as dest:
                    for block in response.iter_content(2**20):
                        ready();offset+=len(block)
                        if offset>end+1:raise ValueError('Oversized native range')
                        dest.write(block)
                    dest.flush();os.fsync(dest.fileno())
                if offset!=end+1:raise OSError('Truncated native range; resumable partial retained')
                durable_json(WORK/'transfer.json',{'phase':'downloading','key':job['key'],'updated_utc':now(),'bytes':offset,
                    'expected_bytes':job['bytes'],'session_bytes_per_second':(offset-base_offset)/max(.001,time.monotonic()-start)})
    if partial.stat().st_size!=job['bytes']:raise ValueError('Incomplete native file')
    digest=file_sha256(partial)
    if job.get('sha256') and digest!=job['sha256']:raise ValueError('Pinned native SHA256 mismatch')
    if job.get('git_blob'):verify_git_blob(partial,job['git_blob'])
    partial.replace(target);identity.unlink(missing_ok=True)
    receipt={'source_job':job,'sha256':digest,'retrieved_utc':now()}
    durable_json(receipt_path,receipt)
    return target,receipt


def ned_identities(db, path):
    """A preferred NED name can have repeated measurements; None is no identity."""
    # Exact supplied identifiers link measurements. Equal names at conflicting
    # coordinates are held for review, never merged by a guessed crossmatch.
    if db.execute("""SELECT objname FROM native_ned_lvs WHERE objname!='None'
        GROUP BY objname HAVING count(DISTINCT (ra,dec))>1 LIMIT 1""").fetchone():
        raise ValueError('NED preferred identifier has conflicting native directions')
    db.execute('CREATE VIEW ned_unresolved_identity_measurements AS SELECT file_row_number native_file_row_locator,* EXCLUDE(file_row_number) FROM read_parquet('
               +literal(path)+",file_row_number=true) WHERE objname='None'")
    db.execute("""CREATE VIEW ned_repeated_identifiers AS SELECT objname,count(*) measurement_rows,
        count(DISTINCT z) distinct_native_redshifts FROM native_ned_lvs
        WHERE objname!='None' GROUP BY objname HAVING count(*)>1""")
    return "SELECT DISTINCT objname FROM native_ned_lvs WHERE objname!='None'"


def registry(products,complete=False):
    temp=WORK/'catalogues.building.duckdb'
    temp.unlink(missing_ok=True)
    with duckdb.connect(str(temp)) as db:
        db.execute("SET memory_limit='2GB'")
        db.execute('CREATE TABLE products(key VARCHAR,catalogue_id VARCHAR,rows BIGINT,proof_json VARCHAR)')
        identities=[]
        for p in products:
            key=p['key'].replace('-','_')
            db.execute(f'CREATE VIEW native_{key} AS SELECT * FROM read_parquet({literal(p["path"])})')
            count,unique=db.execute(f'SELECT count(*),count(DISTINCT "{p["identity"]}") FROM native_{key}').fetchone()
            if count!=p['rows']:raise ValueError('Missing native measurement rows')
            if p['key']=='ned-lvs':
                names=ned_identities(db,p['path'])
                identities.append(f'SELECT {literal(p["catalogue_id"])} catalogue_id,objname native_id FROM ({names})')
            else:
                if unique!=count:raise ValueError('Missing/duplicated native catalogue entry identities')
                identities.append(f'SELECT {literal(p["catalogue_id"])} catalogue_id,CAST("{p["identity"]}" AS VARCHAR) native_id FROM native_{key}')
            db.execute('INSERT INTO products VALUES (?,?,?,?)',[p['key'],p['catalogue_id'],p['rows'],json.dumps(p,sort_keys=True)])
        db.execute('CREATE VIEW catalogue_objects AS '+' UNION ALL '.join(identities))
        if db.execute('SELECT catalogue_id,native_id FROM catalogue_objects GROUP BY ALL HAVING count(*)>1 LIMIT 1').fetchone():
            raise ValueError('Native entry identity repeats across products of the same catalogue release')
        keys={p['key'] for p in products}
        if 'messier-heasarc' in keys:
            nums={int(re.fullmatch(r'M\s*(\d+)',n.strip())[1]) for (n,) in db.execute('SELECT name FROM native_messier_heasarc').fetchall()}
            if nums!=set(range(1,111))-{102}:raise ValueError('Changed HEASARC Messier membership')
        if {'openngc-ngc','openngc-addendum'}<=keys:
            db.execute('CREATE VIEW native_openngc AS SELECT * FROM native_openngc_ngc UNION ALL SELECT * FROM native_openngc_addendum')
            db.execute('CREATE VIEW messier_openngc AS SELECT * FROM native_openngc WHERE "M"!=\'\'')
            # Native Name=M102 explicitly denotes a duplicate of M101; its M
            # field is101. Preserve both fields rather than changing the source.
            db.execute("""CREATE VIEW messier_designations AS SELECT
                coalesce(try_cast(regexp_extract(Name,'^M([0-9]+)$',1) AS INTEGER),cast("M" AS INTEGER)) messier_number,
                * FROM messier_openngc""")
            nums=[n for (n,) in db.execute('SELECT messier_number FROM messier_designations').fetchall()]
            if len(nums)!=110 or set(nums)!=set(range(1,111)):raise ValueError('OpenNGC Messier designation coverage differs; review before claiming110')
            if db.execute('SELECT Type,"M" FROM native_openngc WHERE Name=\'M102\'').fetchone()!=('Dup','101'):
                raise ValueError('OpenNGC M102 duplicate interpretation changed')
        if 'ned-lvs' in keys:
            for name in ['ra','dec']:
                if db.execute(f'SELECT count(*) FROM native_ned_lvs WHERE "{name}" IS NULL OR NOT isfinite("{name}")').fetchone()[0]:raise ValueError('Invalid native NED direction')
            db.execute('CREATE VIEW ned_distance_measurements AS SELECT objname native_id,DistMpc native_distance_Mpc,DistMpc_unc native_error_Mpc,DistMpc_method,z,z_unc,z_tech,z_qual,ziDist,ziDist_unc,ziDist_method FROM native_ned_lvs')
        db.execute('CHECKPOINT')
    temp.replace(WORK/'catalogues.duckdb')


def run():
    ready();STORE.mkdir(parents=True,exist_ok=True);(WORK/'verified').mkdir(exist_ok=True)
    with (WORK/'.runner.lock').open('a+') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if (WORK/'manifest.json').exists():return
        plan=json.loads((WORK/'plan.json').read_text())
        for path,digest in PROTECTED.items():
            if file_sha256(ROOT/path)!=digest:raise ValueError('Protected Current catalogue changed')
        products=[]
        for job in plan['jobs']:
            ready();proof=WORK/'verified'/(job['key']+'.json')
            if proof.exists():
                product=json.loads(proof.read_text())
                if Path(product['path']).stat().st_size!=product['parquet_bytes']:raise ValueError('Sealed product changed')
            else:
                durable_json(WORK/'status.json',{'phase':'acquiring','updated_utc':now(),'key':job['key'],'verified_products':len(products),'pid':os.getpid()})
                source,receipt=download(job);target=STORE/(job['key']+'.parquet')
                durable_json(WORK/'status.json',{'phase':'converting_and_readback_verifying','updated_utc':now(),'key':job['key'],'verified_products':len(products),'pid':os.getpid()})
                if job['kind']=='tdat':
                    table=parse_tdat(source.read_bytes(),'heasarc_messier',109);write_exact(table,target)
                elif job['kind']=='csv':convert_csv(source,target,job,ready)
                elif job['kind']=='fits':convert_ned(source,target,job,ready)
                else:raise ValueError('Unreviewed product type')
                product={'key':job['key'],'catalogue_id':job['catalogue_id'],'rows':job['rows'],'identity':job['identity'],
                    'native_path':str(source),'native_receipt':receipt,'path':str(target),'parquet_bytes':target.stat().st_size,
                    'sha256':file_sha256(target),'verified_utc':now(),'all_native_values_types_masks_units_metadata_verified':True}
                durable_json(proof,product)
            products.append(product);registry(products)
            durable_json(WORK/'status.json',{'phase':'acquiring_and_verifying','updated_utc':now(),'verified_products':len(products),
                'planned_products':len(plan['jobs']),'native_rows_by_catalogue_product':{p['key']:p['rows'] for p in products},'current_default':'legacy'})
        registry(products,complete=True)
        manifest={'status':'verified_native_extragalactic_measurements','verified_utc':now(),'products':products,
            'native_rows_by_catalogue_product':{p['key']:p['rows'] for p in products},'current_default':'legacy',
            'overlapping_catalogues_not_a_unique_physical_galaxy_census':True,'rendering_or_crossmatch_changed':False,
            'limits':plan['limits']}
        durable_json(WORK/'manifest.json',manifest)
        durable_json(WORK/'status.json',{'phase':'complete','updated_utc':now(),'native_rows_by_catalogue_product':manifest['native_rows_by_catalogue_product'],'current_default':'legacy'})


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('action',choices=['plan','run','status','stop'])
    action=parser.parse_args().action
    try:
        if action=='plan':
            plan=make_plan();print(json.dumps({k:v for k,v in plan.items() if k!='jobs'},indent=2))
        elif action=='run':run()
        elif action=='stop':(WORK/'STOP').write_text('User requested stop.\n')
        else:
            for name in ['status.json','transfer.json']:
                if (WORK/name).exists():print(name,(WORK/name).read_text())
    except ValueError as error:
        durable_json(WORK/'scientific-review-blocker.json',{'error':str(error),'updated_utc':now()});raise
