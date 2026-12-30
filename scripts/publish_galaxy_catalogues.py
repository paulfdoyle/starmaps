#!/usr/bin/env python3
"""Incremental render cache from sealed galaxy products; never downloads or thins."""
import argparse
from collections import Counter
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sys
import time

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.ipc as ipc
import pyarrow.parquet as pq

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from starmaps.galactic_acquisition import guard
from starmaps.gaia_async import durable_json
from starmaps.hipparcos_download import file_sha256

CONTROL=ROOT/'datasets/extragalactic-render'
STORE=Path('/Volumes/STARMAP/starmaps-data/catalogues/extragalactic-render/v2-zstd')
STORAGE_CODEC='zstd'
SCHEMA_VERSION=1
LOADED_NORMALIZER_SHA256=file_sha256(Path(__file__))
TYPE_LABELS=['G','G_Lens','GPair','GTrpl','QSO','Q_Lens','*','None','Other']
METHOD_LABELS=['Unspecified/native method','Distance-based','Spectroscopic redshift','Photometric redshift','Other redshift/native method']
SKY,DIST,UNRELIABLE,UNRESOLVED,ERROR,QUALITY_UNKNOWN=1,2,4,8,16,32


def ready():
    if (CONTROL/'STOP').exists():raise InterruptedError('Explicit galaxy publisher STOP')
    guard(CONTROL,4*2**20);guard(STORE,128*2**20)


def number(column):
    if pa.types.is_string(column.type) or pa.types.is_large_string(column.type):
        values=[]
        for token in column.to_pylist():
            try:values.append(float(token) if token not in [None,'','-','?'] else None)
            except ValueError:raise ValueError('Unreviewed numeric source token: '+str(token))
        return pa.array(values,type=pa.float64())
    return column.cast(pa.float64())


def normalize(batch,source,offset):
    """Explicit display normalization, retaining raw measurements in source files."""
    n=batch.num_rows
    def field(name):return batch.column(batch.schema.get_field_index(name))
    def num(name):return number(field(name)) if name else pa.nulls(n,pa.float64())
    if source=='ned':
        ids=field('objname').cast(pa.string());types=field('objtype').to_pylist()
        names=['']*n;aliases=['']*n
        ra,dec,d,e=num('ra'),num('dec'),num('DistMpc'),num('DistMpc_unc')
        lo,hi,z,ze,mag=num(None),num(None),num('z'),num('z_unc'),num('m_W1')
        methods=[1 if d=='zIndependent' else 2 if z=='SPEC' else 3 if z=='PHOT' else 4 if d=='Redshift' else 0
                 for d,z in zip(field('DistMpc_method').to_pylist(),field('z_tech').to_pylist())]
        bad=np.asarray(field('z_qual').to_numpy(zero_copy_only=False),dtype=bool)
        unresolved=np.array([v in [None,'','None'] for v in ids.to_pylist()])
        kinds=[0 if t in ['G','G_Lens'] else 1 if t in ['GPair','GTrpl'] else 2 if t in ['QSO','Q_Lens'] else 3 if t=='*' else 4 for t in types]
        source_rows=np.arange(offset,offset+n,dtype=np.uint64)
        native_methods=field('DistMpc_method').to_pylist()
    elif source=='hecate':
        ids=field('PGC').cast(pa.string());types=['G']*n;kinds=[0]*n
        names=field('OBJNAME').to_pylist();aliases=[f'PGC {p}|{name or ""}' for p,name in zip(ids.to_pylist(),field('ID_NED').to_pylist())]
        ra,dec,d,e=num('RA'),num('DEC'),num('D'),num('E_D')
        lo,hi,z,ze,mag=num('D_LO68'),num('D_HI68'),num(None),num(None),num('BT')
        native_methods=field('DMETHOD').to_pylist();methods=[0]*n
        bad=np.zeros(n,dtype=bool);unresolved=np.array([v in [None,''] for v in ids.to_pylist()])
        source_rows=np.arange(offset,offset+n,dtype=np.uint64)
    elif source=='glade':
        ids=field('GLADE+').cast(pa.string());types=field('Type').to_pylist()
        names=[a or b or '' for a,b in zip(field('HyperLEDA').to_pylist(),field('GWGC').to_pylist())]
        aliases=[f'PGC {p}' if p is not None else '' for p in field('PGC').to_pylist()]
        kinds=[0 if t=='G' else 2 if t=='Q' else 4 for t in types]
        ra,dec,d,e=num('RAJ2000'),num('DEJ2000'),num('dL'),num('e_dL')
        lo,hi,z,ze,mag=num(None),num(None),num('zhelio'),num('e_zhelio'),num('Bmag')
        native_methods=[str(v) for v in field('f_dL').to_pylist()]
        methods=[{1:3,2:1,3:2}.get(v,0) for v in field('f_dL').to_pylist()]
        bad=np.zeros(n,dtype=bool);unresolved=np.array([v is None for v in ids.to_pylist()])
        source_rows=np.asarray(field('recno').to_numpy(zero_copy_only=False),dtype=np.uint64)-1
    else:raise ValueError('Unknown galaxy source')
    vals=lambda a:np.asarray(a.to_numpy(zero_copy_only=False),dtype=float)
    r,c,dd,ee=map(vals,[ra,dec,d,e])
    flags=np.zeros(n,dtype=np.uint16)
    flags[np.isfinite(r)&np.isfinite(c)&(r>=0)&(r<360)&(abs(c)<=90)]|=SKY
    valid=np.isfinite(dd)&(dd>0)
    if source=='glade':valid&=np.array([v not in [None,0] for v in field('f_dL').to_pylist()])
    flags[valid]|=DIST;flags[bad]|=UNRELIABLE;flags[unresolved]|=UNRESOLVED
    flags[np.isfinite(ee)&(ee>0)]|=ERROR
    if source!='ned':flags|=QUALITY_UNKNOWN
    arrays={'native_id':ids,'native_name':pa.array(names,type=pa.string()),'native_aliases':pa.array(aliases,type=pa.string()),'source_row':pa.array(source_rows),'ra_deg':ra,'dec_deg':dec,'distance_mpc':d,
        'error_mpc':e,'lower_mpc':lo,'upper_mpc':hi,'redshift':z,'redshift_error':ze,'magnitude':mag,
        'kind':pa.array(kinds,type=pa.uint8()),'method':pa.array(methods,type=pa.uint8()),
        'flags':pa.array(flags),'native_type':pa.array(types,type=pa.string()),
        'native_method':pa.array(native_methods,type=pa.string())}
    native_columns={
        'ned':['ra','dec','DistMpc','DistMpc_unc',None,None,'z','z_unc','m_W1'],
        'hecate':['RA','DEC','D','E_D','D_LO68','D_HI68',None,None,'BT'],
        'glade':['RAJ2000','DEJ2000','dL','e_dL',None,None,'zhelio','e_zhelio','Bmag'],
    }[source]
    numeric_names=['ra_deg','dec_deg','distance_mpc','error_mpc','lower_mpc',
                   'upper_mpc','redshift','redshift_error','magnitude']
    units=['deg','deg','Mpc','Mpc','Mpc','Mpc','dimensionless','dimensionless','mag']
    metadata={}
    for name,native_name,unit in zip(numeric_names,native_columns,units):
        native_meta=dict(batch.schema.field(native_name).metadata or {}) if native_name else {}
        native_meta[b'display_unit']=unit.encode()
        native_meta[b'native_column']=(native_name or 'not supplied').encode()
        metadata[name]=native_meta
    metadata['magnitude'][b'band_label']={'ned':b'WISE W1 (m_W1)',
        'hecate':b'B total (BT)','glade':b'B (Bmag)'}[source]
    schema=pa.schema([pa.field(name,array.type,metadata=metadata.get(name))
                      for name,array in arrays.items()])
    return pa.RecordBatch.from_arrays(list(arrays.values()),schema=schema)


