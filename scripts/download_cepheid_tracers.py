#!/usr/bin/env python3
"""Acquire the complete pinned Skowron 2025 Cepheid distance table losslessly."""
from collections import Counter
import json
from pathlib import Path
import re
import sys
from urllib.parse import quote

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from astropy.coordinates import SkyCoord
from astropy import units as u
from astropy.table import Table
from bs4 import BeautifulSoup

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from starmaps.maser_tracers import fetch,guard
from starmaps.hipparcos_download import file_sha256
from starmaps.gaia_async import durable_json

WORK=ROOT/'datasets/cepheid-tracers'
PUBLISHER='https://iopscience.iop.org/article/10.3847/1538-4365/adc3f3'


def build(work=WORK):
    raw=work/'raw';out=work/'processed/v1'
    raw.mkdir(parents=True,exist_ok=True);out.mkdir(parents=True,exist_ok=True);guard(work)
    stage=Path('/Volumes/STARMAP/starmaps-data/catalogues/download-cache/cepheid-tracers')
    fetch(PUBLISHER,raw/'publisher.html',stage)
    soup=BeautifulSoup((raw/'publisher.html').read_text(),'html.parser')
    urls={a['href'] for a in soup.find_all('a',href=True) if a['href'].endswith('apjsadc3f3t1_mrt.txt')}
    assert len(urls)==1,'Publisher must explicitly link the native MRT; no guessed URLs'
    url=urls.pop();path=raw/'skowron2025-table1-mrt.txt';receipt=fetch(url,path,stage)
    table=Table.read(path,format='ascii.mrt');assert len(table)==3424
    definitions=[]
    for line in path.read_text().splitlines():
        match=re.match(r'^\s*(\d+)-\s*(\d+)\s+([AIF]\d+(?:\.\d+)?)\s+(\S+)\s+(\S+)\s+(.*)',line)
        if match:definitions.append((int(match[1])-1,int(match[2]),match[3],match[4],match[5],match[6]))
    assert [r[4] for r in definitions]==table.colnames and len(definitions)==27
    body=[line for line in path.read_text().splitlines() if len(line)>=219 and line[32:51].strip().isdigit()]
    assert len(body)==3424
    native=[];canonical=[]
    for i,line in enumerate(body):
        row={}
        for start,end,kind,unit,name,description in definitions:
            cell=line[start:end].strip()
            value=None if not cell else int(cell) if kind[0]=='I' else float(cell) if kind[0]=='F' else cell
            actual=table[name][i];actual=None if np.ma.is_masked(actual) else actual.item() if hasattr(actual,'item') else actual
            assert value==actual,(i,name,value,actual)
            row[name]=value
        row['raw_record']=line;native.append(row)
        d,e=row['d-av'],row['e_d-av'];valid=d is not None and d>0
        point=None
        if valid:
            gal=SkyCoord(l=row['glon']*u.deg,b=row['glat']*u.deg,distance=d*u.pc,frame='galactic').cartesian.xyz.to_value(u.kpc)
            gal[0]-=8.2;point=gal.tolist()
        q=None if row['Q'] in (None,9999.) else row['Q']
        canonical.append({'id':'skowron2025:'+quote(row['survey-source'],safe='')+':'+quote(row['survey-source-id'],safe=''),
            'name':row['survey-source']+' '+row['survey-source-id'],'gaia_dr3_source_id':str(row['gaia-id']),
            'glon_deg':row['glon'],'glat_deg':row['glat'],'distance_pc':d if valid else None,
            'reported_distance_error_pc':e,'position_gc_kpc':point,'age_myr':row['age'],'quality_q':q,
            'quality_missing_sentinel_native':row['Q']==9999.,'mode':row['mode']})
    schema=pa.schema([pa.field(name,pa.int64() if kind[0]=='I' else pa.float64() if kind[0]=='F' else pa.string(),
        metadata={'unit':unit,'description':description}) for _,_,kind,unit,name,description in definitions]+
        [pa.field('raw_record',pa.string())],metadata={'publication_doi':'10.3847/1538-4365/adc3f3','source_url':url,
         'Q_missing_sentinel':'9999, retained numerically in native table; canonical quality_q is null',
         'identity':'Publication + native survey-source + survey-source-id; Gaia DR3 identity retained separately, no DR4 match',
         'distance_method':'Native averaged-W1 mid-IR period-luminosity distance and reported uncertainty; all alternative native measurements retained',
         'coordinate_epoch':'Unspecified by native table; no epoch propagation'})
    arrow=pa.Table.from_pylist(native,schema=schema);p=out/'native.parquet';pq.write_table(arrow,p,compression='zstd')
    assert pq.read_table(p).equals(arrow,check_metadata=True)
    assert len({r['id'] for r in canonical})==3424
    overlay={'format':'starmaps.cepheid-tracers.v1','coordinate_unit':'kpc','sun_kpc':[-8.2,0.,0.],
             'catalogue_id':'skowron2025','epoch_propagation':False,'rows':canonical}
    durable_json(out/'tracers.json',overlay)
    chosen=[r for r in canonical if r['position_gc_kpc'] is not None and r['quality_q'] is not None and r['quality_q']<5 and r['age_myr']<=200]
    manifest={'format':'starmaps.cepheid-publication.v1','status':'verified','native_rows':3424,'native_columns':len(schema),
        'native_file':p.name,'native_sha256':file_sha256(p),'file':'tracers.json','sha256':file_sha256(out/'tracers.json'),
        'doi':'10.3847/1538-4365/adc3f3','source':receipt,'all_native_values_independently_decoded':True,
        'missing_quality_rows':sum(r['quality_q'] is None for r in canonical),'unknown_distance_rows':sum(r['position_gc_kpc'] is None for r in canonical),
        'quality_q_lt5_rows':sum(r['quality_q'] is not None and r['quality_q']<5 for r in canonical),
        'exploratory_profile_for_review':{'known_q_lt':5,'native_age_max_myr':200,'rows':len(chosen),
            'meaning':'Explicit exploratory project subset; native model ages are not precise individual age measurements; not an exact reproduction of Drimmel 2025 dynamical-age selection'},
        'selection_distance_range_kpc':[min(r['distance_pc'] for r in chosen)/1000,max(r['distance_pc'] for r in chosen)/1000],
        'review_needed_distance_over_50kpc_rows':sum(r['distance_pc'] is not None and r['distance_pc']>50000 for r in canonical),
        'mode_counts':dict(Counter(r['mode'] for r in canonical)),
        'limits':'Counts are catalogue entries, not new independent Gaia stars. No inferred arm labels or synthetic fill. Original uncertainties remain reported measurement errors, not posterior percentiles.'}
    durable_json(out/'manifest.json',manifest)
    with duckdb.connect(str(work/'tracers.duckdb')) as db:
        quoted=str(p).replace("'","''")
        db.execute(f"CREATE OR REPLACE VIEW native_cepheids AS SELECT * FROM read_parquet('{quoted}')")
        db.register('staged',pa.Table.from_pylist(canonical))
        db.execute('CREATE OR REPLACE TABLE catalogue_entries AS SELECT * FROM staged')
        db.execute('CREATE UNIQUE INDEX IF NOT EXISTS native_identity ON catalogue_entries(id)')
    guard(work)
    print(json.dumps({k:v for k,v in manifest.items() if k not in ['source','mode_counts']},indent=2))
    return manifest


if __name__=='__main__':build()
