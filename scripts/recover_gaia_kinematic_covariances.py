#!/usr/bin/env python3
"""Recover exact omitted Gaia uncertainty columns by checked HTTP byte ranges."""
import io
import json
import hashlib
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
import threading
import time
import argparse

import numpy as np
import requests
import pyarrow as pa
import pyarrow.parquet as pq

from gaia_diagnostic_io import digest, save, now, guard

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'datasets/gaia-light-diagnostics/kinematic-membership'
FIELDS=['source_id','pmra_error','pmdec_error','parallax_pmra_corr','parallax_pmdec_corr','pmra_pmdec_corr']
CHECK=['pmra','pmdec','parallax','parallax_error']
HTTP_LOCAL=threading.local()


def http_session():
    if not hasattr(HTTP_LOCAL,'session'):
        HTTP_LOCAL.session=requests.Session()
    return HTTP_LOCAL.session


class RangeFile(io.RawIOBase):
    def __init__(self,url,size):
        self.url=url;self.size=size;self.position=0;self.blocks=[];self.receipts=[]
        self.etag=None;self.lock=threading.Lock()
    def readable(self):return True
    def seekable(self):return True
    def tell(self):return self.position
    def seek(self,offset,whence=0):
        self.position=offset if whence==0 else self.position+offset if whence==1 else self.size+offset
        return self.position
    def fetch(self,start,end):
        for attempt in range(5):
            try:
                with http_session().get(self.url,headers={'Range':f'bytes={start}-{end-1}','Accept-Encoding':'identity'},stream=True,timeout=60) as response:
                    assert response.status_code==206,(response.status_code,self.url)
                    assert response.headers['Content-Range']==f'bytes {start}-{end-1}/{self.size}'
                    etag=response.headers.get('ETag')
                    data=response.raw.read(end-start+1)
                    assert len(data)==end-start
                with self.lock:
                    if self.etag is None:self.etag=etag
                    assert self.etag==etag,'Native remote object changed during projection'
                    self.blocks.append((start,end,data))
                    self.receipts.append({'start':start,'end_exclusive':end,'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()})
                return data
            except Exception:
                if attempt==4:raise
                time.sleep(min(2**attempt,10))
    def read(self,size=-1):
        start=self.position;end=min(self.size,start+size) if size>=0 else self.size
        if end<=start:return b''
        for lo,hi,data in self.blocks:
            if lo<=start and end<=hi:
                self.position=end;return data[start-lo:end-lo]
        data=self.fetch(start,end);self.position=end;return data


def recover(job):
    info,targets=job;output=OUT/'covariances'/info['file'];receipt=OUT/'receipts'/(info['file']+'.json')
    requested_rows=len(targets)
    existing=None;previous=None
    if output.exists() and receipt.exists():
        previous=json.loads(receipt.read_text());assert digest(output)==previous['sha256']
        existing=pq.read_table(output);old_ids=existing['source_id'].to_numpy();target_ids=targets['source_id'].to_numpy()
        position=np.searchsorted(old_ids,target_ids);found=position<len(old_ids);found[found]&=old_ids[position[found]]==target_ids[found]
        if found.all():return {'file':info['file'],'rows':len(targets),'reused':True}
        targets=targets.filter(pa.array(~found))
    native_receipt=json.loads(Path(info['path']).with_suffix('.json').read_text());entry=native_receipt['entry']
    reader=RangeFile(entry['url'],entry['bytes']);native=pq.ParquetFile(reader,pre_buffer=False)
    ids=targets['source_id'].to_numpy();assert ids.dtype==np.int64 and np.all(ids[1:]>ids[:-1])
    row_groups=[]
    for rg in range(native.metadata.num_row_groups):
        s=native.metadata.row_group(rg).column(native.schema_arrow.get_field_index('source_id')).statistics
        assert s.has_min_max
        lo=np.searchsorted(ids,s.min);hi=np.searchsorted(ids,s.max,side='right')
        if hi>lo:row_groups.append(rg)
    ranges=[]
    for rg in row_groups:
        for field in FIELDS+CHECK:
            col=native.metadata.row_group(rg).column(native.schema_arrow.get_field_index(field))
            start=min(col.dictionary_page_offset or col.data_page_offset,col.data_page_offset)
            ranges.append([start,start+col.total_compressed_size])
    merged=[]
    for lo,hi in sorted(ranges):
        if merged and lo-merged[-1][1]<=32768 and hi-merged[-1][0]<=16*2**20:
            merged[-1][1]=max(hi,merged[-1][1])
        else:merged.append([lo,hi])
    with ThreadPoolExecutor(max_workers=4) as pool:list(pool.map(lambda p:reader.fetch(*p),merged))
    table=native.read_row_groups(row_groups,columns=FIELDS+CHECK,use_threads=False)
    source_ids=table['source_id'].to_numpy();position=np.searchsorted(source_ids,ids)
    np.testing.assert_array_equal(source_ids[position],ids)
    selected=table.take(pa.array(position))
    for field in CHECK:np.testing.assert_equal(selected[field].to_numpy(),targets[field].to_numpy())
    # Native VO metadata defines the recovered units; field values/types remain native.
    from starmaps.gaia_bulk import native_table
    _,definitions=native_table(selected,FIELDS)
    for field,definition in zip(FIELDS,definitions):
        if field in ['pmra_error','pmdec_error']:assert definition['unit']=='mas.yr**-1',definition
    result=selected.select(FIELDS)
    if existing is not None:
        assert previous['etag']==reader.etag
        result=pa.concat_tables([existing,result]).sort_by('source_id')
        union_ids=result['source_id'].to_numpy();assert np.all(union_ids[1:]>union_ids[:-1])
    guard(OUT);pending=output.with_suffix('.part');pq.write_table(result,pending,compression='zstd');pending.replace(output)
    save(receipt,{'status':'verified','completed_utc':now(),'source_url':entry['url'],
        'native_size_bytes':entry['bytes'],'original_native_md5':entry['md5'],
        'partial_column_projection_not_a_full_file_hash_check':True,'etag':reader.etag,
        'native_retained_projection_sha256':info['sha256'],'source_rows':len(result),
        'exact_ids_and_all_shared_astrometric_columns_equal_retained_native_data':True,
        'fields':FIELDS,'native_definitions':definitions,'ranges':(previous['ranges'] if previous else [])+reader.receipts,
        'wire_bytes':(previous['wire_bytes'] if previous else 0)+sum(r['bytes'] for r in reader.receipts),'sha256':digest(output)})
    return {'file':info['file'],'rows':requested_rows,'wire_bytes':sum(r['bytes'] for r in reader.receipts)}


def cloud_jobs():
    root=ROOT/'datasets/gaia-light-diagnostics/residual-cloud-beams'
    extraction=json.loads((root/'extraction.json').read_text())
    inputs=json.loads((ROOT/'datasets/gaia-light-diagnostics/full-galaxy-prior-render/inputs.json').read_text())
    lookup={f['file']:f for f in inputs['files']}
    for record in extraction['files']:
        t=pq.read_table(root/record['file'],columns=['source_id']+CHECK)
        yield lookup[record['native_file']],t


def candidate_jobs():
    manifest=OUT/'candidate-manifest.json'
    while not manifest.exists():
        print('Waiting for complete spatial candidate manifest',flush=True);time.sleep(20)
    inputs=json.loads((ROOT/'datasets/gaia-light-diagnostics/full-galaxy-prior-render/inputs.json').read_text())
    lookup={f['file']:f for f in inputs['files']}
    for item in json.loads(manifest.read_text())['files']:
        yield lookup[item['native_file']],pq.read_table(OUT/item['file'],columns=['source_id']+CHECK)


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--candidates',action='store_true');args=parser.parse_args()
    completed=[]
    with ThreadPoolExecutor(max_workers=8) as pool:
        # Bound open data and downloaded ranges to six native files at a time.
        jobs=iter(candidate_jobs() if args.candidates else cloud_jobs());pending={}
        for _ in range(8):
            try:job=next(jobs)
            except StopIteration:break
            pending[pool.submit(recover,job)]=job[0]['file']
        while pending:
            future=next(as_completed(pending));pending.pop(future)
            record=future.result();completed.append(record)
            print(len(completed),'native covariance projections;',sum(r['rows'] for r in completed),'source rows',flush=True)
            save(OUT/'covariance-progress.json',{'completed':completed,'updated_utc':now()})
            try:job=next(jobs)
            except StopIteration:continue
            pending[pool.submit(recover,job)]=job[0]['file']
    save(OUT/('candidate-covariance-manifest.json' if args.candidates else 'cloud-covariance-manifest.json'),{'status':'complete','completed_utc':now(),'files':completed,'rows':sum(r['rows'] for r in completed)})


if __name__=='__main__':main()
