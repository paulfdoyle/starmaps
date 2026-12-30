"""Bounded acquisition of published VLBI tracer measurements, never Gaia stars."""
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import tarfile
import time

import bs4
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import requests
from astropy.coordinates import SkyCoord
from astropy.table import Table
from astropy import units as u

from starmaps.gaia_async import durable_json
from starmaps.hipparcos_download import file_sha256

ROOT=Path(__file__).resolve().parents[2]
WORK=ROOT/'datasets/maser-tracers'
SOURCES={
    'reid2019-mrt.txt':'https://content.cld.iop.org/journals/0004-637X/885/2/131/revision1/apjab4a11t1_mrt.txt',
    'vera2020-publisher.html':'https://oup.silverchair-cdn.com/article-minimal/5824859',
    'vera2020-arxiv-source.tar.gz':'https://arxiv.org/src/2002.03089v1',
}
PUBLICATIONS={
    'reid2019':{'doi':'10.3847/1538-4357/ab4a11','bibcode':'2019ApJ...885..131R','table':'1','rows':199,
        'url':'https://arxiv.org/abs/1910.03357','label':'Reid 2019 · BeSSeL/VERA compilation'},
    'vera2020':{'doi':'10.1093/pasj/psaa018','bibcode':'2020PASJ...72...50V','table':'1','rows':99,
        'url':'https://academic.oup.com/pasj/article/72/4/50/5824859','label':'VERA 2020 · first astrometry catalogue'},
}
RESERVE=20*2**30
CAP=32*2**20


def guard(path,pending=0):
    assert shutil.disk_usage(path).free-pending>=RESERVE,'20 GiB working reserve reached'


def fetch(url,raw,staging):
    """Immutable receipt cache; bounded retries and checked disk space per chunk."""
    target=staging/raw.name;receipt=target.with_suffix(target.suffix+'.http.json')
    if staging.parts[:2]==('/','Volumes'):
        assert os.path.ismount(Path(*staging.parts[:3])),'External staging volume is not mounted'
    staging.mkdir(parents=True,exist_ok=True)
    guard(raw.parent);guard(staging)
    if target.exists() and receipt.exists():
        info=json.loads(receipt.read_text())
        assert info['url']==url and file_sha256(target)==info['sha256']
    else:
        for attempt in range(3):
            try:
                with requests.get(url,stream=True,timeout=(10,40)) as response:
                    response.raise_for_status()
                    pending=target.with_suffix(target.suffix+'.part');size=0
                    with pending.open('wb') as stream:
                        for chunk in response.iter_content(64*1024):
                            guard(staging,4*2**20);guard(raw.parent,4*2**20)
                            size+=len(chunk);assert size<=4*2**20,'Per-source download cap'
                            stream.write(chunk)
                    if response.headers.get('Content-Length') and not response.headers.get('Content-Encoding'):
                        assert size==int(response.headers['Content-Length'])
                    pending.replace(target)
                    info={'url':url,'final_url':response.url,'retrieved_utc':datetime.now(timezone.utc).isoformat(),
                          'bytes':size,'sha256':file_sha256(target),'headers':dict(response.headers),'http_status':response.status_code}
                    durable_json(receipt,info)
                break
            except (requests.RequestException,OSError):
                if attempt==2:raise
                time.sleep(2**attempt)
    assert info['http_status']==200 and target.stat().st_size==info['bytes']
    guard(raw.parent,info['bytes']*2)
    pending=raw.with_suffix(raw.suffix+'.part');shutil.copyfile(target,pending)
    assert file_sha256(pending)==info['sha256'];pending.replace(raw)
    durable_json(raw.with_suffix(raw.suffix+'.http.json'),info)
    return info


