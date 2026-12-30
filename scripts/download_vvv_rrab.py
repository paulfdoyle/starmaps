#!/usr/bin/env python3
"""Bounded full-table acquisition of Zoccali2024 VVV RRab measurements."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import fcntl
import json
from pathlib import Path
import sys
from urllib.parse import urlencode
import xml.etree.ElementTree as ET

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from astropy.coordinates import SkyCoord
from astropy import units as u
from astropy.io.votable import parse
from bs4 import BeautifulSoup

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from starmaps.gaia_async import durable_json
from starmaps.galactic_acquisition import guard,literal,array_native
from starmaps.hipparcos_download import file_sha256
from starmaps.starhorse_download import read_asu,native_equal
from starmaps.tap_client import TapClient

WORK=ROOT/'datasets/vvv-rrab'
STORE=Path('/Volumes/STARMAP/starmaps-data/catalogues/galactic-catalogues/vvv-rrab-zoccali2024')
BASE='https://vizier.cfa.harvard.edu'
CAT='J/A+A/689/A240'
IVOID='ivo://cds.vizier/j/a+a/689/a240'
EXPECTED={'table3':16488,'features':12965,'postfeat':12965}
CAP=32*2**20
ALIASES={'RAdeg':'RAJ2000','DEdeg':'DEJ2000'}


def now():return datetime.now(timezone.utc).isoformat()


def metadata_of(native):
    return [{'name':f.name,'id':f.ID,'datatype':f.datatype,'arraysize':f.arraysize,
             'unit':str(f.unit) if f.unit is not None else None,
             'ucd':f.ucd,'description':f.description} for f in native.fields]


def make_plan():
    guard(WORK);guard(STORE,12*CAP)
    raw=WORK/'raw'
    document=json.loads((raw/'cds-catalogue.json').read_text())['hits']['hits'][0]['_source']
    if document['id']!=CAT or document['doi_pub']!=['10.1051/0004-6361/202450126']:
        raise ValueError('Wrong native catalogue metadata identity')
    html=BeautifulSoup((raw/'vizier-tables.html').read_text(),'html.parser').get_text(' ',strip=True)
    jobs=[]
    for item in document['tables']:
        if not item['name'].endswith('.dat'):continue
        name=item['name'].removesuffix('.dat')
        if name not in EXPECTED or f'({EXPECTED[name]} rows)' not in html:
            raise ValueError('Published catalogue table/count changed')
        fields=[ALIASES.get(f['name'],f['name']) for f in item['columns']]
        params={'-source':CAT+'/'+name,'-out':','.join(fields),'-out.max':'1'}
        probe=raw/(name+'-schema-probe.vot')
        if not probe.exists():
            receipt=TapClient(BASE,timeout=60,retries=1).download(BASE+'/viz-bin/votable?'+urlencode(params),probe,max_bytes=2**20)
            durable_json(probe.with_suffix('.vot.http.json'),{'params':params,'http':receipt})
        # A schema probe is explicitly incomplete. Only its schema is used;
        # full-table publication below still rejects EVERY overflow/warning.
        tree=ET.parse(probe).getroot()
        for element in tree.iter():
            if element.tag.rsplit('}',1)[-1]=='INFO':
                if element.get('name','').lower()=='error':raise ValueError('Schema probe returned service error')
                if element.get('name','').lower()=='warning' and element.get('value')!='truncated result (maxtup=1)':
                    raise ValueError('Unexpected schema-probe warning; do not omit unknown columns')
        native=parse(probe).get_first_table()
        if native.name!=params['-source'] or [f.name for f in native.fields]!=fields+['recno']:
            raise ValueError('Probe omitted or changed native fields')
        jobs.append({'table':name,'catalogue':params['-source'],'expected_rows':EXPECTED[name],
                     'fields':fields,'schema':metadata_of(native),'byte_cap':CAP,
                     'native_file':str(STORE/(name+'.vot'))})
    if set(j['table'] for j in jobs)!=set(EXPECTED):raise ValueError('Incomplete table inventory')
    plan={'format':'starmaps.vvv-rrab-plan.v1','created_utc':now(),'catalogue':CAT,'ivoid':IVOID,
          'cds_revision':document['archive_date_update'],'source_metadata_sha256':file_sha256(raw/'cds-catalogue.json'),
          'jobs':jobs,'max_native_bytes':len(jobs)*CAP,'conservative_peak_bytes':12*CAP,
          'size_evidence':'Dynamic ASU exports have no pinned static Content-Length. Each request is capped at 32 MiB, total 96 MiB; actual bytes are measured in receipts, never inferred from row counts.',
          'coordinate_column_aliases':ALIASES,'alias_evidence':'Native CDS index uses RAdeg/DEdeg; live VizieR table UI explicitly labels the corresponding J2000 degree columns RAJ2000/DEJ2000. Initial unknown-column probes are retained as incomplete diagnostics.',
          'light_curves':'Individual lc/* files are outside this bounded three-table acquisition; no full-project light-curve completeness claimed.',
          'current_default':'legacy'}
    durable_json(WORK/'plan.json',plan)
    return plan


def native_arrow(table,job,receipt):
    arrays=[array_native(table[name]) for name in table.colnames]
    metadata={m['name']:m for m in job['schema']}
    fields=[pa.field(name,array.type,metadata={'native_unit_json':json.dumps(metadata[name]['unit']),
              'source_field_json':json.dumps(metadata[name],sort_keys=True),
              'original_cds_index_column':next((k for k,v in ALIASES.items() if v==name),name)})
            for name,array in zip(table.colnames,arrays)]
    return pa.Table.from_arrays(arrays,schema=pa.schema(fields,metadata={
        'catalogue_id':'zoccali2024-vvv-rrab-cds20250704','source_table':job['catalogue'],
        'doi':'10.1051/0004-6361/202450126','data_doi':'10.26093/cds/vizier.36890240',
        'source_receipt_json':json.dumps(receipt,sort_keys=True),
        'asu_metadata_json':json.dumps(table.meta,sort_keys=True),
        'coordinate_epoch':'J2000 coordinates as labelled; actual position epoch is unspecified. No epoch propagation.',
        'uncertainty':'Native e_Dist is a reported error in kpc. No asymmetric posterior quantiles or confidence level are fabricated.',
        'identity':'Native ID plus publication/release; recno is only a VizieR row locator, not a star identity.',
        'population':'Old fundamental-mode RR Lyrae bulge sample; not young spiral-arm tracers. Survey selection/extinction and line-of-sight uncertainty remain.'}))


def verify_main(table, *, expected_origins=None):
    for name in ['GLON','GLAT','RAJ2000','DEJ2000']:
        if str(table[name].unit)!='deg':raise ValueError('Wrong native angular units')
    for name in ['Dist','e_Dist','X','Y','Z']:
        if str(table[name].unit)!='kpc':raise ValueError('Wrong native distance/coordinate units')
    vals={name:np.asarray(np.ma.filled(table[name].astype(float),np.nan))
          for name in ['GLON','GLAT','RAJ2000','DEJ2000','Dist','e_Dist','X','Y','Z']}
    direction=np.isfinite(vals['GLON'])&np.isfinite(vals['GLAT'])&(abs(vals['GLAT'])<=90)
    equatorial=SkyCoord(ra=vals['RAJ2000'][direction]*u.deg,dec=vals['DEJ2000'][direction]*u.deg,frame='icrs').galactic
    native=SkyCoord(l=vals['GLON'][direction]*u.deg,b=vals['GLAT'][direction]*u.deg,frame='galactic')
    error=float(equatorial.separation(native).to_value(u.arcsec).max())
    if error>1:raise ValueError('Native equatorial and Galactic directions disagree')
    positioned=direction&np.isfinite(vals['Dist'])&(vals['Dist']>0)
    l,b=np.deg2rad(vals['GLON'][positioned]),np.deg2rad(vals['GLAT'][positioned]);d=vals['Dist'][positioned]
    expected=[d*np.cos(b)*np.cos(l),d*np.cos(b)*np.sin(l),d*np.sin(b)]
    errors=[]
    for name,reference in zip(['X','Y','Z'],expected):
        actual=vals[name][positioned];available=np.isfinite(actual)
        if not available.all():raise ValueError('Known native distance lacks its published Cartesian coordinate')
        differences=abs(actual-reference);errors.append(float(differences.max()))
        if not np.all(differences<.002+2e-6*d):raise ValueError('Native XYZ does not match heliocentric kpc convention')
    flags=Counter(str(v) for v in table['Flag'])
    expected_origins = {'VVV':12965,'OGLE':3523} if expected_origins is None else expected_origins
    if flags!=Counter(expected_origins):raise ValueError('Native survey-origin completeness mismatch')
    return {'native_rows':len(table),'origin_counts':dict(flags),'position_rows':int(positioned.sum()),
            'held_position_rows':int((~positioned).sum()),
            'reported_positive_error_rows':int((positioned&np.isfinite(vals['e_Dist'])&(vals['e_Dist']>0)).sum()),
            'max_equatorial_galactic_separation_arcsec':error,'max_native_xyz_residual_kpc':max(errors),
            'native_xyz_frame':'Heliocentric Galactic, numerically verified. Native X is NOT GC-centred.',
            'distance_range_kpc':[float(d.min()),float(d.max())]}


def run():
    guard(WORK);guard(STORE,12*CAP);STORE.mkdir(parents=True,exist_ok=True)
    plan=json.loads((WORK/'plan.json').read_text())
    if file_sha256(WORK/'raw/cds-catalogue.json')!=plan['source_metadata_sha256']:
        raise ValueError('Pinned source metadata changed')
    if (WORK/'manifest.json').exists():return json.loads((WORK/'manifest.json').read_text())
    if (WORK/'STOP').exists():raise ValueError('Explicit STOP marker present')
    with (WORK/'.runner.lock').open('a+') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        tables={};products=[]
        for job in plan['jobs']:
            guard(STORE,3*CAP);guard(WORK,CAP)
            durable_json(WORK/'status.json',{'phase':'acquiring_or_verifying','active_table':job['table'],'updated_utc':now(),'verified_objects':0})
            path=Path(job['native_file']);receipt_path=path.with_suffix('.vot.http.json')
            params={'-source':job['catalogue'],'-out':','.join(job['fields']),'-out.max':str(job['expected_rows']+1)}
            if not path.exists():
                info=TapClient(BASE,timeout=60,retries=1).download(BASE+'/viz-bin/votable?'+urlencode(params),path,max_bytes=job['byte_cap'])
                durable_json(receipt_path,{'params':params,'http':info})
            receipt=json.loads(receipt_path.read_text())
            if receipt['params']!=params or receipt['http']['sha256']!=file_sha256(path) or receipt['http']['bytes']!=path.stat().st_size:
                raise ValueError('Cached native export differs from its receipt')
            table,fields=read_asu(path,catalogue=job['catalogue'],ivoid=IVOID)
            if len(table)!=job['expected_rows'] or table.colnames!=job['fields']+['recno']:
                raise ValueError('Incomplete or changed native table')
            current=metadata_of(parse(path).get_first_table())
            if current!=job['schema']:raise ValueError('Native schema/units changed since the pinned probe')
            ids=[str(v) for v in table['ID']]
            if any(not v or v=='--' for v in ids) or len(set(ids))!=len(table):raise ValueError('Missing or duplicated native object IDs')
            arrow=native_arrow(table,job,receipt);out=STORE/(job['table']+'.parquet');temp=out.with_suffix('.parquet.part')
            pq.write_table(arrow,temp,compression='zstd')
            if not native_equal(arrow,pq.read_table(temp)):raise ValueError('Native values, nulls, widths or units changed in Parquet')
            temp.replace(out);tables[job['table']]=table
            products.append({'table':job['table'],'rows':len(table),'columns':len(table.colnames),
                             'path':str(out),'sha256':file_sha256(out),'raw_receipt':receipt})
        main=tables['table3'];main_vvv={str(r['ID']) for r in main if str(r['Flag'])=='VVV'}
        for name in ['features','postfeat']:
            if set(map(str,tables[name]['ID']))!=main_vvv:raise ValueError('Classifier tables do not cover the same native VVV identities')
        verification=verify_main(main)
        target=WORK/'catalogues.building.duckdb'
        if target.exists():target.unlink()
        with duckdb.connect(str(target)) as db:
            for item in products:db.execute(f'CREATE VIEW native_{item["table"]} AS SELECT * FROM read_parquet({literal(item["path"])})')
            db.execute("CREATE VIEW catalogue_objects AS SELECT 'zoccali2024-vvv-rrab-cds20250704' catalogue_id, ID native_object_id, Flag native_origin FROM native_table3")
            db.execute("CREATE VIEW distance_measurements AS SELECT ID native_object_id, Dist distance_kpc, e_Dist reported_error_kpc, 'native period-luminosity-metallicity estimate' method FROM native_table3")
            db.execute('CHECKPOINT')
        target.replace(WORK/'catalogues.duckdb')
        manifest={'status':'verified_native_measurements','verified_utc':now(),'catalogue_id':'zoccali2024-vvv-rrab-cds20250704',
                  'products':products,'verification':verification,'native_objects':len(main),
                  'measured_native_bytes':sum(p['raw_receipt']['http']['bytes'] for p in products),
                  'all_values_nulls_and_metadata_roundtrip_checked':True,'exact_source_identity_and_no_overflow':True,
                  'light_curves_acquired':False,'gaia_crossmatch_or_rendering_performed':False,'current_default':'legacy',
                  'limits':'Counts are catalogue entries, not additional independent Gaia stars. No distance fill, fabricated arm curves, posterior intervals or synthetic members. Native selection and distance errors remain. Individual light curves are outside this three-table publication.'}
        durable_json(WORK/'manifest.json',manifest)
        durable_json(WORK/'status.json',{'phase':'complete','updated_utc':now(),'verified_objects':len(main),'verification':verification})
        return manifest


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('action',choices=['plan','run','status'])
    action=parser.parse_args().action
    if action=='plan':
        if (WORK/'plan.json').exists():raise ValueError('Pinned plan already exists')
        result=make_plan()
    elif action=='run':result=run()
    else:result=json.loads((WORK/'status.json').read_text())
    print(json.dumps({k:v for k,v in result.items() if k not in ['products','jobs']},indent=2))
