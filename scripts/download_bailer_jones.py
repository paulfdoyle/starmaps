#!/usr/bin/env python3
"""Resumable native GAVO distance dump and lossless bounded Parquet importer."""
import argparse
import csv
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
import fcntl
import gzip
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.csv as pcsv
import pyarrow.parquet as pq
import requests

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from starmaps.galactic_acquisition import guard,literal,PROTECTED
from starmaps.gaia_async import durable_json
from starmaps.hipparcos_download import file_sha256
from starmaps.starhorse_download import native_equal

WORK=ROOT/'datasets/bailer-jones-edr3'
STORE=Path('/Volumes/STARMAP/starmaps-data/catalogues/galactic-catalogues/bailer-jones-edr3')
PAGE='https://dc.zah.uni-heidelberg.de/gedr3dist/q/download/form'
MODEL='https://dc.zah.uni-heidelberg.de/__system__/dc_tables/show/tableinfo/gedr3dist.main?alphaOrder=True'
AUTHOR='https://bailer-jones.www3.mpia.de/gedr3_distances.html'
ROWS=1467744818
FIELDS=['source_id','r_med_geo','r_lo_geo','r_hi_geo','r_med_photogeo','r_lo_photogeo','r_hi_photogeo','flag']
TYPES={name:pa.int64() if name=='source_id' else pa.string() if name=='flag' else pa.float64() for name in FIELDS}


def reader(stream):
    result=pcsv.open_csv(stream,read_options=pcsv.ReadOptions(block_size=8*2**20),
        convert_options=pcsv.ConvertOptions(column_types=TYPES,null_values=[''],strings_can_be_null=False))
    if result.schema.names!=FIELDS:raise ValueError('Changed native CSV columns/order')
    return result


def schema():
    return pa.schema([pa.field(name,TYPES[name],metadata={
        'unit':'pc' if name.startswith('r_') else '1',
        'native_csv_column':name,'description':
            'Exact native Gaia EDR3 identifier; no DR4 association' if name=='source_id' else
            'Native string solution-information flag, including leading zeroes and 99; not a quality cut' if name=='flag' else
            'Native distance posterior quantile: 0.158655 / 0.5 / 0.841345; geometric or photogeometric method as named'}) for name in FIELDS],
        metadata={'format':'starmaps.bailer-jones-native.v1','catalogue_id':'bailer-jones2021-gavo-edr3',
        'publication':'10.3847/1538-3881/abd806','source_table':'gedr3dist.main','units_source':MODEL,
        'precision':'Exact numeric values of the original pinned GAVO CSV export; publisher documents a rounded dump. Original gzip retained.',
        'release_warning':'Distance inference is based on Gaia EDR3. Live GAVO metadata labels IDs DR3 and updated its cone join in 2022; this pinned dump is dated 2020. Never infer DR4 equivalence.',
        'sky_positions':'This eight-field dump has no angular coordinates. No XYZ, HEALPix-centre positions or arm membership are fabricated.',
        'flags':'Do not use the solution-information flag alone to filter stars. Native model assumptions, priors and source-type caveats remain.'})


def transfer_offset(response, offset, plan):
    """Validate the pinned response before opening a file for append/truncation."""
    if response.headers.get('ETag') != plan['etag']:
        raise ValueError('Native dump changed version')
    if response.headers.get('Content-Encoding', 'identity') != 'identity':
        raise ValueError('Unexpected HTTP compression layer')
    if response.status_code == 206:
        expected = f'bytes {offset}-{plan["bytes"]-1}/{plan["bytes"]}'
        if response.headers.get('Content-Range') != expected:
            raise ValueError('Incorrect resume range')
    elif response.status_code == 200:
        offset = 0
    else:
        raise ValueError('Unexpected transfer response')
    if int(response.headers.get('Content-Length', -1)) != plan['bytes'] - offset:
        raise ValueError('Incorrect native byte count')
    return offset


