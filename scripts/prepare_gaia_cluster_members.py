#!/usr/bin/env python3
"""Prepare published cluster memberships; retain release IDs and group errors."""
import io
import json
from pathlib import Path
import re
import zipfile

import duckdb
import numpy as np
import pandas as pd
from astropy.table import Table
from astropy.io.votable import writeto
from bs4 import BeautifulSoup

from gaia_diagnostic_io import digest, now, save

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'datasets/gaia-light-diagnostics/membership-inputs'


def key(name):
    value=re.sub('[^A-Z0-9]','',name.upper())
    match=re.match(r'(NGC|IC|PAL|TERZAN|AM|BH|FSR)(0*[1-9][0-9]*)',value)
    return match.group(1)+str(int(match.group(2))) if match else value


def main():
    raw=OUT/'raw'
    soup=BeautifulSoup((raw/'globular-parameters.html').read_text(),'html.parser')
    hosts=[]
    for row in soup.select('tr'):
        anchor=row.find('a',href=re.compile(r'^fits/'))
        if anchor is None:
            continue
        cells=[c.get_text(' ',strip=True) for c in row.find_all(['td','th'])]
        d=re.findall(r'[0-9]+(?:\.[0-9]+)?',cells[3])
        if len(cells)!=27 or len(d)!=2:
            raise ValueError('Changed native globular parameter schema')
        hosts.append({'group_id':len(hosts)+1,'name':anchor.get_text(' ',strip=True),'kind':'globular',
                      'ra':float(cells[1]),'dec':float(cells[2]),'distance_kpc':float(d[0]),
                      'distance_lower_kpc':float(d[0])-float(d[1]),
                      'distance_upper_kpc':float(d[0])+float(d[1]),
                      'half_light_pc':float(cells[11]),'tidal_radius_pc':float(cells[13]),
                      'distance_source':'Baumgardt database v4 / Baumgardt & Vasiliev 2021',
                      'source_row':cells})
    assert 160<=len(hosts)<=180
    by_name={key(h['name']):h for h in hosts}
    centre=np.array([[np.cos(np.deg2rad(h['dec']))*np.cos(np.deg2rad(h['ra'])),
                      np.cos(np.deg2rad(h['dec']))*np.sin(np.deg2rad(h['ra'])),
                      np.sin(np.deg2rad(h['dec']))] for h in hosts])
    z=zipfile.ZipFile(raw/'globular-members.zip')
    frames=[]; unresolved=[]; catalogue_rows=0; aliases=[]
    columns=['dr3_source_id','ra','dec','x','y','plx','pmra','pmdec','plxe','pmrae',
             'pmdece','pmcorr','g_mag','bp_rp','density','quality_flag','probability']
    for path in z.namelist():
        if not path.startswith('catalogues/') or not path.endswith('.txt'):
            continue
        table=pd.read_csv(io.BytesIO(z.read(path)),sep=r'\s+',comment='#',header=None,names=columns,
                          dtype={'dr3_source_id':'int64','quality_flag':'int32'})
        catalogue_rows+=len(table)
        assert ((table.probability>=0)&(table.probability<=1)).all()
        table=table[table.probability>=.9].copy()
        if table.empty:
            continue
        name=Path(path).stem
        host=by_name.get(key(name))
        if host is None:
            rr,dd=np.deg2rad(table.ra.to_numpy()),np.deg2rad(table.dec.to_numpy())
            mean=np.array([np.mean(np.cos(dd)*np.cos(rr)),np.mean(np.cos(dd)*np.sin(rr)),np.mean(np.sin(dd))]);mean/=np.linalg.norm(mean)
            order=np.argsort(centre@mean)[::-1]
            angles=np.rad2deg(np.arccos(np.clip(centre[order[:2]]@mean,-1,1)))
            if angles[0]<.05 and angles[1]>.1:
                host=hosts[order[0]]
                aliases.append({'membership_name':name,'distance_name':host['name'],
                                'centroid_separation_deg':float(angles[0]),'association':'unique cluster-centre match'})
        if host is None:
            unresolved.append({'name':name,'high_probability_members':len(table)})
            continue
        table['group_id']=host['group_id'];table['membership_source']='Vasiliev & Baumgardt 2021 EDR3 v2'
        frames.append(table[['dr3_source_id','group_id','probability','ra','dec','pmra','pmdec','g_mag','quality_flag','membership_source']])
    db=duckdb.connect(str(ROOT/'datasets/hunt-reffert2024/catalogues.duckdb'),read_only=True)
    clusters=db.execute("SELECT ID,Name,RA_ICRS,DE_ICRS,dist16,dist50,dist84,r50pc,rtpc,CST,N FROM native_clusters "
                        "WHERE Type='o' AND CST>=3 AND N>=10 AND dist16>0 AND dist16<=dist50 AND dist50<=dist84 "
                        "AND (dist84-dist16)/(2*dist50)<=0.2 AND rtpc>0 AND r50pc>0").fetchall()
    for cid,name,ra,dec,lo,d,hi,r50,rt,cst,n in clusters:
        gid=1000+int(cid)
        hosts.append({'group_id':gid,'name':name,'kind':'open','ra':ra,'dec':dec,
                      'distance_kpc':d/1000.,'distance_lower_kpc':lo/1000.,'distance_upper_kpc':hi/1000.,
                      'half_light_pc':r50,'tidal_radius_pc':rt,
                      'distance_source':'Hunt & Reffert 2024 dist16/dist50/dist84','CST':cst})
    accepted=[h['group_id']-1000 for h in hosts if h['kind']=='open']
    db.register('accepted',pd.DataFrame({'ID':accepted}))
    opens=db.execute('SELECT m.GaiaDR3 dr3_source_id,1000+m.ID group_id,m.Prob probability,m.RA_ICRS ra,'
                     'm.DE_ICRS dec,m.pmRA pmra,m.pmDE pmdec,m.Gmag g_mag FROM native_members m JOIN accepted a USING(ID) '
                     'WHERE m.Prob>=0.9 AND m.inrt=1').df()
    opens['quality_flag']=-1;opens['membership_source']='Hunt & Reffert 2024 DR3'
    frames.append(opens)
    all_members=pd.concat(frames,ignore_index=True)
    assert all_members.dr3_source_id.dtype==np.dtype('int64')
    assert (all_members.dr3_source_id>0).all()
    all_members.to_parquet(OUT/'cluster-candidates.parquet',index=False)
    distinct=all_members[['dr3_source_id']].drop_duplicates().sort_values('dr3_source_id')
    table=Table.from_pandas(distinct,index=False)
    writeto(table,str(OUT/'cluster-ids-upload.vot'),tabledata_format='binary2')
    save(OUT/'cluster-hosts.json',{'created_utc':now(),'hosts':hosts,'globular_alias_resolutions':aliases,
        'globular_memberships_without_distance_host':unresolved,
        'distance_uncertainty_is_shared_group_error_not_independent_member_depth':True,
        'depth_model':'Truncated Plummer line-of-sight conditional on observed projected separation; half-light and tidal radii from native host catalogue.',
        'membership_probability_minimum':.9})
    save(OUT/'cluster-preparation.json',{'prepared_utc':now(),'native_globular_field_rows':catalogue_rows,
        'candidate_associations':len(all_members),'unique_dr3_sources':len(distinct),
        'globular_hosts':sum(h['kind']=='globular' for h in hosts),
        'open_hosts':sum(h['kind']=='open' for h in hosts),
        'candidate_sha256':digest(OUT/'cluster-candidates.parquet'),
        'upload_sha256':digest(OUT/'cluster-ids-upload.vot'),
        'raw_zip_sha256':digest(raw/'globular-members.zip'),
        'host_table_sha256':digest(raw/'globular-parameters.html')})
    print(json.dumps(json.loads((OUT/'cluster-preparation.json').read_text()),indent=2),flush=True)


if __name__=='__main__':main()
