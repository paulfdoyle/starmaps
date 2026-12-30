"""Retain complete native Gaia file projections, independently of display quotas."""
import hashlib
import json
import os
from pathlib import Path
import shutil

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from starmaps.catalog_download import utc_now
from starmaps.gaia_async import durable_json
from starmaps.gaia_bulk import VOP, native_table
from starmaps.gaia_bulk_transport import BulkStore, region_bounds
from starmaps.gaia_galaxy import FIELDS, GIB, MIB, require
from starmaps.hipparcos_download import file_sha256

AP_FIELDS=['source_id','distance_gspphot','distance_gspphot_lower','distance_gspphot_upper',
    'teff_gspphot','teff_gspphot_lower','teff_gspphot_upper','logg_gspphot','logg_gspphot_lower',
    'logg_gspphot_upper','mh_gspphot','mh_gspphot_lower','mh_gspphot_upper',
    'spectraltype_espels','flags_espels_spectraltype','spectraltype_espels_processmode']


def centre_first(entries):
    """Reorder an already assigned file queue; no re-sharding or row selection.

    Native HEALPix region directions are prioritised towards l=b=0. Distances
    are not assumed: the Rust join still withholds unusable 3D measurements.
    """
    from astropy_healpix import HEALPix
    from astropy.coordinates import SkyCoord
    from astropy import units as u
    target=SkyCoord(l=0*u.deg,b=0*u.deg,frame='galactic').icrs
    priorities={}
    for region in {e['region'] for e in entries}:
        level=len(region)-1;index=int(region[0],16)*4**level+int(region[1:],4)
        hp=HEALPix(nside=2**level,order='nested');lon,lat=hp.healpix_to_lonlat(index)
        angular=float(SkyCoord(ra=lon,dec=lat,frame='icrs').separation(target).deg)
        contains=int(hp.lonlat_to_healpix(target.ra,target.dec))==index
        priorities[region]=(0 if contains else 1,angular)
    return sorted(entries,key=lambda e:(priorities[e['region']],e['region'],e['bytes'],e['product'],e['path']))


def project(path, target, entry, receipt, guard):
    """All rows, exact native values/nulls/types, with external original VO XML."""
    source=pq.ParquetFile(path);fields=list(FIELDS) if entry['product']=='source' else AP_FIELDS
    native=source.schema_arrow;xml=(native.metadata or {}).get(VOP)
    require(xml is not None,'Missing original VO scientific schema')
    empty=pa.Table.from_batches([],schema=pa.schema([native.field(n) for n in fields],metadata=native.metadata))
    table,definitions=native_table(empty,fields)
    for n in ['ra','dec'] if entry['product']=='source' else ['distance_gspphot','distance_gspphot_lower','distance_gspphot_upper']:
        require(str(table[n].unit)==('deg' if entry['product']=='source' else 'pc'),'Unexpected native unit '+n)
    metadata={'format':'starmaps.native-projection.v1','catalogue':'Gaia','release':'DR4',
        'source_url':entry['url'],'native_vo_xml_sha256':hashlib.sha256(xml).hexdigest(),
        'projection_columns_json':json.dumps(fields),'discarded_columns_json':json.dumps([n for n in native.names if n not in fields])}
    schema_=pa.schema([pa.field(n,native.field(n).type,nullable=native.field(n).nullable,metadata={
        'unit':d['unit'] or '1','native_field_json':json.dumps(d,sort_keys=True)}) for n,d in zip(fields,definitions)],metadata=metadata)
    target=Path(target);target.parent.mkdir(parents=True,exist_ok=True)
    xml_path=target.parent/(hashlib.sha256(xml).hexdigest()+'.xml')
    if not xml_path.exists():xml_path.write_bytes(xml)
    require(file_sha256(xml_path)==hashlib.sha256(xml).hexdigest(),'Changed original VO XML')
    pending=target.with_suffix('.parquet.part');rows=0;previous=None;minimum=None
    lo,hi=region_bounds(entry['region'])
    # Reserve a conservative upper bound for the complete projected output.
    guard(max(source.metadata.serialized_size+16*MIB,int(entry['bytes']*2)))
    with pq.ParquetWriter(pending,schema_,compression='zstd') as writer:
        for batch in source.iter_batches(batch_size=65536,columns=fields):
            data=pa.Table.from_batches([batch]);ids=data['source_id'].to_numpy(zero_copy_only=False)
            require(not data['source_id'].null_count and np.all(ids>=lo) and np.all(ids<hi)
                and np.all(np.diff(ids)>0) and (previous is None or ids[0]>previous),'Duplicate or misplaced native identities')
            minimum=int(ids[0]) if minimum is None else minimum;previous=int(ids[-1]);rows+=len(ids)
            require(shutil.disk_usage(target.parent).free-data.nbytes-4*MIB>=20*GIB,'Archive free-space reserve reached')
            writer.write_table(data.replace_schema_metadata(schema_.metadata).cast(schema_))
    require(rows==source.metadata.num_rows and rows>0,'Incomplete native file')
    verify=pq.ParquetFile(pending)
    require(verify.schema_arrow.equals(schema_,check_metadata=True) and verify.metadata.num_rows==rows,'Projection schema/count mismatch')
    for a,b in zip(source.iter_batches(batch_size=65536,columns=fields),verify.iter_batches(batch_size=65536)):
        require(pa.Table.from_batches([a]).equals(pa.Table.from_batches([b]),check_metadata=False),'Projection changed native values/nulls')
    os.replace(pending,target)
    info={'format':'starmaps.gaia-full-file-projection.v1','status':'verified','verified_utc':utc_now(),
        'entry':entry,'native_receipt':receipt,'rows':rows,'id_min':minimum,'id_max':previous,
        'file':target.name,'bytes':target.stat().st_size,'sha256':file_sha256(target),
        'native_xml':xml_path.name,'columns':fields,'all_native_rows_retained':True}
    durable_json(target.with_suffix('.json'),info)
    return info