def plan():
    guard(WORK);guard(STORE);WORK.mkdir(parents=True,exist_ok=True)
    source={}
    for key,url in [('download-page',PAGE),('datamodel',MODEL),('author',AUTHOR)]:
        r=requests.get(url,timeout=(10,40));r.raise_for_status()
        if len(r.content)>2**20:raise ValueError('Metadata response too large')
        path=WORK/(key+'.html');path.write_bytes(r.content)
        source[key]={'url':url,'sha256':file_sha256(path),'retrieved_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime())}
    text=(WORK/'download-page.html').read_text()
    urls=set(re.findall(r'https?://[^\s<>"\x27]+/gedr3dist\.dump\.gz',text))
    if len(urls)!=1:raise ValueError('No unambiguous publisher-linked dump URL; do not guess')
    url=urls.pop().replace('http://','https://',1)
    r=requests.head(url,timeout=(10,40),allow_redirects=True);r.raise_for_status()
    size=int(r.headers['Content-Length']);etag=r.headers['ETag']
    if not 30*2**30<size<70*2**30:raise ValueError('Changed dump size; review before downloading')
    q=requests.get(url,headers={'Range':'bytes=0-262143','If-Match':etag,'Accept-Encoding':'identity'},timeout=(10,40))
    q.raise_for_status()
    if q.status_code!=206 or q.headers.get('Content-Range')!=f'bytes 0-262143/{size}' or len(q.content)!=262144:
        raise ValueError('Server did not provide the exact bounded metadata probe')
    import zlib
    preview=zlib.decompressobj(31).decompress(q.content)
    lines=preview.splitlines();sample=b'\n'.join(lines[:100])+b'\n'
    test=reader(io.BytesIO(sample));batch=test.read_next_batch()
    if batch.schema.names!=FIELDS or batch.column(0).type!=pa.int64():raise ValueError('Native prefix schema changed')
    (WORK/'native-prefix.csv').write_bytes(sample)
    # No full-size CSV is unpacked. Reserve conservatively for retained gzip,
    # typed products and a bounded global-identity verification spill area.
    peak=3*size+48*2**30;guard(STORE,peak)
    p={'format':'starmaps.bailer-jones-plan.v1','url':url,'final_url':r.url,'bytes':size,'etag':etag,
       'last_modified':r.headers.get('Last-Modified'),'expected_rows':ROWS,'columns':FIELDS,
       'documented_photogeometric_rows':1346621631,'sources':source,'store':str(STORE),
       'conservative_peak_bytes':peak,'writer_reserve_bytes':20*2**30,'physical_floor_bytes':10*2**30,
       'documented_dump_estimate_gib':38,'measured_gib':size/2**30,
       'checksum_limits':'HTTP ETag is a version validator, not a content checksum. No published checksum found; require size/version, gzip CRC, exact native row count, typed roundtrip and global ID uniqueness before publication.'}
    durable_json(WORK/'plan.json',p);return p


def run():
    p=json.loads((WORK/'plan.json').read_text());store=Path(p['store']);guard(store);store.mkdir(parents=True,exist_ok=True)
    raw=store/'gedr3dist.dump.gz';partial=store/'gedr3dist.dump.gz.part'
    started=time.monotonic();wire=0;last=0.
    def stopped():return (WORK/'STOP').exists()
    def status(phase,**extra):
        nonlocal last
        last=time.monotonic();received=raw.stat().st_size if raw.exists() else partial.stat().st_size if partial.exists() else 0
        rate=wire/max(1,last-started)
        durable_json(WORK/'status.json',{'phase':phase,'pid':os.getpid(),'updated_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),
            'downloaded_bytes':received,'total_bytes':p['bytes'],'session_received_bytes':wire,'session_bytes_per_second':rate,
            'transfer_eta_seconds':(p['bytes']-received)/rate if rate>0 else None,'verified_rows':0,
            'internal_free_gib':shutil.disk_usage(ROOT).free/2**30,'external_free_gib':shutil.disk_usage(store).free/2**30,
            'minimum_free_gib':10,'writer_reserve_gib':20,'current_default':'legacy','no_invented_coordinates':True,**extra})
    with (WORK/'.runner.lock').open('a+') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        for path,digest in PROTECTED.items():
            if file_sha256(ROOT/path)!=digest:raise ValueError('Protected Current catalogue changed')
        if (WORK/'manifest.json').exists():return
        attempt=0
        while not raw.exists() and not stopped():
            try:
                guard(store);guard(WORK)
                offset=partial.stat().st_size if partial.exists() else 0
                if offset>p['bytes']:raise ValueError('Partial object exceeds pinned size')
                status('downloading')
                if offset<p['bytes']:
                    h={'If-Match':p['etag'],'Accept-Encoding':'identity'}
                    if offset:h['Range']=f'bytes={offset}-'
                    with requests.get(p['url'],headers=h,stream=True,timeout=(15,60)) as r:
                        r.raise_for_status()
                        offset=transfer_offset(r,offset,p)
                        with partial.open('ab' if offset else 'wb') as stream:
                            for block in r.iter_content(2**20):
                                if stopped():status('stopped');return
                                guard(store,4*2**20);guard(WORK,4*2**20)
                                if offset+len(block)>p['bytes']:raise ValueError('Oversized native transfer')
                                stream.write(block);offset+=len(block);wire+=len(block)
                                if time.monotonic()-last>=2:status('downloading')
                            stream.flush();os.fsync(stream.fileno())
                if partial.stat().st_size!=p['bytes']:raise OSError('Truncated native dump; partial retained')
                partial.replace(raw);durable_json(WORK/'raw-receipt.json',{**p,'sha256':file_sha256(raw)})
            except (requests.RequestException,OSError) as error:
                attempt+=1;delay=min(30*2**min(attempt,4),300)
                status('paused_or_transport_backoff',error=str(error),retry_seconds=delay);time.sleep(delay)
        if stopped():status('stopped');return
        if raw.stat().st_size!=p['bytes']:raise ValueError('Retained native dump has changed size')
        receipt=WORK/'raw-receipt.json'
        if not receipt.exists():
            # Recover a crash between atomic raw-file rename and receipt sealing.
            status('hashing_retained_native_dump')
            durable_json(receipt,{**p,'sha256':file_sha256(raw)})
        else:
            saved=json.loads(receipt.read_text())
            if saved['etag']!=p['etag'] or saved['bytes']!=p['bytes']:
                raise ValueError('Retained native receipt belongs to a different publication')
        output=store/'native-parquet';output.mkdir(exist_ok=True);spill=store/'identity-spill';spill.mkdir(exist_ok=True)
        files=[];parts=[];count=0;held_geo=0;held_photo=0;photo_present=0;chunk_rows=0;part_index=0
        status('decoding_and_verifying_native_gzip')
        def finish_part():
            nonlocal part_index,chunk_rows,parts
            table=pa.Table.from_batches(parts).cast(schema());path=output/f'part-{part_index:04d}.parquet'
            guard(store,table.nbytes*2);guard(WORK)
            receipt=path.with_suffix('.json')
            if path.exists() and receipt.exists():
                previous=json.loads(receipt.read_text())
                if previous['source_etag']!=p['etag'] or file_sha256(path)!=previous['sha256']:
                    raise ValueError('Previously verified processing chunk changed')
                if not native_equal(table,pq.read_table(path)):raise ValueError('Resumed chunk disagrees with native CSV')
            else:
                temp=path.with_suffix('.parquet.part');pq.write_table(table,temp,compression='zstd',row_group_size=262144)
                if not native_equal(table,pq.read_table(temp)):raise ValueError('Native CSV/Parquet values, nulls or metadata differ')
                temp.replace(path)
            info={'path':str(path),'rows':len(table),'sha256':file_sha256(path)}
            durable_json(receipt,{**info,'source_etag':p['etag'],'publication_sealed':False})
            files.append(info)
            part_index+=1;parts=[];chunk_rows=0
        with gzip.open(raw,'rb') as stream:
            for batch in reader(stream):
                if stopped():status('stopped_processing_native_retained');return
                guard(store);guard(WORK)
                ids=batch.column(0)
                if ids.null_count or not bool(np.all(ids.to_numpy()>0)):raise ValueError('Missing/nonpositive native identity')
                photo_present+=len(batch)-batch.column(batch.schema.get_field_index('r_med_photogeo')).null_count
                for names,which in [(('r_lo_geo','r_med_geo','r_hi_geo'),'geo'),(('r_lo_photogeo','r_med_photogeo','r_hi_photogeo'),'photo')]:
                    lo,mid,hi=[batch.column(batch.schema.get_field_index(n)).to_numpy(zero_copy_only=False) for n in names]
                    good=np.isfinite(lo)&np.isfinite(mid)&np.isfinite(hi)&(lo>0)&(lo<=mid)&(mid<=hi)
                    if which=='geo':held_geo+=int((~good).sum())
                    else:held_photo+=int((~good).sum())
                count+=len(batch);parts.append(batch);chunk_rows+=len(batch)
                if count>ROWS:raise ValueError('Native row count exceeds pinned publication')
                if chunk_rows>=5000000:finish_part()
                if time.monotonic()-last>=5:status('decoding_and_verifying_native_gzip',unpublished_rows_processed=count)
            # Reading to EOF above validates the gzip CRC, including all members.
        if parts:finish_part()
        if count!=ROWS:raise ValueError('Incomplete native publication row count')
        if photo_present!=p['documented_photogeometric_rows']:
            raise ValueError('Photogeometric availability differs from the native publication count')
        status('checking_global_native_identity',unpublished_rows_processed=count)
        db=duckdb.connect();db.execute("SET memory_limit='4GB'");db.execute("SET threads=4")
        db.execute('SET temp_directory='+literal(spill));db.execute("SET max_temp_directory_size='48GiB'")
        paths='['+','.join(literal(f['path']) for f in files)+']'
        try:
            # External sort has bounded spill and avoids a billion-key hash table.
            with ThreadPoolExecutor(max_workers=1) as pool:
                future=pool.submit(lambda:db.execute(
                    f'SELECT count(*) FROM (SELECT source_id=LAG(source_id) OVER(ORDER BY source_id) repeated '
                    f'FROM read_parquet({paths})) WHERE repeated').fetchone()[0])
                while True:
                    try:
                        repeated=future.result(timeout=5)
                        break
                    except FutureTimeout:
                        try:
                            guard(store);guard(WORK)
                            if stopped():raise OSError('Stopped during identity verification; native data retained')
                            status('checking_global_native_identity',unpublished_rows_processed=count)
                        except OSError:
                            db.interrupt()
                            try:future.result()
                            except duckdb.Error:pass
                            raise
            distinct=count-repeated
        finally:db.close()
        if distinct!=ROWS:raise ValueError('Duplicate native source identities')
        guard(store);guard(WORK)
        target=WORK/'catalogues.duckdb';temporary=WORK/'catalogues.building.duckdb'
        if temporary.exists():temporary.unlink()
        with duckdb.connect(str(temporary)) as db:
            db.execute(f'CREATE VIEW native_measurements AS SELECT * FROM read_parquet({paths})')
            db.execute("CREATE VIEW catalogue_objects AS SELECT 'bailer-jones2021-gavo-edr3' catalogue_id,source_id FROM native_measurements")
            db.execute("CREATE VIEW distance_estimates AS SELECT source_id,'geometric' method,r_med_geo distance_pc,r_lo_geo lower_pc,r_hi_geo upper_pc,flag FROM native_measurements UNION ALL SELECT source_id,'photogeometric',r_med_photogeo,r_lo_photogeo,r_hi_photogeo,flag FROM native_measurements")
            db.execute('CHECKPOINT')
        os.replace(temporary,target)
        manifest={'format':'starmaps.bailer-jones-native.v1','status':'verified','native_rows':count,'unique_native_ids':distinct,
            'raw_source':json.loads((WORK/'raw-receipt.json').read_text()),'files':files,'units':'pc',
            'held_geometric_estimates':held_geo,'held_photogeometric_estimates':held_photo,
            'native_photogeometric_present_rows':photo_present,
            'documented_photogeometric_rows':p['documented_photogeometric_rows'],'measured_usable_photogeometric_rows':count-held_photo,
            'gzip_crc_checked':True,'all_native_values_roundtrip_exact':True,'source_angular_coordinates_available':False,
            'no_DR4_crossmatch_or_XYZ_invented':True,'current_default':'legacy'}
        durable_json(WORK/'manifest.json',manifest)
        status('complete',verified_rows=count,unique_native_ids=distinct,products=len(files))


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('action',choices=['plan','start','supervise','run','status','stop'])
    action=parser.parse_args().action;WORK.mkdir(exist_ok=True)
    if action=='plan':
        if (WORK/'plan.json').exists():raise ValueError('Pinned plan already exists; preserve it')
        p=plan();print(json.dumps({k:v for k,v in p.items() if k!='sources'},indent=2));return
    if action=='stop':(WORK/'STOP').write_text('User requested stop.\n');return
    if action=='status':
        result=json.loads((WORK/'status.json').read_text())
        with (WORK/'.runner.lock').open('a+') as lock:
            try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);result['runner_running']=False
            except BlockingIOError:result['runner_running']=True
        print(json.dumps(result,indent=2));return
    if (WORK/'STOP').exists():raise ValueError('Explicit STOP marker present')
    if action=='start':
        with (WORK/'.supervisor.lock').open('a+') as lock:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        with (WORK/'runner.log').open('a') as log:
            p=subprocess.Popen([sys.executable,'-u',__file__,'supervise'],cwd=ROOT,stdin=subprocess.DEVNULL,stdout=log,stderr=log,
                start_new_session=True,env=dict(os.environ,OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1'))
        print(json.dumps({'supervisor_pid':p.pid}));return
    if action=='supervise':
        with (WORK/'.supervisor.lock').open('a+') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            while not (WORK/'STOP').exists():
                result=subprocess.run([sys.executable,'-u',__file__,'run'],cwd=ROOT)
                if result.returncode in (0,2):return
                time.sleep(60)
    else:
        try:run()
        except (ValueError,EOFError,gzip.BadGzipFile,pa.ArrowInvalid,duckdb.Error) as error:
            durable_json(WORK/'scientific-review-blocker.json',{'error':str(error),'verified':False})
            print(str(error),flush=True);raise SystemExit(2)


if __name__=='__main__':main()