def parse_reid(path):
    table=Table.read(path,format='ascii.mrt')
    assert len(table)==199
    # Independent byte-slice decoding against the publisher's own field map.
    text=path.read_text();definitions=[]
    for line in text.splitlines():
        m=re.match(r'^\s*(\d+)(?:-\s*(\d+))?\s+([AIF]\d+(?:\.\d+)?)\s+(\S+)\s+(\S+)\s+(.*)',line)
        if m:definitions.append((int(m[1])-1,int(m[2] or m[1]),m[3],m[4],m[5],m[6]))
    assert [d[4] for d in definitions]==table.colnames
    lines=[line for line in text.splitlines() if re.match(r'^G\d{3}\.\d{2}[+-]\d{2}\.\d{2}',line)]
    assert len(lines)==199
    native=[]
    for i,line in enumerate(lines):
        values={}
        for start,end,kind,unit,name,description in definitions:
            cell=line[start:end].strip()
            value=None if not cell else int(cell) if kind[0]=='I' else float(cell) if kind[0]=='F' else cell
            actual=None if np.ma.is_masked(table[name][i]) else table[name][i].item() if hasattr(table[name][i],'item') else table[name][i]
            assert value==actual,(i,name,value,actual)
            values[name]=value
        values['raw_record']=line;native.append(values)
    fields=[pa.field(name,pa.int64() if kind[0]=='I' else pa.float64() if kind[0]=='F' else pa.string(),
              metadata={'unit':unit,'description':description}) for _,_,kind,unit,name,description in definitions]
    fields.append(pa.field('raw_record',pa.string()))
    arrow=pa.Table.from_pylist(native,schema=pa.schema(fields,metadata={'source':SOURCES['reid2019-mrt.txt'],'publication':PUBLICATIONS['reid2019']['doi']}))
    return arrow


def clean(value):
    value=value.replace('\u00a0',' ').replace('\u2060','').replace('−','-')
    value=value.replace('|$','$').replace('$|','$')
    value=re.sub(r'\$?[_^]\{([^}]+)\}\$?',r'\1',value)
    value=value.replace('$','').replace('{','').replace('}','').replace('~','')
    return re.sub(r'\s+',' ',value).strip()


def number(value):
    value=clean(value).replace(' ','')
    if value in ['','—','--','---']:return None
    assert re.fullmatch(r'[+-]?\d+(?:\.\d+)?',value),value
    result=float(value);assert math.isfinite(result)
    return result


def parse_vera(html_path,source_path):
    soup=bs4.BeautifulSoup(html_path.read_bytes(),'html.parser')
    candidates=[]
    for table in soup.find_all('table'):
        header=table.find('tr')
        if header is None or len(header.find_all(['th','td'],recursive=False))!=15 or 'VERA' not in header.get_text():
            continue
        rows=[]
        for tr in table.find_all('tr'):
            cells=tr.find_all('td',recursive=False)
            if not cells:continue
            if len(cells)==1:continue # Table footnotes, preserved with raw HTML.
            assert len(cells)==15
            raw=[td.get_text(' ',strip=True) for td in cells]
            if not raw[0]:
                assert rows and all(not v for v in raw[:14])
                rows[-1]['references']+=' '+raw[14]
                rows[-1]['reference_hrefs'] += [a.get('href','') for a in cells[-1].find_all('a')]
                rows[-1]['raw_cells']+=raw
                continue
            rows.append({'name':clean(raw[0]),'ra_hms':clean(raw[1]),'dec_dms':clean(raw[2]),
                **{name:number(raw[j]) for j,name in enumerate(['l_deg','b_deg','parallax_mas','parallax_error_mas',
                    'pmra_cosdec_masyr','pmra_error_masyr','pmdec_masyr','pmdec_error_masyr','vlsr_kms','vlsr_error_kms'],3)},
                'source_type':clean(raw[13]),'references':raw[14],
                'reference_hrefs':[a.get('href','') for a in cells[-1].find_all('a')],'raw_cells':raw})
        if len(rows)==99:candidates.append(rows)
    assert candidates,'No complete 99-row VERA publisher table'
    assert all(r==candidates[0] for r in candidates),'Responsive duplicate HTML tables disagree'
    rows=candidates[0]
    # Independently parse the versioned author TeX, including continuation references.
    with tarfile.open(source_path) as archive:
        member=archive.getmember('verapasj2020fin.tex')
        assert member.isfile() and member.size<2**20
        tex=archive.extractfile(member).read().decode()
    start=tex.index('\\endhead')+len('\\endhead');end=tex.index('\\end{longtable}',start)
    originals=[]
    for line in tex[start:end].split('\\\\'):
        parts=[v.strip() for v in line.strip().split('&')]
        if len(parts)!=15:continue
        if not parts[0]:
            assert originals;originals[-1][-1]+=' '+parts[-1]
        else:originals.append(parts)
    assert len(originals)==len(rows)==99
    for row,raw in zip(rows,originals):
        assert clean(raw[0]).replace(' ','')==row['name'].replace(' ',''),(row['name'],raw[0])
        assert clean(raw[1]).replace(' ','')==row['ra_hms'].replace(' ','')
        assert clean(raw[2]).replace(' ','')==row['dec_dms'].replace(' ','')
        for i,key in enumerate(['l_deg','b_deg','parallax_mas','parallax_error_mas','pmra_cosdec_masyr',
                               'pmra_error_masyr','pmdec_masyr','pmdec_error_masyr','vlsr_kms','vlsr_error_kms'],3):
            assert number(raw[i])==row[key],(row['name'],key,raw[i],row[key])
        assert clean(raw[13])==row['source_type']
        row['author_tex_cells']=raw
    table=pa.Table.from_pylist(rows)
    units={'l_deg':'deg','b_deg':'deg','parallax_mas':'mas','parallax_error_mas':'mas',
        'pmra_cosdec_masyr':'mas/yr','pmra_error_masyr':'mas/yr','pmdec_masyr':'mas/yr','pmdec_error_masyr':'mas/yr',
        'vlsr_kms':'km/s','vlsr_error_kms':'km/s','ra_hms':'h:m:s','dec_dms':'deg:arcmin:arcsec'}
    schema=pa.schema([pa.field(f.name,f.type,metadata={'unit':units.get(f.name,'---'),'source':'VERA 2020 Table 1'}) for f in table.schema],
        metadata={'source':SOURCES['vera2020-publisher.html'],'publication':PUBLICATIONS['vera2020']['doi'],
                  'independent_check':'All 99 coordinate, parallax, motion, velocity and source-type rows match versioned author TeX'})
    return table.cast(schema)