def cached_file(entry, roots):
    token=hashlib.sha256(entry['url'].encode()).hexdigest()[:24]
    for root in roots:
        path=Path(root)/'cache'/(token+'.parquet');r=path.with_suffix('.json')
        if path.exists() and r.exists():
            info=json.loads(r.read_text())
            require(info['entry']==entry and path.stat().st_size==entry['bytes'] and file_sha256(path)==info['sha256'],'Changed shared verified raw file')
            return path,info
    return None


def run(root, *, worker=0, workers=2, cap_gib=150, reuse=(), max_files=None):
    root=Path(root).resolve();work=root/f'worker-{worker}';output=work/'retained';output.mkdir(parents=True,exist_ok=True)
    require(workers in (1,2) and 0<=worker<workers and 1<=cap_gib<=360,'Invalid archive allocation')
    import fcntl
    with (work/'.lock').open('w') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        (work/'worker.pid').write_text(str(os.getpid())+'\n')
        store=BulkStore(work/'transport',work=work,output=work/'unused-output',transfer_limit=None,
                        cache_limit=GIB,max_bytes=int(cap_gib*GIB),reserve=20*GIB)
        manifests=store.manifests()
        entries=[e for group in manifests.values() for e in group]
        # Alternate base faces and products early; every official file remains
        # queued. Source/AP projections retain all rows, with no density quota.
        queues={face:sorted([e for e in entries if int(e['region'][0],16)==face],
                            key=lambda e:(e['bytes'],e['product'],e['path'])) for face in range(12)}
        ordered=[queues[f][i] for i in range(max(map(len,queues.values()))) for f in range(12) if i<len(queues[f])]
        assigned=ordered[worker::workers]
        def reusable(e):
            name=hashlib.sha256(e['url'].encode()).hexdigest()[:24]+'.parquet'
            return any((Path(r)/'cache'/name).exists() for r in reuse)
        assigned.sort(key=lambda e:not reusable(e))
        complete=[];done=0
        def publish(phase):
            value={'format':'starmaps.gaia-archive-progress.v1','updated_utc':utc_now(),
                'worker':worker,'pid':os.getpid(),'workers':workers,'phase':phase,'assigned_files':len(assigned),
                'verified_files':len(complete),'verified_rows_by_product':{p:sum(i['rows'] for i in complete if i['entry']['product']==p) for p in manifests},
                'verified_native_input_bytes':sum(i['entry']['bytes'] for i in complete),
                'assigned_native_input_bytes':sum(e['bytes'] for e in assigned),
                'retained_bytes':sum(i['bytes'] for i in complete),'wire_bytes':store.metrics['wire_bytes'],
                'cap_bytes':store.max_bytes,'physical_free_bytes':shutil.disk_usage(root).free,
                'reserve_bytes':store.reserve,'queue_policy':'Galactic-centre angular priority and complete native regions; fixed original disjoint worker assignment; no row selection changes','proofs':[str(output/(i['file'].replace('.parquet','.json'))) for i in complete]}
            durable_json(work/'progress.json',value);return value
        remaining=[]
        # Inventory every sealed result before publishing a counter, even if
        # cached-file availability has changed the processing order on resume.
        for entry in assigned:
            token=hashlib.sha256(entry['url'].encode()).hexdigest()[:24]
            target=output/(entry['product']+'-'+token+'.parquet');proof=target.with_suffix('.json')
            if proof.exists():
                info=json.loads(proof.read_text());require(info['entry']==entry and file_sha256(target)==info['sha256'],'Changed sealed projection')
                complete.append(info)
            else:remaining.append((entry,target))
        publish('resuming')
        targets={e['url']:target for e,target in remaining}
        remaining=[(e,targets[e['url']]) for e in centre_first([e for e,_ in remaining])]
        for entry,target in remaining:
            native=cached_file(entry,reuse)
            if native is None:native=store.download(entry)
            info=project(native[0],target,entry,native[1],store.guard)
            complete.append(info);done+=1
            if native[0].parent==store.root/'cache':
                store.consumed(native[0]);native[0].unlink() # Only after lossless readback and durable proof.
            status=publish('downloading')
            print(json.dumps({k:v for k,v in status.items() if k!='proofs'}),flush=True)
            if max_files is not None and done>=max_files:return status
        if complete:
            status=publish('complete')
        return status
