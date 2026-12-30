#!/usr/bin/env python3
"""Complete indexed GLADE+ CDS exports, with native precision and source flags."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import fcntl
import json
import math
import os
from pathlib import Path
import sys
from urllib.parse import urlencode

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from astropy.io.votable import parse
from bs4 import BeautifulSoup

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from starmaps.galactic_acquisition import guard,literal,array_native,PROTECTED
from starmaps.gaia_async import durable_json
from starmaps.hipparcos_download import file_sha256
from starmaps.starhorse_download import read_asu,native_equal
from starmaps.tap_client import TapClient

WORK=ROOT/'datasets/glade-plus'
SOURCES=ROOT/'datasets/extragalactic-acquisition/sources'
STORE=Path('/Volumes/STARMAP/starmaps-data/catalogues/extragalactic-catalogues/glade-plus-cds-20221031')
BASE='https://vizier.cfa.harvard.edu'
CAT='VII/291/gladep'
CATALOGUE='glade-plus-cds-20221031'
TOTAL=23181758
REQUEST_TIMEOUT=120


def now():
    return datetime.now(timezone.utc).isoformat()


def ready():
    if (WORK/'STOP').exists() or (WORK/'scientific-review-blocker.json').exists():
        raise OSError('STOP/scientific blocker present; preserve native checkpoints')
    guard(WORK,4*2**20);guard(STORE,256*2**20)


def make_plan():
    ready()
    if (WORK/'plan.json').exists():raise ValueError('Pinned GLADE+ plan already exists')
    inventory=SOURCES/'glade-inventory.html'
    text=BeautifulSoup(inventory.read_bytes(),'html.parser').get_text(' ',strip=True)
    if '(23181758 rows)' not in text or '31/10/2022' not in text:
        raise ValueError('GLADE+ release/row inventory differs')
    probe=SOURCES/'glade-retry-probe.vot'
    native=parse(probe).get_first_table()
    if len(native.to_table())!=2:raise ValueError('Native field probe is not usable')
    fields=[{'name':f.name,'datatype':f.datatype,'arraysize':f.arraysize,
             'unit':str(f.unit) if f.unit is not None else None,'description':f.description,
             'precision':f.precision,'width':f.width,'ucd':str(f.ucd) if f.ucd else None,
             'ref':f.ref,'xtype':f.xtype} for f in native.fields]
    names=[f['name'] for f in fields]
    if len(fields)!=41 or not {'recno','GLADE+','PGC','Type','RAJ2000','DEJ2000','dL','e_dL','f_dL'}<=set(names):
        raise ValueError('Changed native GLADE+ scientific field inventory')
    units={f['name']:f['unit'] for f in fields}
    if any(units[n]!=u for n,u in [('RAJ2000','deg'),('DEJ2000','deg'),('dL','Mpc'),('e_dL','Mpc')]):
        raise ValueError('Changed GLADE+ coordinate/distance units')
    widths={'int':4,'unsignedByte':1,'float':4,'double':8}
    row_bytes=math.ceil(len(fields)/8)
    for f in fields:
        if f['datatype']=='char':row_bytes+=int(f['arraysize'].rstrip('*'))+(4 if '*' in f['arraysize'] else 0)
        else:row_bytes+=widths[f['datatype']]
    jobs=[]
    for low in range(1,TOTAL+1,500000):
        high=min(TOTAL,low+499999);count=high-low+1
        params={'-source':CAT,'-out':','.join(names),'-out.max':str(count+1),'-out.form':'bin2_64','recno':f'{low}..{high}'}
        jobs.append({'key':f'glade-{low:08}-{high:08}','low':low,'high':high,'rows':count,'params':params,
                     'byte_cap':math.ceil(row_bytes*(count+1)*1.5)+256*1024})
    native_cap=sum(j['byte_cap'] for j in jobs)
    guard(STORE,3*native_cap)
    plan={'format':'starmaps.glade-cds-full-plan.v1','created_utc':now(),'catalogue_id':CATALOGUE,
        'publication_doi':'10.1093/mnras/stac1443','source':'https://glade.elte.hu/',
        'mirror':'https://cdsarc.cds.unistra.fr/viz-bin/cat/VII/291','native_rows':TOTAL,
        'inventory_sha256':file_sha256(inventory),'probe_sha256':file_sha256(probe),'fields':fields,'jobs':jobs,
        'native_transfer_upper_bytes':native_cap,'conservative_peak_bytes':3*native_cap,
        'writer_reserve_bytes':20*2**30,'store':str(STORE),
        'selection':'All23181758 CDS native entries,40 scientific fields plus transport recno. No sky, distance, brightness, object-type or quality thinning.',
        'transport':'Author ASCII host timed out; documented indexed CDS BINARY2 exports in47 resumable500000-or-smaller intervals. One request at a time; ordinary supervisor retries transient failures. Dynamic export intervals restart if interrupted, never append unversioned responses.',
        'precision':'Native CDS field types/widths, masks, units and metadata retained. Some error fields are float32 in CDS despite more decimal places in author ASCII; this is a CDS snapshot, not an asserted byte/precision-identical author-file copy.',
        'distance':'dL/e_dL are luminosity distance/error in Mpc, not automatically comoving XYZ radii. f_dL distinguishes missing/photometric-redshift/distance/spectroscopic-redshift estimates. No cosmology, coordinate propagation, uncertainties, fitted galaxies or distances invented.',
        'classification':'TypeQ means SDSS-DR16Q source. TypeG means another source not identified as a quasar; preserve source classification without claiming every entry is a confirmed individual galaxy.',
        'source_discrepancies':['Native CDS logRate unit is log(Gyr), while publisher describes a logarithmic BNS rate in inverseGyr. Preserve the native label/value and both documents, flag interpretation for review.'],
        'snapshot_limits':'Exports have individual retrieval times; no atomic multi-request server transaction or publisher checksum is claimed. Native exports, TLS receipts and local SHA256 remain available.',
        'current_default':'legacy','rendering_or_crossmatch_changed':False}
    durable_json(WORK/'plan.json',plan);return plan


def verify_membership(table,job):
    if len(table)!=job['rows'] or np.ma.getmaskarray(table['recno']).any():
        raise ValueError('Incomplete GLADE+ record interval')
    if not np.array_equal(np.sort(np.asarray(table['recno'])),np.arange(job['low'],job['high']+1)):
        raise ValueError('Missing/duplicated GLADE+ native record locators')
    ids=np.asarray(table['GLADE+'])
    if ids.dtype.kind not in 'iu' or np.ma.getmaskarray(table['GLADE+']).any() or np.any(ids<=0) or len(np.unique(ids))!=len(ids):
        raise ValueError('Invalid/duplicated GLADE+ native IDs')


def check_transport_error(path):
    # The service sometimes sends HTTP200 XML containing only a transient
    # database connection error. It is not a successful scientific response.
    with Path(path).open('rb') as stream:prefix=stream.read(65536).lower()
    if b'no connection' in prefix or b'stdb_err' in prefix:
        raise OSError('CDS database connection temporarily unavailable; retry with backoff')


def registry(products,complete=False):
    temp=WORK/'catalogues.building.duckdb';temp.unlink(missing_ok=True)
    with duckdb.connect(str(temp)) as db:
        db.execute("SET memory_limit='2GB'")
        db.execute('CREATE VIEW native_measurements AS SELECT * FROM read_parquet(['+','.join(literal(p['path']) for p in products)+'])')
        db.execute(f'CREATE VIEW catalogue_objects AS SELECT {literal(CATALOGUE)} catalogue_id,"GLADE+" native_id FROM native_measurements')
        db.execute('CREATE VIEW distance_measurements AS SELECT "GLADE+" native_id,Type native_object_type,dL luminosity_distance_Mpc,e_dL native_distance_error_Mpc,f_dL native_distance_flag,zhelio,zcmb,f_zcmb FROM native_measurements')
        if complete:
            guard(STORE,8*2**30)
            tempdir=STORE/'duckdb-temporary';tempdir.mkdir(exist_ok=True)
            db.execute('SET temp_directory='+literal(tempdir));db.execute("SET max_temp_directory_size='8GB'")
            count,unique=db.execute('SELECT count(*),count(DISTINCT "GLADE+") FROM native_measurements').fetchone()
            if count!=TOTAL or unique!=TOTAL:raise ValueError('GLADE+ global completeness/ID uniqueness failure')
        totals=Counter()
        for product in products:totals.update(product['native_type_counts'])
        classification=dict(totals)
        if set(classification)-{'Q','G'}:raise ValueError('Unreviewed native GLADE+ object type')
        db.execute('CHECKPOINT')
    temp.replace(WORK/'catalogues.duckdb');return classification


def run():
    ready();STORE.mkdir(parents=True,exist_ok=True);(WORK/'verified').mkdir(exist_ok=True)
    with (WORK/'.runner.lock').open('a+') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if (WORK/'manifest.json').exists():return
        plan=json.loads((WORK/'plan.json').read_text())
        if file_sha256(SOURCES/'glade-inventory.html')!=plan['inventory_sha256'] or file_sha256(SOURCES/'glade-retry-probe.vot')!=plan['probe_sha256']:
            raise ValueError('Reviewed GLADE+ inventory changed')
        for path,digest in PROTECTED.items():
            if file_sha256(ROOT/path)!=digest:raise ValueError('Protected Current catalogue changed')
        products=[]
        for job in plan['jobs']:
            ready();proof=WORK/'verified'/(job['key']+'.json')
            if proof.exists():
                product=json.loads(proof.read_text())
                if Path(product['path']).stat().st_size!=product['parquet_bytes']:raise ValueError('Sealed GLADE+ product changed')
                products.append(product);continue
            native=STORE/(job['key']+'.vot');receipt_path=native.with_suffix('.vot.http.json')
            durable_json(WORK/'status.json',{'phase':'requesting_native_interval','updated_utc':now(),'pid':os.getpid(),
                'interval':[job['low'],job['high']],'verified_products':len(products),
                'verified_rows':sum(p['rows'] for p in products),'target_rows':TOTAL})
            if native.exists():
                try:check_transport_error(native)
                except OSError:
                    # Preserve the diagnostic; a subsequent request may retry
                    # this interval, but never count the error document as data.
                    native.replace(native.with_suffix('.transport-error-'+str(int(native.stat().st_mtime))+'.xml'))
                    receipt_path.unlink(missing_ok=True)
            if not native.exists():
                http=TapClient(BASE,timeout=REQUEST_TIMEOUT,retries=1).download(BASE+'/viz-bin/votable?'+urlencode(job['params']),native,max_bytes=job['byte_cap'])
                durable_json(receipt_path,{'params':job['params'],'http':http})
            check_transport_error(native)
            receipt=json.loads(receipt_path.read_text())
            if receipt['params']!=job['params'] or receipt['http']['sha256']!=file_sha256(native):raise ValueError('Changed native GLADE+ checkpoint')
            table,fields=read_asu(native,catalogue=CAT,ivoid='ivo://cds.vizier/vii/291')
            verify_membership(table,job)
            if [f['name'] for f in fields]!=[f['name'] for f in plan['fields']]:raise ValueError('Changed GLADE+ field inventory')
            for f,pinned in zip(fields,plan['fields']):
                if any(f[k]!=pinned[k] for k in ['name','datatype','arraysize','unit']):raise ValueError('Changed native GLADE+ field type/unit')
            arrays=[array_native(table[f['name']]) for f in fields]
            schema=pa.schema([pa.field(f['name'],a.type,metadata={'native_field_json':json.dumps(pinned,sort_keys=True),'native_unit_json':json.dumps(f['unit'])}) for f,a,pinned in zip(fields,arrays,plan['fields'])],
                metadata={'catalogue_id':CATALOGUE,'source_table':CAT,'publication_doi':plan['publication_doi'],
                    'source_receipt_json':json.dumps(receipt,sort_keys=True),'native_source_metadata_json':json.dumps(table.meta,sort_keys=True),
                    'source_precision':plan['precision'],'distance_policy':plan['distance'],'classification_policy':plan['classification'],
                    'source_discrepancies':json.dumps(plan['source_discrepancies'])})
            arrow=pa.Table.from_arrays(arrays,schema=schema);target=native.with_suffix('.parquet');temporary=target.with_suffix('.parquet.part')
            ready();pq.write_table(arrow,temporary,compression='zstd')
            if not native_equal(arrow,pq.read_table(temporary)):raise ValueError('GLADE+ native read-back values/types/masks/units/metadata changed')
            temporary.replace(target)
            product={'key':job['key'],'rows':len(table),'record_interval':[job['low'],job['high']],
                'path':str(target),'parquet_bytes':target.stat().st_size,'sha256':file_sha256(target),
                'native_receipt':receipt,'verified_utc':now(),
                'native_type_counts':dict(Counter(str(t) for t in table['Type']))}
            durable_json(proof,product);products.append(product)
            classification=registry(products)
            durable_json(WORK/'status.json',{'phase':'acquiring_and_verifying','updated_utc':now(),'verified_products':len(products),
                'planned_products':len(plan['jobs']),'verified_rows':sum(p['rows'] for p in products),'target_rows':TOTAL,
                'native_type_counts':classification,'native_bytes_verified':sum(p['native_receipt']['http']['bytes'] for p in products),
                'current_default':'legacy','renderer_unchanged':True})
        classification=registry(products,complete=True)
        manifest={'status':'verified_native_extragalactic_measurements','verified_utc':now(),'products':products,
            'native_rows':TOTAL,'distinct_native_GLADE_IDs':TOTAL,'native_type_counts':classification,
            'all_intervals_fields_values_types_masks_units_metadata_verified':True,'current_default':'legacy',
            'rendering_or_crossmatch_changed':False,'limits':plan['distance']+' '+plan['precision']+' '+plan['classification']}
        durable_json(WORK/'manifest.json',manifest)
        durable_json(WORK/'status.json',{'phase':'complete','updated_utc':now(),'native_rows':TOTAL,'native_type_counts':classification,'current_default':'legacy'})


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('action',choices=['plan','run','status','stop'])
    action=parser.parse_args().action
    try:
        if action=='plan':
            plan=make_plan();print(json.dumps({k:v for k,v in plan.items() if k not in ['fields','jobs']},indent=2))
        elif action=='run':run()
        elif action=='stop':(WORK/'STOP').write_text('User requested stop.\n')
        elif (WORK/'status.json').exists():print((WORK/'status.json').read_text())
    except ValueError as error:
        durable_json(WORK/'scientific-review-blocker.json',{'error':str(error),'updated_utc':now()});raise