def distance(parallax,error):
    if parallax is None or error is None or not all(math.isfinite(v) for v in [parallax,error]) or parallax<=0 or error<=0:
        return None,None,None,None
    return 1000/parallax,1000/(parallax+error),1000/(parallax-error) if parallax>error else None,parallax/error


def entries(catalogue,table):
    result=[]
    for i,r in enumerate(table.to_pylist(),1):
        if catalogue=='reid2019':
            ra=f"{r['RAh']} {r['RAm']} {r['RAs']}";dec=f"{r['DE-']}{r['DEd']} {r['DEm']} {r['DEs']}"
            name,alias,arm,typ,refs=r['Name'],r['Alias'],r['Arm'],None,r['Ref']
            par,error,pmx,epmx,pmy,epmy,rv,erv=[r[n] for n in ['plx','e_plx','pmE','e_pmE','pmN','e_pmN','VLSR','e_VLSR']]
        else:
            ra,dec,name,alias,arm,typ,refs=r['ra_hms'],r['dec_dms'],r['name'],None,None,r['source_type'],r['references']
            par,error,pmx,epmx,pmy,epmy,rv,erv=[r[n] for n in ['parallax_mas','parallax_error_mas','pmra_cosdec_masyr',
                'pmra_error_masyr','pmdec_masyr','pmdec_error_masyr','vlsr_kms','vlsr_error_kms']]
        coord=SkyCoord(ra=ra,dec=dec,unit=(u.hourangle,u.deg),frame='icrs')
        d,lo,hi,snr=distance(par,error)
        direction=coord.cartesian.xyz.value.tolist()
        point=None if d is None else [v*d for v in direction]
        result.append({'id':f'{catalogue}:{i:03d}','catalogue':catalogue,'native_row':i,'name':name,'alias':alias,
            'ra_hms':ra,'dec_dms':dec,'ra_deg':coord.ra.deg,'dec_deg':coord.dec.deg,'direction':direction,
            'reported_coordinate_frame':'J2000 equatorial; treated as ICRS for plotting; no epoch propagation',
            'coordinate_epoch':None,'parallax_mas':par,'parallax_error_mas':error,'parallax_snr':snr,
            'distance_pc':d,'lower_pc':lo,'upper_pc':hi,'position_icrs_pc':point,
            'native_arm':arm,'native_type':typ,'reference_codes':refs,
            'pmra_cosdec_masyr':pmx,'pmra_error_masyr':epmx,'pmdec_masyr':pmy,'pmdec_error_masyr':epmy,
            'vlsr_kms':rv,'vlsr_error_kms':erv,'publication_doi':PUBLICATIONS[catalogue]['doi']})
    return result


