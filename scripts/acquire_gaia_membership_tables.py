#!/usr/bin/env python3
"""Durable, serial Gaia TAP acquisition for membership-aware diagnostics."""
import argparse
import json
from pathlib import Path
import time
import xml.etree.ElementTree as ET

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import requests
from astropy.io.votable import parse
from astropy.table import Table

from gaia_diagnostic_io import digest, guard, now, save

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'datasets/gaia-light-diagnostics/membership-inputs'
BASE='https://gea.esac.esa.int/tap-server/tap'


def local(element):return element.tag.rsplit('}',1)[-1]


def submit_upload():
    state=OUT/'raw/cluster-crossmatch-submit.json'
    if state.exists():return json.loads(state.read_text())
    query=("WITH targets AS (SELECT DISTINCT x.source_id FROM gaiadr4.dr3_neighbourhood x "
           "JOIN TAP_UPLOAD.members m ON x.dr3_source_id=m.dr3_source_id WHERE x.probable_match='true') "
           "SELECT n.source_id,n.dr3_source_id,n.angular_distance,n.magnitude_difference,"
           "n.proper_motion_propagation,n.probable_match FROM gaiadr4.dr3_neighbourhood n "
           "JOIN targets t ON n.source_id=t.source_id WHERE n.probable_match='true'")
    with (OUT/'cluster-ids-upload.vot').open('rb') as upload:
        response=requests.post(BASE+'/async',data={'REQUEST':'doQuery','LANG':'ADQL','FORMAT':'votable',
            'QUERY':query,'MAXREC':20000000,'RUNID':'starmaps-cluster-crossmatch-20261227',
            'UPLOAD':'members,param:members'},
            files={'members':('members.vot',upload,'application/x-votable+xml')},timeout=120,allow_redirects=False)
    result={'status':response.status_code,'job_url':response.headers.get('Location'),'query':query,
            'maxrec':20000000,'submitted_utc':now(),'body':response.text[:2000],
            'upload_sha256':digest(OUT/'cluster-ids-upload.vot')}
    save(state,result)
    assert response.status_code==303 and result['job_url'], 'Submission not confirmed; inspect saved receipt before any retry'
    duration=requests.post(result['job_url']+'/executionduration',data={'EXECUTIONDURATION':600},timeout=90,allow_redirects=False)
    result['duration_request_status']=duration.status_code
    result['duration_request_body']=duration.text[:1000]
    save(state,result)
    start=requests.post(result['job_url']+'/phase',data={'PHASE':'RUN'},timeout=90,allow_redirects=False)
    assert start.status_code==303
    return result


def retrieve(name,state):
    raw=OUT/'raw'
    extension='.fits' if name.startswith('cloud-') else '.vot'
    path=raw/(name+extension)
    if path.exists():return path
    url=state['job_url']
    assert url.startswith(BASE+'/async/')
    while True:
        response=requests.get(url,timeout=90,headers={'Cache-Control':'no-cache'})
        response.raise_for_status()
        (raw/(name+'-job.xml')).write_bytes(response.content)
        root=ET.fromstring(response.content)
        phase=next(x.text for x in root.iter() if local(x)=='phase')
        print(name,phase,flush=True)
        if phase=='COMPLETED':break
        if phase in ['ERROR','ABORTED']:
            error=requests.get(url+'/error',timeout=90)
            (raw/(name+'-error.xml')).write_bytes(error.content)
            raise RuntimeError(error.text[:1800])
        time.sleep(5)
    result=next(x for x in root.iter() if local(x)=='result')
    result_url=result.attrib['{http://www.w3.org/1999/xlink}href']
    assert result_url.startswith(BASE+'/async/')
    response=requests.get(result_url,stream=True,timeout=120)
    response.raise_for_status()
    pending=path.with_suffix(path.suffix+'.part'); total=0
    with pending.open('wb') as stream:
        for chunk in response.iter_content(2**20):
            total+=len(chunk)
            if total>3*2**30:raise ValueError('Membership response exceeds 3 GiB budget')
            guard(OUT);stream.write(chunk)
    pending.replace(path)
    save(raw/(name+'-download.json'),{'url':result_url,'bytes':total,'sha256':digest(path),
        'completed_utc':now(),'job_url':url,'query':state['query']})
    return path


def convert(name,path,expected=None):
    output=OUT/(name+'.parquet')
    if output.exists():
        print(name,'already converted',pq.ParquetFile(output).metadata.num_rows,flush=True);return
    if path.suffix=='.vot':
        vote=parse(path)
        assert all(info.value!='OVERFLOW' for r in vote.resources for info in r.infos)
        table=vote.get_first_table().to_table()
    else:table=Table.read(path,format='fits',memmap=False)
    if expected is not None:assert len(table)==expected, f'Incomplete catalogue: {len(table)} vs {expected}'
    else:assert len(table)<20000000
    columns={}; fields=[]
    for col in table.colnames:
        name_lower=col.lower(); values=table[col]
        native=np.asarray(values)
        if not native.dtype.isnative:
            native=native.astype(native.dtype.newbyteorder('='))
        columns[name_lower]=pa.array(native,mask=np.ma.getmaskarray(values))
        metadata={b'unit':str(values.unit or '').encode()}
        fields.append(pa.field(name_lower,columns[name_lower].type,metadata=metadata))
    result=pa.Table.from_pydict(columns,schema=pa.schema(fields,metadata={b'source_file':str(path).encode(),
                              b'source_sha256':digest(path).encode(),b'release':b'Gaia DR4'}))
    for id_field in ['source_id']+(['dr3_source_id'] if not name.startswith('cloud-') else []):
        assert result[id_field].type==pa.int64() and result[id_field].null_count==0
    if name.startswith('cloud-'):
        ids=result['source_id'].to_numpy();assert len(np.unique(ids))==len(ids)
        for field in ['distance_gspphot','distance_gspphot_lower','distance_gspphot_upper']:
            assert str(table[next(c for c in table.colnames if c.lower()==field)].unit)=='pc'
    pq.write_table(result,output,compression='zstd')
    save(OUT/(name+'-receipt.json'),{'rows':len(result),'raw_sha256':digest(path),'parquet_sha256':digest(output),
                                   'native_units_and_int64_ids_preserved':True,'converted_utc':now()})
    print(name,'verified',len(result),'rows',flush=True)