def inputs():
    result=[]
    work=ROOT/'datasets/extragalactic-acquisition'
    for source,key in [('ned','ned-lvs'),('hecate','hecate')]:
        path=work/'verified'/(key+'.json')
        if path.exists():result.append((source,path,json.loads(path.read_text())))
    for path in sorted((ROOT/'datasets/glade-plus/verified').glob('*.json')):
        result.append(('glade',path,json.loads(path.read_text())))
    return result


def publish():
    ready();STORE.mkdir(parents=True,exist_ok=True)
    version=LOADED_NORMALIZER_SHA256
    if file_sha256(Path(__file__))!=version:
        raise RuntimeError('Normalizer changed on disk; restart the publisher before publishing a new generation')
    collections={}
    for source,proofpath,proof in inputs():
        ready();native=Path(proof['path']);digest=proof['sha256']
        if native.stat().st_size!=proof['parquet_bytes']:raise ValueError('Sealed native product size changed')
        key=hashlib.sha256((source+digest+version).encode()).hexdigest()
        target=STORE/(key+'.arrow');receipt=target.with_suffix('.json')
        if target.exists() and receipt.exists():
            record=json.loads(receipt.read_text())
            if target.stat().st_size!=record['bytes']:raise ValueError('Sealed render cache changed')
        else:
            if file_sha256(native)!=digest:raise ValueError('Sealed native product checksum changed')
            temporary=target.with_suffix('.arrow.part');counts=Counter();offset=0;schema=None
            native_parquet=pq.ParquetFile(native)
            with pa.OSFile(str(temporary),'wb') as sink:
                writer=None
                for batch in native_parquet.iter_batches(batch_size=65536):
                    ready();normalized=normalize(batch,source,offset)
                    if writer is None:
                        schema=normalized.schema.with_metadata({'format':'starmaps.galaxy-render.v1','source':source,
                            'native_parquet_path':str(native),'native_parquet_sha256':digest,
                            'distance_coordinate':'Native catalogue distance in Mpc; luminosity distances remain luminosity distances, not comoving radii.',
                            'normalization':'Float64 display values preserve native numeric values; unknowns remain unknown. No cosmology, synthetic galaxies, images or spatial thinning.'})
                        writer=ipc.new_file(sink,schema,options=ipc.IpcWriteOptions(compression=STORAGE_CODEC))
                    writer.write_batch(normalized.replace_schema_metadata(schema.metadata));offset+=batch.num_rows
                    flags=normalized.column(normalized.schema.get_field_index('flags')).to_numpy()
                    kinds=normalized.column(normalized.schema.get_field_index('kind')).to_numpy()
                    counts['records']+=batch.num_rows;counts['galaxy_records']+=int((kinds==0).sum())
                    counts['sky_usable']+=int(((flags&SKY)>0).sum())
                    counts['distance_usable']+=int((((flags&(SKY|DIST))==(SKY|DIST))&((flags&UNRESOLVED)==0)).sum())
                if writer:writer.close()
            if offset!=proof['rows']:raise ValueError('Native/render record completeness mismatch')
            with ipc.open_file(temporary) as reader:
                if not reader.schema.equals(schema,check_metadata=True):raise ValueError('Render schema changed')
                native_batches=native_parquet.iter_batches(batch_size=65536);offset=0
                for i in range(reader.num_record_batches):
                    ready();original=next(native_batches);expected=normalize(original,source,offset)
                    restored=reader.get_batch(i)
                    for j in range(expected.num_columns):
                        a,b=expected.column(j),restored.column(j)
                        if pa.types.is_floating(a.type):
                            if a.null_count!=b.null_count or not a.is_null().equals(b.is_null()) or not np.array_equal(a.to_numpy(zero_copy_only=False),b.to_numpy(zero_copy_only=False),equal_nan=True):raise ValueError('Numeric render value changed')
                        elif not a.equals(b):raise ValueError('Render native identifier/flag/value changed')
                    offset+=original.num_rows
                if next(native_batches,None) is not None:raise ValueError('Source rows omitted')
            temporary.replace(target)
            record={'path':str(target),'sha256':file_sha256(target),'bytes':target.stat().st_size,'rows':offset,
                'source_parquet':str(native),'source_parquet_sha256':digest,'source_proof':str(proofpath),
                'counts':dict(counts),'all_source_records_and_normalized_values_readback_verified':True,
                'storage_codec':STORAGE_CODEC,'storage_generation':'v2-zstd'}
            durable_json(receipt,record)
        collection=collections.setdefault(source,{'source':source,'label':{'ned':'NED-LVS 2026-12-16','hecate':'HECATE v1.1 · complete','glade':'GLADE+ CDS · verified download'}[source],
            'parts':[],'records':0,'galaxy_records':0,'target_records':23181758 if source=='glade' else 2134938 if source=='ned' else 204733})
        collection['parts'].append(record)
        collection['records']+=record['rows'];collection['galaxy_records']+=record['counts']['galaxy_records']
    # Other producers may publish independently reviewed collections (e.g. SGA).
    # Never remove them when refreshing the three sources owned by this writer.
    previous=json.loads((CONTROL/'index.json').read_text()) if (CONTROL/'index.json').exists() else {}
    for collection in previous.get('collections',[]):
        if collection['source'] not in {'ned','hecate','glade'}:
            collections[collection['source']]=collection
    document={'format':'starmaps.galaxy-render-index.v1','normalizer_sha256':version,'storage_codec':STORAGE_CODEC,'collections':list(collections.values()),
        'coordinate_basis':'Native catalogue-distance coordinates, observer-centred equatorial J2000. Mpc radial values are not silently reinterpreted as comoving distances.',
        'default_collection':'ned','current_startup_default':'legacy','no_spatial_thinning':True}
    fingerprint=hashlib.sha256(json.dumps(document,sort_keys=True).encode()).hexdigest();document['fingerprint']=fingerprint
    index=CONTROL/'index.json'
    if not index.exists() or json.loads(index.read_text()).get('fingerprint')!=fingerprint:durable_json(index,document)
    return {c['source']:[c['records'],c['galaxy_records']] for c in document['collections']}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--watch',action='store_true');args=parser.parse_args()
    CONTROL.mkdir(parents=True,exist_ok=True)
    with (CONTROL/'.publisher.lock').open('a+') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        while True:
            try:
                counts=publish();durable_json(CONTROL/'publisher-status.json',{'phase':'watching' if args.watch else 'complete','pid':os.getpid(),'counts_total_and_galaxy':counts,'updated_unix':time.time()})
            except InterruptedError:break
            except Exception as error:
                durable_json(CONTROL/'publisher-status.json',{'phase':'error_previous_cache_retained','error':str(error),'pid':os.getpid(),'updated_unix':time.time()})
                if not args.watch:raise
            if not args.watch:break
            time.sleep(10)