def build(work=WORK,staging=None):
    work=Path(work).resolve();raw=work/'raw';out=work/'processed/v1'
    raw.mkdir(parents=True,exist_ok=True);out.mkdir(parents=True,exist_ok=True);guard(work)
    assert sum(p.stat().st_size for p in work.rglob('*') if p.is_file())<CAP
    staging=Path(staging) if staging else raw/'download-cache'
    receipts={name:fetch(url,raw/name,staging) for name,url in SOURCES.items()}
    reid=parse_reid(raw/'reid2019-mrt.txt');vera=parse_vera(raw/'vera2020-publisher.html',raw/'vera2020-arxiv-source.tar.gz')
    combined=[];native_files={}
    for key,table in [('reid2019',reid),('vera2020',vera)]:
        path=out/(key+'-native.parquet');pq.write_table(table,path,compression='zstd',use_compliant_nested_type=False)
        assert table.equals(pq.read_table(path),check_metadata=True)
        native_files[key]={'file':path.name,'rows':len(table),'sha256':file_sha256(path),'fields':len(table.schema)}
        combined+=entries(key,table)
    document={'format':'starmaps.maser-tracers.v1','coordinate_unit':'pc','parallax_unit':'mas',
        'frame':'equatorial J2000 directions treated as ICRS for plotting','epoch_propagation':False,
        'distance_method':'1000 / native parallax_mas; reported parallax ± uncertainty transformed to distance endpoints',
        'interval_warning':'Transformed measurement-error endpoints, not a Bayesian distance posterior. An absent upper endpoint is unbounded.',
        'identity':'Publication + native row locator; these are maser tracer entries, not Gaia stars or a crossmatched physical-source census.',
        'entries':combined}
    durable_json(out/'tracers.json',document)
    summary={'format':'starmaps.maser-publication.v1','status':'verified','created_utc':datetime.now(timezone.utc).isoformat(),
        'publications':PUBLICATIONS,'native_files':native_files,'raw_sources':receipts,
        'rows':len(combined),'catalogue_rows':dict(Counter(r['catalogue'] for r in combined)),
        'vera_native_types':dict(Counter(r['native_type'] for r in combined if r['catalogue']=='vera2020')),
        'unknown_distance_rows':dict(Counter(r['catalogue'] for r in combined if r['position_icrs_pc'] is None)),
        'file':'tracers.json','sha256':file_sha256(out/'tracers.json'),
        'checks':{'reid_all_199_rows_independently_decoded':True,'vera_all_99_rows_publisher_author_numeric_agreement':True},
        'default_display':{'catalogue':'reid2019','minimum_parallax_snr':5.,'vera_types':['SFR']},
        'interpretation':'Compilation already contains VERA measurements. Publications are selectable alternatives, never summed or averaged; no Gaia ID association or fabricated arm curves.'}
    durable_json(out/'manifest.json',summary)
    # Small queryable catalogue with publication-level identity, never merged into Gaia objects.
    import duckdb
    db=duckdb.connect(str(work/'tracers.duckdb'))
    db.register('staged',pa.Table.from_pylist(combined))
    db.execute('CREATE OR REPLACE TABLE catalogue_entries AS SELECT * FROM staged')
    db.execute('CREATE UNIQUE INDEX IF NOT EXISTS entry_identity ON catalogue_entries(id)')
    for key,item in native_files.items():
        path=str(out/item['file']).replace("'","''")
        db.execute(f"CREATE OR REPLACE VIEW native_{key} AS SELECT * FROM read_parquet('{path}')")
    db.close();guard(work)
    return summary
