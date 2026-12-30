#!/usr/bin/env python3
"""Resumable, serial, full-precision JPL SBDB measurement database.

Keyset paging avoids moving offset pages. A final single-response ID census
verifies membership. This is a time-spanning acquisition, not an atomic orbit
snapshot or an ephemeris. No positions, covariances or shapes are invented.
"""
import argparse
from decimal import Decimal
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
import requests

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from starmaps.galactic_acquisition import guard,literal
from starmaps.gaia_async import durable_json
from starmaps.hipparcos_download import file_sha256

WORK=ROOT/'datasets/jpl-sbdb'
STORE=Path('/Volumes/STARMAP/starmaps-data/catalogues/jpl-sbdb')
API='https://ssd-api.jpl.nasa.gov/sbdb_query.api'
SIGNATURE={'source':'NASA/JPL SBDB (Small-Body DataBase) Query API','version':'1.0'}


def now():
    from datetime import datetime,timezone
    return datetime.now(timezone.utc).isoformat()


def ready(pending=64*2**20):
    if (WORK/'STOP').exists() or (WORK/'scientific-review-blocker.json').exists():
        raise InterruptedError('JPL STOP/scientific blocker present')
    guard(WORK,4*2**20);guard(STORE,pending)


def session():
    # Correct local project contact, not a fictional email or anonymous scraper.
    contact=os.environ.get('STARMAPS_CONTACT') or subprocess.run(['git','config','user.email'],cwd=ROOT,capture_output=True,text=True,check=False).stdout.strip()
    if '@' not in contact:raise ValueError('Set STARMAPS_CONTACT for the JPL required application User-Agent')
    s=requests.Session();s.headers['User-Agent']=f'Starmaps/0.1 (local research catalogue importer; contact: {contact})'
    return s


def query(s,params,path,cap=64*2**20):
    """One host request at a time; partial dynamic responses are never appended."""
    if path.exists():
        r=json.loads(path.with_name(path.name+'.http.json').read_text())
        if r['params']!=params or file_sha256(path)!=r['sha256']:raise ValueError('Changed sealed JPL response')
        j=json.loads(path.read_bytes(),parse_float=Decimal)
    else:
        ready(cap);path.parent.mkdir(parents=True,exist_ok=True)
        temporary=path.with_name(path.name+'.part')
        time.sleep(1)
        with s.get(API,params=params,stream=True,timeout=(15,180)) as response:
            response.raise_for_status();received=0
            with temporary.open('wb') as stream:
                for block in response.iter_content(2**20):
                    ready(len(block));received+=len(block)
                    if received>cap:raise ValueError('JPL response exceeds reviewed bound')
                    stream.write(block)
                stream.flush();os.fsync(stream.fileno())
            j=json.loads(temporary.read_bytes(),parse_float=Decimal)
            if j.get('signature')!=SIGNATURE or 'message' in j or 'error' in j:
                raise ValueError('JPL schema/version/error response requires review')
            temporary.replace(path)
            durable_json(path.with_name(path.name+'.http.json'),{'url':response.url,'params':params,
                'headers':dict(response.headers),'sha256':file_sha256(path),'retrieved_utc':now(),
                'completeness':'Complete JSON decoded. Dynamic response is restarted on interruption, never byte-appended.'})
    if j.get('signature')!=SIGNATURE:raise ValueError('Changed JPL signature')
    return j


def constraint(last=None,maximum=None):
    conditions=[]
    if last is not None:conditions.append(f'spkid|GT|{last}')
    if maximum is not None:conditions.append(f'spkid|LE|{maximum}')
    return json.dumps({'AND':conditions},separators=(',',':'))


