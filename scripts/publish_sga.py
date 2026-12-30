#!/usr/bin/env python3
"""Publish every native SGA direction for the Rust catalogue/image browser."""
import json
from pathlib import Path
import sys
import numpy as np
import pyarrow as pa
import pyarrow.ipc as ipc
import pyarrow.parquet as pq

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from starmaps.galactic_acquisition import guard
from starmaps.gaia_async import durable_json
from starmaps.hipparcos_download import file_sha256


def normalized(batch,offset):
    n=batch.num_rows
    col=lambda name:batch.column(batch.schema.get_field_index(name))
    num=lambda name:col(name).cast(pa.float64())
    null=lambda:pa.nulls(n,pa.float64())
    z=np.asarray(num('Z_LEDA').to_numpy(zero_copy_only=False))
    arrays={'native_id':col('SGA_ID').cast(pa.string()),'native_name':col('GALAXY'),
        'native_aliases':col('SGA_GALAXY'),'source_row':pa.array(np.arange(offset,offset+n,dtype=np.uint64)),
        'ra_deg':num('RA'),'dec_deg':num('DEC'),'distance_mpc':null(),'error_mpc':null(),
        'lower_mpc':null(),'upper_mpc':null(),'redshift':pa.array(z,mask=~np.isfinite(z)|(z==-1)),
        'redshift_error':null(),'magnitude':num('MAG_LEDA'),
        'kind':pa.array(np.zeros(n,dtype=np.uint8)),'method':pa.array(np.zeros(n,dtype=np.uint8)),
        'flags':pa.array(np.full(n,1|32,dtype=np.uint16)),
        'native_type':col('MORPHTYPE'),'native_method':pa.array(['SGA supplies no radial distance']*n)}
    units={'ra_deg':'deg','dec_deg':'deg','distance_mpc':'Mpc','error_mpc':'Mpc','lower_mpc':'Mpc','upper_mpc':'Mpc','redshift':'dimensionless','redshift_error':'dimensionless','magnitude':'mag'}
    fields=[]
    for name,array in arrays.items():
        meta={'display_unit':units[name]} if name in units else {}
        if name=='magnitude':meta['band_label']='Heterogeneous HyperLEDA MAG_LEDA (usually B, Vega); use with care'
        fields.append(pa.field(name,array.type,metadata=meta))
    return pa.RecordBatch.from_arrays(list(arrays.values()),schema=pa.schema(fields))


def publish():
    work=ROOT/'datasets/sga-2020';manifest=json.loads((work/'native-manifest.json').read_text())
    if manifest['status']!='verified_native':raise ValueError('SGA is not verified')
    product=next(p for p in manifest['products'] if p['hdu']=='ELLIPSE');source=Path(product['path']);store=source.parent
    guard(store,256*2**20)
    if file_sha256(source)!=product['sha256']:raise ValueError('SGA measurements changed')
    target=store/'render-zstd-v2.arrow';temporary=target.with_suffix('.arrow.part');parquet=pq.ParquetFile(source)
    offset=0;writer=None
    with pa.OSFile(str(temporary),'wb') as sink:
        for batch in parquet.iter_batches(batch_size=32768):
            guard(store,256*2**20);out=normalized(batch,offset)
            if writer is None:
                schema=out.schema.with_metadata({'format':'starmaps.galaxy-render.v1','source':'sga',
                    'native_parquet_path':str(source),'native_parquet_sha256':product['sha256'],
                    'distance_coordinate':'No native SGA radial distances. All native entries are sky-only; linked HECATE measurements are explicitly separate in the illustrated atlas.',
                    'normalization':'Every SGA_ID retained. Z_LEDA=-1 is an unknown selector; unchanged native values remain in source Parquet. No redshift-to-distance conversion.'})
                writer=ipc.new_file(sink,schema,options=ipc.IpcWriteOptions(compression='zstd'))
            writer.write_batch(out.replace_schema_metadata(schema.metadata));offset+=batch.num_rows
        if writer:writer.close()
    if offset!=383620:raise ValueError('Incomplete SGA render publication')
    with ipc.open_file(temporary) as reader:
        offset=0
        for i,batch in enumerate(parquet.iter_batches(batch_size=32768)):
            expected=normalized(batch,offset).replace_schema_metadata(schema.metadata)
            actual=reader.get_batch(i)
            # Nulls remain null; native NaNs outside selector columns are kept.
            for a,b in zip(expected.columns,actual.columns):
                if not a.equals(b):
                    if not pa.types.is_floating(a.type) or not a.is_null().equals(b.is_null()) or not np.array_equal(a.to_numpy(zero_copy_only=False),b.to_numpy(zero_copy_only=False),equal_nan=True):
                        raise ValueError('SGA render value/identity/mask changed')
            offset+=batch.num_rows
    temporary.replace(target)
    part={'path':str(target),'sha256':file_sha256(target),'bytes':target.stat().st_size,'rows':383620,
        'source_parquet':str(source),'source_parquet_sha256':product['sha256'],
        'storage_codec':'zstd','storage_generation':'v2-zstd'}
    result={'source':'sga','label':'Siena Galaxy Atlas 2020 · observed images','parts':[part],
        'records':383620,'galaxy_records':383620,'target_records':383620}
    durable_json(work/'render-source.json',result)
    return result


if __name__=='__main__':print(json.dumps(publish(),indent=2))