def small_job(name,query,upload=None):
    state_path=OUT/'raw'/(name+'-submit.json')
    if state_path.exists():return json.loads(state_path.read_text())
    data={'REQUEST':'doQuery','LANG':'ADQL','FORMAT':'fits' if name.startswith('cloud-') else 'votable',
          'QUERY':query,'MAXREC':2000000,'PHASE':'RUN','RUNID':'starmaps-membership-'+name}
    if upload is None:
        response=requests.post(BASE+'/async',data=data,timeout=120,allow_redirects=False)
    else:
        data['UPLOAD']='members,param:members'
        with upload.open('rb') as stream:
            response=requests.post(BASE+'/async',data=data,files={'members':('members.vot',stream,'application/x-votable+xml')},
                                   timeout=120,allow_redirects=False)
    state={'status':response.status_code,'job_url':response.headers.get('Location'),
           'query':query,'submitted_utc':now(),'body':response.text[:1000]}
    save(state_path,state)
    assert response.status_code==303 and state['job_url'], 'Unconfirmed job; inspect receipt before retrying'
    return state


def combine(parts,destination,expected=None,deduplicate=False):
    import duckdb
    db=duckdb.connect()
    paths=[str(OUT/(name+'.parquet')) for name in parts]
    relation=db.read_parquet(paths)
    if deduplicate:relation=relation.distinct()
    relation.write_parquet(str(destination),compression='zstd')
    n=pq.ParquetFile(destination).metadata.num_rows
    if expected is not None:assert n==expected,(n,expected)
    save(destination.with_suffix('.receipt.json'),{'rows':n,'sha256':digest(destination),'parts':parts,'complete_utc':now()})
    print(destination.name,'complete',n,'rows',flush=True)


def cloud_pages():
    expected=json.loads((OUT/'raw/cloud-data-submit.json').read_text())['expected_rows']
    total=0;last=0;parts=[];index=0
    while total<expected:
        name=f'cloud-page-{index:04d}'
        query=('SELECT TOP 1000000 source_id,probability_lmc,probability_smc,distance_gspphot,'
               'distance_gspphot_lower,distance_gspphot_upper FROM gaiadr4.lmc_smc_members '
               f'WHERE source_id>{last} AND (probability_lmc>=0.9 OR probability_smc>=0.9) ORDER BY source_id')
        state=small_job(name,query)
        convert(name,retrieve(name,state))
        t=pq.read_table(OUT/(name+'.parquet'),columns=['source_id']);ids=t['source_id'].to_numpy()
        assert 0<len(ids)<=1000000 and np.all(ids[1:]>ids[:-1]) and int(ids[0])>last
        total+=len(ids);last=int(ids[-1]);parts.append(name);index+=1
        save(OUT/'cloud-pages-progress.json',{'rows':total,'expected_rows':expected,'last_source_id':last,'parts':parts,'updated_utc':now()})
    combine(parts,OUT/'cloud-data.parquet',expected)


def cluster_pages():
    from astropy.io.votable import writeto
    candidates=pq.read_table(OUT/'cluster-candidates.parquet',columns=['dr3_source_id'])['dr3_source_id'].to_numpy()
    candidates=np.unique(candidates);parts=[]
    for index,start in enumerate(range(0,len(candidates),50000)):
        name=f'cluster-page-{index:04d}'
        upload=OUT/(name+'-upload.vot')
        if not upload.exists():writeto(Table({'dr3_source_id':candidates[start:start+50000]}),str(upload),tabledata_format='binary2')
        query=("WITH targets AS (SELECT DISTINCT x.source_id FROM gaiadr4.dr3_neighbourhood x "
               "JOIN TAP_UPLOAD.members m ON x.dr3_source_id=m.dr3_source_id WHERE x.probable_match='true') "
               "SELECT n.source_id,n.dr3_source_id,n.angular_distance,n.magnitude_difference,"
               "n.proper_motion_propagation,n.probable_match FROM gaiadr4.dr3_neighbourhood n "
               "JOIN targets t ON n.source_id=t.source_id WHERE n.probable_match='true'")
        state=small_job(name,query,upload)
        convert(name,retrieve(name,state));parts.append(name)
        save(OUT/'cluster-pages-progress.json',{'input_ids_accounted':min(start+50000,len(candidates)),
             'total_input_ids':len(candidates),'parts':parts,'updated_utc':now()})
    combine(parts,OUT/'cluster-crossmatch.parquet',deduplicate=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('stage',choices=['cloud','cluster','cloud-pages','cluster-pages']);args=parser.parse_args()
    if args.stage=='cloud':
        state=json.loads((OUT/'raw/cloud-data-submit.json').read_text())
        convert('cloud-data',retrieve('cloud-data',state),state['expected_rows'])
    elif args.stage=='cluster':
        state=submit_upload()
        convert('cluster-crossmatch',retrieve('cluster-crossmatch',state))
    elif args.stage=='cloud-pages':cloud_pages()
    else:cluster_pages()