def plan():
    ready(4*2**30);WORK.mkdir(parents=True,exist_ok=True);STORE.mkdir(parents=True,exist_ok=True)
    if (WORK/'plan.json').exists():return json.loads((WORK/'plan.json').read_text())
    s=session()
    definitions=json.loads((WORK/'fields.json').read_text())
    if definitions.get('signature')!=SIGNATURE:raise ValueError('Unreviewed JPL field-metadata version')
    metadata={f['name']:f for group in definitions['info']['field'].values() for f in group['list']}
    fields=[f['name'] for group in ['object','orbit','phys_par'] for f in definitions['info']['field'][group]['list']]
    fields+=['kind']
    metadata['kind']={'name':'kind','units':None,'description':'Documented kind code: an, au, cn, cu. API field inventory omits this documented field.','source_documentation':'https://ssd-api.jpl.nasa.gov/doc/sbdb_query.html'}
    info=json.loads((WORK/'definitions.json').read_text())
    if info.get('signature')!=SIGNATURE:raise ValueError('Unreviewed JPL constraint-metadata version')
    spkid=[f for group in info['sb_defs']['field'].values() for f in group['list'] if f['name']=='spkid']
    if len(spkid)!=1 or spkid[0]['is_constraint']!='Y':raise ValueError('No reviewed SPK-ID keyset constraint')
    maximum=query(s,{'fields':'spkid','sort':'-spkid','limit':1,'full-prec':'true'},STORE/'maximum.json')['data'][0][0]
    maximum=int(maximum)
    count=int(query(s,{'sb-cdata':constraint(maximum=maximum)},STORE/'initial-count.json')['count'])
    pilot=json.loads((WORK/'pilot.json').read_text())
    estimate=int((WORK/'pilot.json').stat().st_size/len(pilot['data'])*count)
    result={'format':'starmaps.jpl-sbdb-plan.v1','catalogue_id':'jpl-sbdb-'+now()[:10],
        'created_utc':now(),'source':API,'signature':SIGNATURE,'fields':fields,'field_metadata':metadata,
        'max_spkid':maximum,'initial_count':count,'page_rows':25000,'estimated_native_json_bytes':estimate,
        'estimated_peak_storage_bytes':4*estimate,'store':str(STORE),'full_precision':True,
        'writer_reserve_gib':20,'physical_free_floor_gib':10,'current_default':'legacy',
        'completeness':'Strict SPK-ID keyset pages through fixed maximum; final single-query ID census compared with all downloaded IDs. Non-atomic time-spanning acquisition; every response has its own receipt.',
        'units':'Native field metadata retained. epoch and tp are Julian dates TDB; a/q/ad are au; angles deg; one-sigma units retained. Nulls remain null. No inferred covariance.',
        'representation':'Measurement database only. Osculating orbital elements are not dated 3D ephemerides. No invented planet positions, shapes or trajectories.',
        'fair_use':'One serial request; cached sealed responses; backoff and application-specific contact User-Agent. No continual repeat query.'}
    guard(STORE,4*estimate);durable_json(WORK/'plan.json',result)
    return result


def validate_page(j,fields,last,maximum):
    if j.get('signature')!=SIGNATURE:raise ValueError('Changed JPL signature')
    if str(j.get('count'))=='0' and not j.get('data') and j.get('fields',fields)==fields:return []
    if j.get('fields')!=fields:raise ValueError('Changed JPL fields')
    rows=j.get('data',[])
    ids=[]
    for row in rows:
        if len(row)!=len(fields):raise ValueError('Truncated JPL measurement row')
        token=str(row[fields.index('spkid')])
        if not re.fullmatch('[0-9]+',token):raise ValueError('Unreviewed non-integer SPK-ID')
        sid=int(token)
        if sid<=last or sid>maximum:raise ValueError('Non-monotonic/out-of-range SPK-ID')
        if ids and sid<=ids[-1]:raise ValueError('Duplicate/non-monotonic native IDs')
        ids.append(sid)
    return ids


