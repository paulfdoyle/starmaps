#!/usr/bin/env python3
"""Checkpointed complete CDS BINARY2 exports with native cluster/star identities."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import fcntl
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from urllib.parse import urlencode

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import requests
from astropy.coordinates import SkyCoord
from astropy import units as u
from astropy.io import fits
from astropy.io.votable import parse
from astropy.table import Table
from bs4 import BeautifulSoup

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from starmaps.gaia_async import durable_json
from starmaps.galactic_acquisition import guard,literal,array_native,PROTECTED
from starmaps.hipparcos_download import file_sha256
from starmaps.starhorse_download import native_equal
from starmaps.tap_client import TapClient

WORK=ROOT/'datasets/hunt-reffert2024'
STORE=Path('/Volumes/STARMAP/starmaps-data/catalogues/galactic-catalogues/hunt-reffert2024')
BASE='https://vizier.cfa.harvard.edu'
CAT='J/A+A/686/A42'
EXPECTED={'clusters':7167,'members':1291929,'crossma':29956}
FITS_ALIASES={'Mass2_5':'Mass2.5','Mass97_5':'Mass97.5'}
SOURCE_ALIASES={'RAdeg':'RA_ICRS','DEdeg':'DE_ICRS','e_RAdeg':'e_RA_ICRS','e_DEdeg':'e_DE_ICRS'}


def now():return datetime.now(timezone.utc).isoformat()


def ensure_running():
    if (WORK/'STOP').exists():raise OSError('Explicit STOP marker present')
    if (WORK/'scientific-review-blocker.json').exists():raise OSError('Scientific review blocker is present')


def canonical_fits_table(path):
    # This bounded benchmark needs FITS-standard NaN null masks. Astropy's
    # memmap mode disables that invalid-value masking optimization.
    table=Table.read(path,format='fits',memmap=False)
    for original,target in FITS_ALIASES.items():
        if original in table.colnames:table.rename_column(original,target)
    return table


def validate_member_records(table,start,end):
    records=np.asarray(table['recno'])
    if not np.array_equal(np.sort(records),np.arange(start,end+1)):
        raise ValueError('Missing, duplicate or out-of-range transport record locators')
    gaia=table['GaiaDR3']
    if gaia.dtype.itemsize!=8 or gaia.dtype.kind not in 'iu' or np.ma.getmaskarray(gaia).any() or np.any(gaia<=0):
        raise ValueError('Exact positive Gaia DR3 int64 identities required')
    probability=table['Prob'];known=~np.ma.getmaskarray(probability);values=np.asarray(probability)[known]
    if not np.all(np.isfinite(values)&(values>=0)&(values<=1)):
        raise ValueError('Native membership probability outside valid range')


def verify_directions(table,schema):
    """Check axes separately, respecting the source's coarse cluster latitude.

    Cluster GLAT uses the CDS E10.3 display encoding (precision E3), and its
    stored float32 values have four significant figures. An unconditional
    one-arcsecond test rejects valid quantization. This is an encoding check,
    never a new observational uncertainty or a change to native coordinates.
    """
    columns={f['name']:f for f in schema}
    ra,dec,l,b=[np.asarray(table[n],dtype=float) for n in ['RA_ICRS','DE_ICRS','GLON','GLAT']]
    finite=np.isfinite(ra)&np.isfinite(dec)&np.isfinite(l)&np.isfinite(b)
    calculated=SkyCoord(ra=ra[finite]*u.deg,dec=dec[finite]*u.deg,frame='icrs').galactic
    measured=[abs((l[finite]-calculated.l.deg+180)%360-180)*np.cos(np.deg2rad(b[finite]))*3600,
              abs(b[finite]-calculated.b.deg)*3600]
    bounds=[]
    for name in ['GLON','GLAT']:
        field=columns[name];precision=str(field.get('precision') or '')
        native=np.asarray(table[name])[finite]
        if precision.startswith('E'):
            # CDS Ew.p is a mantissa with p decimal places. Validate the
            # actual four-significant-figure GLAT encoding against ICRS.
            exponent=np.floor(np.log10(np.maximum(abs(native),np.finfo(float).tiny)))
            half_step=.5*10.**(exponent-int(precision[1:]))*3600
        else:
            half_step=.5*10**(-int(precision.lstrip('F')))*3600 if precision else 0.
        binary_roundoff=abs(np.spacing(native)).astype(float)*3600
        bounds.append(np.maximum(1.,half_step+binary_roundoff+1e-4))
    if any(not np.all(error<=bound) for error,bound in zip(measured,bounds)):
        raise ValueError('Native coordinate axes disagree beyond source encoding precision')
    separation=np.hypot(*measured)
    return {'max_separation_arcsec':float(separation.max(initial=0)),
            'max_longitude_axis_error_arcsec':float(measured[0].max(initial=0)),
            'max_latitude_axis_error_arcsec':float(measured[1].max(initial=0)),
            'GLAT_native_precision_descriptor':columns['GLAT'].get('precision'),
            'allowance_is_encoding_precision_not_measurement_error':True}


def compare_serializers(xml_table,fits_table,fields):
    """Require exact binary values, types and explicit null masks.

    BINARY2 fixed-width strings retain padding that the FITS reader removes.
    Only that structural right-padding is ignored for this format comparison;
    native source files and imported BINARY2 values remain unchanged.
    """
    if xml_table.colnames!=fits_table.colnames or len(xml_table)!=len(fits_table):
        raise ValueError('Different serializer schema or comparison identities')
    diagnostics={}
    for field in fields:
        name=field.name
        a,b=[array_native(t[name]) for t in [xml_table,fits_table]]
        if a.type!=b.type or not a.is_null().equals(b.is_null()):
            raise ValueError('Serializer native type/null mismatch: '+name)
        if str(xml_table[name].unit)!=str(fits_table[name].unit):
            raise ValueError('Serializer native unit mismatch: '+name)
        if pa.types.is_string(a.type):
            a,b=[pa.array([v.rstrip(' ') if v is not None else None for v in x.to_pylist()],type=pa.string()) for x in [a,b]]
        if not native_equal(pa.table({name:a}),pa.table({name:b})):
            raise ValueError('Exact binary serializer value mismatch: '+name)
        diagnostics[name]={'native_type':str(a.type),'nulls':a.null_count,'binary_values_exact':True}
    return diagnostics


def verify_relationships(db, review=None):
    """Require member parents; retain reviewed unresolved literature references.

    The native crossmatch table also describes detections outside the released
    cluster table. Its unresolved IDs must never be treated as valid joins, nor
    replaced by guessed cluster identities. A pinned row-by-row review permits
    preserving those source records with an explicit unresolved status.
    """
    count, unique = db.execute('SELECT count(*),count(DISTINCT ID) FROM native_clusters').fetchone()
    if count != unique:
        raise ValueError('Duplicate native cluster IDs')
    foreign = db.execute('SELECT count(*) FROM native_members m LEFT JOIN native_clusters c USING(ID) WHERE c.ID IS NULL').fetchone()[0]
    if foreign:
        raise ValueError('Native member relationship points to a missing cluster')
    mismatched = db.execute('SELECT count(*) FROM native_members m JOIN native_clusters c USING(ID) WHERE m.Name<>c.Name').fetchone()[0]
    if mismatched:
        raise ValueError('Native member/cluster names disagree for explicit IDs')
    unresolved = [dict(zip(['recno', 'ID'], row)) for row in db.execute(
        'SELECT m.recno,m.ID FROM native_crossma m LEFT JOIN native_clusters c USING(ID) '
        'WHERE m.ID IS NOT NULL AND c.ID IS NULL ORDER BY m.recno').fetchall()]
    if unresolved and (review is None or unresolved != review.get('unresolved_crossmatch_references')):
        raise ValueError('Unreviewed native literature references to absent clusters')
    db.execute("""CREATE VIEW crossmatch_relationships AS
        SELECT m.*,c.ID resolved_native_cluster_id,
          CASE WHEN m.ID IS NULL THEN 'native_no_match'
               WHEN c.ID IS NULL THEN 'unresolved_native_reference'
               ELSE 'resolved_native_cluster' END relationship_status
        FROM native_crossma m LEFT JOIN native_clusters c USING(ID)""")
    return {'native_cluster_ids_unique': True,
            'member_parent_and_name_checks_passed': True,
            'crossmatch_rows_by_relationship': dict(db.execute(
                'SELECT relationship_status,count(*) FROM crossmatch_relationships GROUP BY 1').fetchall()),
            'unresolved_native_crossmatch_rows': len(unresolved),
            'unresolved_native_crossmatch_ids': len({row['ID'] for row in unresolved}),
            'unresolved_references_used_as_resolved_joins': False,
            'all_crossmatch_parent_references_resolve': not unresolved}


def make_plan():
    guard(WORK);guard(STORE,8*2**30)
    raw=WORK/'raw';probes=json.loads((WORK/'probes.json').read_text())
    benchmark=raw/'members-binary2-benchmark.vot'
    if b'<BINARY2' not in benchmark.read_bytes():raise ValueError('Explicit BINARY2 null flags required')
    native=parse(benchmark).get_first_table()
    a=native.to_table(use_names_over_ids=True);b=canonical_fits_table(raw/'members-typed-benchmark.fits')
    a.sort('Seq');b.sort('Seq')
    if not np.array_equal(a['Seq'],b['Seq']) or len(a)!=10000:raise ValueError('Different benchmark record sets')
    comparison=compare_serializers(a,b,native.fields)
    receipts={fmt:json.loads((raw/name).read_text())['http'] for fmt,name in [
        ('binary2','members-binary2-benchmark.vot.http.json'),('fits','members-typed-benchmark.fits.http.json')]}
    if receipts['binary2']['elapsed_seconds']>=receipts['fits']['elapsed_seconds']:
        raise ValueError('BINARY2 route did not benchmark faster; review before switching')
    durable_json(WORK/'verified-format-benchmark.json',{'matched_native_Seq_rows':len(a),
        'native_id_types_units_null_masks_and_binary_values_exact':True,
        'structural_string_padding_exception':'Only right-padding of fixed-width binary character arrays differs between readers; original files and imported values are preserved.',
        'column_diagnostics':comparison,'receipts':receipts,'chosen_format':'BINARY2',
        'limits':'One bounded timing measurement, not a guarantee of full-transfer speed. ASCII rounds some values and BINARY1 lacks explicit floating null flags; neither is used as the binary-fidelity reference.'})
    # Partition by the indexed VizieR row locator for transport only. It never
    # becomes a star identity. Check the advertised last record against source.
    params={'-source':CAT+'/members','-out':'recno,Seq','recno':str(EXPECTED['members']),'-out.max':'2'}
    last=raw/'last-native-record.vot'
    if not last.exists():
        receipt=TapClient(BASE,timeout=60,retries=1).download(BASE+'/viz-bin/votable?'+urlencode(params),last,max_bytes=2**20)
        durable_json(last.with_suffix('.vot.http.json'),{'params':params,'http':receipt})
    endpoint=parse(last).get_first_table().to_table(use_names_over_ids=True)
    if len(endpoint)!=1 or int(endpoint['recno'][0])!=EXPECTED['members']:
        raise ValueError('Source record domain does not match the advertised parent')
    bounds=[1,EXPECTED['members']]
    document=json.loads((raw/'cds-catalogue.json').read_text())['hits']['hits'][0]['_source']
    html=BeautifulSoup((raw/'vizier-tables.html').read_text(),'html.parser').get_text(' ',strip=True)
    jobs=[]
    for probe in probes:
        name=probe['table'];expected=EXPECTED[name]
        if f'({expected} rows)' not in html:raise ValueError('Changed native table row inventory')
        parsed=parse(raw/(name+'-probe.vot')).get_first_table()
        wanted=[SOURCE_ALIASES.get(c['name'],c['name']) for t in document['tables'] if t['name']==name+'.dat' for c in t['columns']]+['recno']
        if [f.name for f in parsed.fields]!=wanted:raise ValueError('Missing or changed native fields')
        schema=[{'name':f.name,'datatype':f.datatype,'arraysize':f.arraysize,
                 'unit':str(f.unit) if f.unit is not None else None,'description':f.description,
                 'precision':f.precision,'width':f.width,'ucd':f.ucd} for f in parsed.fields]
        ranges=[(None,None,expected)] if name!='members' else [(start,min(start+250000-1,expected),min(250000,expected-start+1)) for start in range(1,expected+1,250000)]
        for start,end,count in ranges:
            key=name if start is None else f'members-{start:07d}-{end:07d}'
            params={**probe['params'],'-out.max':str(count+1),'-out.form':'bin2_64'}
            if start is not None:params['recno']=f'{start}..{end}'
            cap=int((probe['row_bytes']+math.ceil(len(schema)/8))*(count+1)*1.6+256*1024)
            jobs.append({'key':key,'table':name,'rows':count,'range':[start,end],
                         'params':params,'row_bytes':probe['row_bytes'],'byte_cap':cap,
                         'schema':schema,'fits_extname':'J_A_A_686_A42_'+name,
                         'fits_columns':list(fits.getdata(raw/(name+'-probe.fits'),1).names)})
    total=sum(j['byte_cap'] for j in jobs)
    plan={'format':'starmaps.hunt-reffert-plan.v1','created_utc':now(),'source_table':CAT,
          'cds_revision':document['archive_date_update'],'source_metadata_sha256':file_sha256(raw/'cds-catalogue.json'),
          'store':str(STORE),'jobs':jobs,'max_native_bytes':total,'working_reserve_bytes':20*2**30,
          'conservative_peak_bytes':8*2**30,'native_member_record_locator_bounds':bounds,
          'transport':'Complete BINARY2 exports, checkpointed by verified indexed record-locator intervals; explicit null flags and native numeric precision are preserved. Dynamic exports are not safely byte-resumable; never append an unversioned Range response. At most two requests concurrently.',
          'route_review':'Publisher-linked Google Drive desktop/mobile return404; anonymous CDS FTP times out and native HTTP files return404 (known Hipparcos mirror control succeeds). The documented ASU BINARY2 route is faster than FITS in the matched benchmark and preserves all binary values/null flags exactly; no ASCII rounding tolerance is used.',
          'current_default':'legacy','no_Gaia_DR4_association_or_cluster_distance_fill':True}
    durable_json(WORK/'plan.json',plan);return plan


def download(job,store):
    ensure_running()
    path=store/(job['key']+'.vot');receipt_path=path.with_suffix('.vot.http.json')
    if path.exists() and receipt_path.exists():
        receipt=json.loads(receipt_path.read_text())
        if receipt['params']!=job['params'] or receipt['sha256']!=file_sha256(path):raise ValueError('Retained native BINARY2 export changed')
        return path,receipt
    partial=path.with_suffix('.vot.part')
    url=BASE+'/viz-bin/votable?'+urlencode(job['params'])
    for attempt in range(3):
        ensure_running()
        try:
            guard(store,job['byte_cap']);guard(WORK,2**20)
            progress=WORK/'transfers'/(job['key']+'.json')
            durable_json(progress,{'phase':'requesting','updated_utc':now(),'bytes':0,'byte_cap':job['byte_cap']})
            with requests.get(url,headers={'Accept-Encoding':'identity'},stream=True,timeout=(15,60)) as response:
                response.raise_for_status()
                if response.status_code!=200 or response.headers.get('Content-Encoding','identity')!='identity':raise ValueError('Expected complete identity-encoded BINARY2 export')
                length=response.headers.get('Content-Length')
                if length and int(length)>job['byte_cap']:raise ValueError('Export exceeds measured FITS bound')
                size=0;started=time.monotonic();last=started
                with partial.open('wb') as stream:
                    for block in response.iter_content(2**20):
                        ensure_running()
                        guard(store,2**20);guard(WORK,2**20)
                        size+=len(block)
                        if size>job['byte_cap']:raise ValueError('Oversized binary export')
                        stream.write(block)
                        if time.monotonic()-last>3:
                            durable_json(progress,{'phase':'downloading','updated_utc':now(),'bytes':size,
                                'byte_cap':job['byte_cap'],'session_bytes_per_second':size/max(1,time.monotonic()-started)})
                            last=time.monotonic()
                    stream.flush();os.fsync(stream.fileno())
                if length and size!=int(length):raise OSError('Truncated HTTP response')
                receipt={'url':url,'params':job['params'],'final_url':response.url,'retrieved_utc':now(),
                         'bytes':size,'elapsed_seconds':time.monotonic()-started,'http_status':response.status_code,
                         'headers':dict(response.headers),'sha256':file_sha256(partial)}
            partial.replace(path);durable_json(receipt_path,receipt)
            durable_json(progress,{'phase':'download_complete','updated_utc':now(),'bytes':size})
            return path,receipt
        except requests.RequestException as error:
            durable_json(WORK/'transfers'/(job['key']+'.json'),{'phase':'transport_backoff','updated_utc':now(),
                'attempt':attempt+1,'error':str(error),'retry_seconds':10*(attempt+1) if attempt<2 else None})
            if attempt==2:raise
            time.sleep(10*(attempt+1))


def convert(job,store):
    ensure_running()
    proof=WORK/'verified'/(job['key']+'.json')
    if proof.exists():
        result=json.loads(proof.read_text())
        if Path(result['path']).stat().st_size!=result['parquet_bytes']:raise ValueError('Sealed native product changed size')
        return result
    path,receipt=download(job,store)
    with path.open('rb') as source:
        prefix=source.read(256*1024)
    if b'<BINARY2' not in prefix:raise ValueError('Source did not provide explicit BINARY2 encoding')
    from starmaps.starhorse_download import read_asu
    table,source_fields=read_asu(path,catalogue=CAT+'/'+job['table'],ivoid='ivo://cds.vizier/j/a+a/686/a42')
    names=[f['name'] for f in job['schema']]
    if len(table)!=job['rows'] or table.colnames!=names:raise ValueError('Incomplete native table or field mapping')
    for field,actual_field in zip(job['schema'],source_fields):
        if any(actual_field[k]!=field[k] for k in ['name','datatype','arraysize','unit']):
            raise ValueError('Changed native field type, width or unit')
        actual=str(table[field['name']].unit) if table[field['name']].unit is not None else None
        if actual!=field['unit']:raise ValueError('Changed native units: '+field['name'])
    if job['table']=='members':
        validate_member_records(table,*job['range'])
    out=store/(job['key']+'.parquet');temp=out.with_suffix('.parquet.part');writer=None;schema=None
    max_direction_error=0.
    try:
        for offset in range(0,len(table),32768):
            ensure_running()
            guard(store,128*2**20);guard(WORK,2**20)
            chunk=table[offset:offset+32768];arrays=[array_native(chunk[name]) for name in names]
            if schema is None:
                fields=[pa.field(name,array.type,metadata={'source_field_json':json.dumps(field,sort_keys=True),
                        'native_unit_json':json.dumps(field['unit']),
                        'native_source_column':name,'original_cds_index_column':next((k for k,v in SOURCE_ALIASES.items() if v==name),name)})
                        for name,array,field in zip(names,arrays,job['schema'])]
                schema=pa.schema(fields,metadata={'catalogue_id':'hunt-reffert2024-cds20241106',
                    'source_table':CAT+'/'+job['table'],'publication_doi':'10.1051/0004-6361/202348662',
                    'source_receipt_json':json.dumps(receipt,sort_keys=True),'native_asu_metadata_json':json.dumps(table.meta,sort_keys=True),
                    'reference_epoch':'ICRS at epoch2016.0 as labelled by native catalogue; no propagation.',
                    'identity':'Cluster IDs, Gaia DR3 source IDs and repeated membership associations are separate. No DR4 equivalence assumed.',
                    'distance':'Native cluster distance percentiles are pc and remain cluster measurements. No cluster distance is copied into missing individual-star measurements.',
                    'age':'Native logarithmic age values and all percentiles retained; log(yr) is not interpreted as a linear year value.'})
                writer=pq.ParquetWriter(temp,schema,compression='zstd')
            arrow=pa.Table.from_arrays(arrays,schema=schema);writer.write_table(arrow)
            if job['table'] in ['clusters','members']:
                check=verify_directions(chunk,job['schema'])
                max_direction_error=max(max_direction_error,check['max_separation_arcsec'])
    finally:
        if writer:writer.close()
    restored=pq.ParquetFile(temp)
    if restored.metadata.num_rows!=len(table):raise ValueError('Converted row count differs')
    for index,batch in enumerate(restored.iter_batches(batch_size=32768)):
        chunk=table[index*32768:(index+1)*32768]
        original=pa.Table.from_arrays([array_native(chunk[n]) for n in names],schema=schema)
        if not native_equal(original,pa.Table.from_batches([batch])):raise ValueError('BINARY2/Parquet native values, widths, nulls or metadata changed')
    temp.replace(out)
    result={'key':job['key'],'table':job['table'],'rows':len(table),'columns':len(names),'path':str(out),
            'sha256':file_sha256(out),'parquet_bytes':out.stat().st_size,'native_receipt':receipt,
            'max_direction_error_arcsec':max_direction_error,'verified_utc':now()}
    durable_json(proof,result);return result


def run():
    ensure_running()
    guard(STORE,8*2**30);guard(WORK);STORE.mkdir(parents=True,exist_ok=True)
    (WORK/'verified').mkdir(exist_ok=True);(WORK/'transfers').mkdir(exist_ok=True)
    plan=json.loads((WORK/'plan.json').read_text())
    if file_sha256(WORK/'raw/cds-catalogue.json')!=plan['source_metadata_sha256']:raise ValueError('Pinned source metadata changed')
    with (WORK/'.runner.lock').open('a+') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if (WORK/'manifest.json').exists():return
        for path,digest in PROTECTED.items():
            if file_sha256(ROOT/path)!=digest:raise ValueError('Protected Current catalogue changed')
        products=[]
        durable_json(WORK/'status.json',{'phase':'starting','pid':os.getpid(),'updated_utc':now(),
            'planned_chunks':len(plan['jobs']),'verified_chunks':0,'current_default':'legacy'})
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures={pool.submit(convert,job,STORE):job for job in plan['jobs']}
            for future in as_completed(futures):
                try:products.append(future.result())
                except ValueError as error:
                    durable_json(WORK/'scientific-review-blocker.json',{'error':str(error),'updated_utc':now(),'verified':False})
                    for other in futures:other.cancel()
                    raise
                durable_json(WORK/'status.json',{'phase':'acquiring_and_verifying','updated_utc':now(),
                    'pid':os.getpid(),
                    'verified_chunks':len(products),'planned_chunks':len(plan['jobs']),
                    'verified_rows_by_table':dict(Counter({name:sum(p['rows'] for p in products if p['table']==name) for name in EXPECTED})),
                    'native_bytes_sealed':sum(p['native_receipt']['bytes'] for p in products),'current_default':'legacy'})
        products.sort(key=lambda p:p['key']);paths={name:[p['path'] for p in products if p['table']==name] for name in EXPECTED}
        for name,count in EXPECTED.items():
            if sum(p['rows'] for p in products if p['table']==name)!=count:raise ValueError('Incomplete aggregate catalogue table')
        target=WORK/'catalogues.building.duckdb'
        ensure_running()
        if target.exists():target.unlink()
        with duckdb.connect(str(target)) as db:
            db.execute("SET memory_limit='2GB'")
            for name,files in paths.items():
                db.execute(f'CREATE VIEW native_{name} AS SELECT * FROM read_parquet(['+','.join(literal(f) for f in files)+'])')
            review_path=WORK/'review/relationship-resolution.json'
            review=json.loads(review_path.read_text()) if review_path.exists() else None
            relationships=verify_relationships(db,review)
            unique_clusters=db.execute('SELECT count(*) FROM native_clusters').fetchone()[0]
            db.execute("CREATE VIEW catalogue_objects AS SELECT DISTINCT 'hunt-reffert2024-cds20241106' catalogue_id,GaiaDR3 native_gaia_dr3_source_id FROM native_members")
            db.execute('CREATE VIEW membership_measurements AS SELECT GaiaDR3 native_gaia_dr3_source_id,ID native_cluster_id,Prob,inrj,inrt,Seq FROM native_members')
            db.execute('CREATE VIEW cluster_distance_measurements AS SELECT ID native_cluster_id,dist16 lower_pc,dist50 distance_pc,dist84 upper_pc FROM native_clusters')
            stars=db.execute('SELECT count(*) FROM catalogue_objects').fetchone()[0]
            association_duplicates=db.execute('SELECT count(*) FROM (SELECT ID,GaiaDR3,count(*) n FROM native_members GROUP BY ALL) WHERE n>1').fetchone()[0]
            n_differences=db.execute('SELECT count(*) FROM native_clusters c LEFT JOIN (SELECT ID,count(*) n FROM native_members GROUP BY ID) m USING(ID) WHERE c.N<>coalesce(m.n,0)').fetchone()[0]
            types=dict(db.execute('SELECT Type,count(*) FROM native_clusters GROUP BY Type').fetchall())
            db.execute('CHECKPOINT')
        target.replace(WORK/'catalogues.duckdb')
        manifest={'status':'verified_native_measurements','verified_utc':now(),'products':products,
            'rows_by_table':EXPECTED,'unique_native_gaia_dr3_sources':stars,'cluster_objects':unique_clusters,
            'duplicate_native_association_pairs':association_duplicates,'native_N_vs_member_count_differences_for_review':n_differences,
            'native_cluster_type_counts':types,'native_relationship_checks':relationships,
            'relationship_review':str(review_path.relative_to(ROOT)) if review_path.exists() else None,
            'units_nulls_types_all_native_values_roundtrip_exact':True,
            'member_distances_filled_from_clusters':False,'gaia_dr4_crossmatch_or_rendering_performed':False,
            'current_default':'legacy','limits':'Catalogue star identities overlap other Gaia catalogues. Cluster centres, native distance/age estimates and repeated memberships remain separate; no inferred stars or structural fill.'}
        durable_json(WORK/'manifest.json',manifest)
        durable_json(WORK/'status.json',{'phase':'complete','updated_utc':now(),'unique_native_gaia_dr3_sources':stars,
            'membership_measurements':EXPECTED['members'],'cluster_objects':unique_clusters,'current_default':'legacy'})


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('action',choices=['plan','start','run','status','stop'])
    action=parser.parse_args().action
    if action=='plan':
        if (WORK/'plan.json').exists():raise ValueError('Pinned plan already exists')
        result=make_plan();print(json.dumps({k:v for k,v in result.items() if k!='jobs'},indent=2))
    elif action=='status':
        result=json.loads((WORK/'status.json').read_text()) if (WORK/'status.json').exists() else {'phase':'not_started'}
        result['transfers']={p.stem:json.loads(p.read_text()) for p in (WORK/'transfers').glob('*.json')}
        with (WORK/'.runner.lock').open('a+') as lock:
            try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);result['runner_running']=False
            except BlockingIOError:result['runner_running']=True
        print(json.dumps(result,indent=2))
    elif action=='stop':(WORK/'STOP').write_text('User requested stop.\n')
    elif action=='start':
        ensure_running()
        if (WORK/'manifest.json').exists():
            print('{"phase":"complete"}');sys.exit(0)
        with (WORK/'.runner.lock').open('a+') as lock:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        with (WORK/'runner.log').open('a') as log:
            process=subprocess.Popen([sys.executable,'-u',__file__,'run'],cwd=ROOT,stdin=subprocess.DEVNULL,stdout=log,stderr=log,
                start_new_session=True,env=dict(os.environ,OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1'))
        print(json.dumps({'worker_pid':process.pid}))
    else:
        try:run()
        except ValueError as error:
            durable_json(WORK/'scientific-review-blocker.json',{'error':str(error),'updated_utc':now(),'verified':False})
            raise
