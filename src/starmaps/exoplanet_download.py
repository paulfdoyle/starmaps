"""Bounded, auditable NASA confirmed-planet snapshot; no positional host guesses."""
import json
import os
from pathlib import Path
import shutil

import pyarrow as pa
import pyarrow.parquet as pq

from starmaps.catalog_download import utc_now
from starmaps.gaia_download import read_result
from starmaps.gaia_galaxy import native_values, require, GIB, MIB
from starmaps.gaia_async import durable_json
from starmaps.hipparcos_download import file_sha256
from starmaps.tap_client import TapClient

TAP = 'https://exoplanetarchive.ipac.caltech.edu/TAP'


def acquire(output, *, client=None):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    require(shutil.disk_usage(output).free >= 10*GIB+2*GIB, 'Exoplanet snapshot would violate free-space floor')
    client = client or TapClient(TAP, retries=2)

    def fetch(name, query, maxrec=30000, max_bytes=512*MIB):
        path=output/(name+'.vot'); receipt=path.with_suffix('.http.json')
        if not path.exists():
            http=client.sync(query,path,maxrec=maxrec,max_bytes=max_bytes)
            durable_json(receipt,{'query':query,'http':http})
        info=json.loads(receipt.read_text())
        require(info['query']==query and file_sha256(path)==info['http']['sha256'], 'Changed NASA checkpoint')
        return read_result(path)

    schema, _=fetch('columns',"SELECT column_name, datatype, unit, description FROM TAP_SCHEMA.columns WHERE table_name='pscomppars'")
    names=set(map(str,schema['column_name']))
    require({'pl_name','hostname','gaia_dr4_id','hip_name','st_spectype'} <= names, 'NASA host-ID schema changed')
    before,_=fetch('count-before','SELECT COUNT(*) AS n FROM pscomppars')
    count=int(before['n'][0]);require(0<count<=30000,'Unexpected NASA catalogue size; review new bound')
    table,fields=fetch('planets','SELECT * FROM pscomppars',maxrec=count+1)
    after,_=fetch('count-after','SELECT COUNT(*) AS n FROM pscomppars')
    require(len(table)==count==int(after['n'][0]),'NASA counts changed or result incomplete')
    planets=list(map(str,table['pl_name']))
    require(len(set(planets))==count and all(planets),'Duplicate or missing planet identity')
    require(names<=set(table.colnames),'NASA result is missing documented columns')
    arrays=[native_values(table,n) for n in table.colnames]
    arrow=pa.Table.from_arrays(arrays,schema=pa.schema([
        pa.field(n,a.type,metadata={'unit':str(table[n].unit) if table[n].unit else '1',
                                  'native_field_json':json.dumps(f,sort_keys=True)})
        for n,a,f in zip(table.colnames,arrays,fields)],metadata={
            'format':'starmaps.nasa-pscomppars.v1','source_table':'pscomppars','tap_url':TAP,
            'retrieved_utc':utc_now(),'fields_json':json.dumps(fields,sort_keys=True)}))
    target=output/'planets.parquet';temp=target.with_suffix('.parquet.part')
    if not target.exists():
        pq.write_table(arrow,temp,compression='zstd')
        require(arrow.equals(pq.read_table(temp),check_metadata=True),'NASA typed round trip changed values or nulls')
        os.replace(temp,target)
    else:
        require(arrow.equals(pq.read_table(target),check_metadata=True),'Changed NASA typed checkpoint')
    report={'format':'starmaps.exoplanet-snapshot.v1','status':'verified','created_utc':utc_now(),
            'tap_url':TAP,'table':'pscomppars','rows':count,'columns':len(fields),
            'file':target.name,'sha256':file_sha256(target),'bytes':target.stat().st_size,
            'count_before':count,'count_after':int(after['n'][0]),
            'additional_native_columns':sorted(set(table.colnames)-names),
            'limitations':'Confirmed composite planet parameters can use different references. All native reference/error columns retained. Host links require exact release-specific IDs; unmatched hosts remain unlinked.'}
    durable_json(output/'manifest.json',report)
    return report