def table_for(j,plan):
    fields=plan['fields']
    # Canonical JSON scalars preserve numeric strings vs JSON numbers as well as
    # all decimal digits. Original HTTP bytes also remain sealed independently.
    schema=pa.schema([pa.field(n,pa.string(),metadata={'native_field_json':json.dumps(plan['field_metadata'][n],sort_keys=True),
        'encoding':'JSON scalar string; Arrow null is native JSON null'}) for n in fields],
        metadata={'catalogue_id':plan['catalogue_id'],'source':API,'signature_json':json.dumps(SIGNATURE),
            'full_precision':'true','epoch_policy':'epoch,tp: JD TDB; epoch_mjd: MJD TDB. Native reference/equinox retained.',
            'snapshot_policy':'Time-spanning source measurements, not an atomic epoch or an ephemeris.'})
    def cell(v):
        if v is None:return None
        if isinstance(v,str):return json.encoder.encode_basestring(v)
        if isinstance(v,bool):return 'true' if v else 'false'
        if isinstance(v,(int,Decimal)):return str(v)
        raise ValueError('Unreviewed native JSON cell type; numeric fractions must use exact Decimal parsing')
    arrays=[pa.array([cell(row[i])
                     for row in j['data']],type=pa.string()) for i in range(len(fields))]
    return pa.Table.from_arrays(arrays,schema=schema)


def sealed_product(target,raw,ids,plan):
    """An unchanged verified source/product pair need not be reserialized."""
    proof=target.with_name(target.name+'.json')
    if not target.exists() or not proof.exists():return False
    receipt=json.loads(proof.read_text())
    if not receipt.get('all_values_verified') or receipt['sha256']!=file_sha256(target) or receipt['native_sha256']!=file_sha256(raw):
        raise ValueError('Changed sealed JPL native response/product pair')
    if receipt['rows']!=len(ids) or receipt['first_spkid']!=ids[0] or receipt['last_spkid']!=ids[-1]:
        raise ValueError('Changed sealed JPL identity interval')
    empty=table_for({'data':[]},plan)
    if not pq.read_schema(target).equals(empty.schema,check_metadata=True):
        raise ValueError('Changed sealed JPL units/schema/provenance')
    return True


def registry(plan,products,census=None):
    target=STORE/'catalogue.duckdb.part';target.unlink(missing_ok=True)
    db=duckdb.connect(str(target));paths=[str(p) for p in products]
    db.execute('CREATE VIEW native_json_scalars AS SELECT * FROM read_parquet('+literal(paths[0])+')' if len(paths)==1 else
        'CREATE VIEW native_json_scalars AS SELECT * FROM read_parquet(['+','.join(literal(p) for p in paths)+'])')
    selects=','.join(f'json_extract_string("{n}",\'$\') AS "{n}"' for n in plan['fields'])
    db.execute('CREATE VIEW native_measurements AS SELECT '+selects+' FROM native_json_scalars')
    n,u=db.execute('SELECT count(*),count(DISTINCT spkid) FROM native_measurements').fetchone()
    if n!=u:raise ValueError('Duplicate JPL identities; no silent arbitrary deduplication')
    db.execute('CREATE VIEW catalogue_objects AS SELECT '+literal(plan['catalogue_id'])+' catalogue_id,spkid native_id,* FROM native_measurements')
    classes=dict(db.execute('SELECT class,count(*) FROM native_measurements GROUP BY class').fetchall())
    if census is not None:
        db.register('_census',pa.table({'spkid':pa.array([str(i) for i in census],type=pa.string())}))
        db.execute('CREATE TABLE final_census AS SELECT * FROM _census')
        db.execute('ALTER TABLE final_census ADD PRIMARY KEY(spkid)')
        missing=db.execute('SELECT count(*) FROM final_census c ANTI JOIN native_measurements m USING(spkid)').fetchone()[0]
        extra=db.execute('SELECT count(*) FROM native_measurements m ANTI JOIN final_census c USING(spkid)').fetchone()[0]
        if missing or extra:raise ValueError(f'JPL final identity census mismatch: missing={missing}, extra={extra}; retain native responses for review')
    db.close();target.replace(STORE/'catalogue.duckdb')
    return n,classes


def run():
    p=plan();ready()
    with (WORK/'.runner.lock').open('a+') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if (WORK/'manifest.json').exists():
            m=json.loads((WORK/'manifest.json').read_text())
            if m.get('status')=='verified_complete':return m
        s=session();last=0;products=[];rows=0;page=0
        while True:
            ready();params={'fields':','.join(p['fields']),'sort':'spkid','limit':p['page_rows'],
                'full-prec':'true','sb-cdata':constraint(last,p['max_spkid'])}
            raw=STORE/'responses'/f'{page:05d}.json'
            durable_json(WORK/'status.json',{'phase':'requesting','rows_verified':rows,'last_spkid':last,
                'expected_initial_count':p['initial_count'],'page':page,'updated_utc':now(),'current_default':'legacy'})
            j=query(s,params,raw)
            ids=validate_page(j,p['fields'],last,p['max_spkid'])
            if len(ids)!=min(int(j['count']),p['page_rows']):raise ValueError('JPL returned an incomplete bounded page')
            if not ids:break
            target=STORE/'measurements'/f'{page:05d}.parquet';target.parent.mkdir(exist_ok=True)
            if not sealed_product(target,raw,ids,p):
                table=table_for(j,p)
                temp=target.with_suffix('.parquet.part');pq.write_table(table,temp,compression='zstd')
                if not table.equals(pq.read_table(temp),check_metadata=True):raise ValueError('JPL lexical values/nulls/metadata changed')
                temp.replace(target)
                durable_json(target.with_name(target.name+'.json'),{'rows':len(ids),'first_spkid':ids[0],'last_spkid':ids[-1],
                    'sha256':file_sha256(target),'native_response':str(raw),'native_sha256':file_sha256(raw),'all_values_verified':True})
            products.append(target);rows+=len(ids);last=ids[-1];page+=1
            if len(ids)<p['page_rows']:break
        # A single small response proves end-of-acquisition membership. Never
        # claim atomic orbit solutions across the earlier source responses.
        census=query(s,{'fields':'spkid','sort':'spkid','full-prec':'true','sb-cdata':constraint(maximum=p['max_spkid'])},STORE/'final-census.json')
        ids=[int(r[0]) for r in census['data']]
        if len(ids)!=int(census['count']) or len(set(ids))!=len(ids):raise ValueError('Incomplete final JPL ID census')
        n,classes=registry(p,products,ids)
        m={'format':'starmaps.jpl-sbdb.v1','status':'verified_complete','catalogue_id':p['catalogue_id'],
            'rows':n,'unique_spkids':n,'initial_count':p['initial_count'],'final_census_count':len(ids),
            'fields':len(p['fields']),'pages':len(products),'classes':classes,'verified_utc':now(),
            'database':str(STORE/'catalogue.duckdb'),'products':[str(x) for x in products],
            'all_lexical_values_nulls_and_metadata_verified':True,'identity_census_exact':True,
            'full_precision':True,'atomic_snapshot':False,'orbital_positions_generated':False,
            'current_default':'legacy','physical_free_floor_gib':10}
        durable_json(WORK/'manifest.json',m);durable_json(WORK/'status.json',dict(m,phase='verified_complete'))
        return m


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('command',choices=['plan','run','status']);a=parser.parse_args()
    try:
        if a.command=='plan':print(json.dumps(plan(),indent=2))
        elif a.command=='run':print(json.dumps(run(),indent=2))
        else:print((WORK/'status.json').read_text())
    except ValueError as exc:
        durable_json(WORK/'scientific-review-blocker.json',{'stage':a.command,'error':str(exc),'updated_utc':now(),'native_data_retained':True})
        raise
