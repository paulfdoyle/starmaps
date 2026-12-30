#!/usr/bin/env python3
"""Complete cluster control fields beyond physical tidal boundaries."""
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from gaia_diagnostic_io import digest,save,now,guard
from audit_residual_cloud_beams import FIELDS
from starmaps.membership_distance import unit_vectors
from starmaps.kinematic_membership import coordinates
from starmaps.cloud_beams import cone_box
import recover_gaia_kinematic_covariances as recovery

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'datasets/gaia-light-diagnostics/kinematic-membership'
BASE=ROOT/'datasets/gaia-light-diagnostics/full-galaxy-prior-render'
PUB=ROOT/'datasets/gaia-light-diagnostics/full-membership-comparison'
SUP=OUT/'foreground-supplement'


def main():
    SUP.mkdir(exist_ok=True)
    for d in ['enriched','covariances','receipts']:(SUP/d).mkdir(exist_ok=True)
    recovery.OUT=SUP
    all_hosts=json.loads((OUT/'host-definitions.json').read_text())['hosts'];hosts=[]
    for h in all_hosts:
        if h['kind']=='cloud':continue
        tidal=np.rad2deg(np.arctan(h['tidal_radius_pc']/1000/h['distance_kpc']))
        hosts.append({**h,'control_inner_deg':max(1.15*h['radius_deg'],1.15*tidal),
                      'control_radius_deg':max(h['control_radius_deg'],1.5*tidal)})
    boxes=[cone_box(h['ra'],h['dec'],h['control_radius_deg']+1e-8) for h in hosts]
    centres=unit_vectors(np.array([h['ra'] for h in hosts]),np.array([h['dec'] for h in hosts])).T
    cosines=np.cos(np.deg2rad([h['control_radius_deg'] for h in hosts]))
    inner=np.cos(np.deg2rad([h['control_inner_deg'] for h in hosts]))
    source=json.loads((BASE/'inputs.json').read_text())['files']
    existing={x['native_file']:x for x in json.loads((OUT/'candidate-manifest.json').read_text())['files']}
    patches={x['source_file']:x for x in json.loads((PUB/'manifest.json').read_text())['change_files']}
    def one(info):
        pf=pq.ParquetFile(info['path']);extrema=[]
        for field in ['ra','dec']:
            idx=pf.schema_arrow.get_field_index(field);s=[pf.metadata.row_group(r).column(idx).statistics for r in range(pf.metadata.num_row_groups)]
            extrema.append([min(x.min for x in s),max(x.max for x in s)])
        (al,ah),(dl,dh)=extrema
        possible=[i for i,(intervals,(low,high)) in enumerate(boxes) if dh>=low and dl<=high and any(ah>=l and al<=r for l,r in intervals)]
        if not possible:return None
        sky=pf.read(columns=['source_id','ra','dec'],use_threads=False);ids=sky['source_id'].to_numpy()
        vectors=unit_vectors(sky['ra'].to_numpy(),sky['dec'].to_numpy());selected=np.zeros(len(ids),dtype=bool)
        for i in possible:
            c=vectors.T@centres[i];selected|=(c>=cosines[i])&(c<inner[i])
        if info['file'] in existing:
            old=pq.read_table(OUT/existing[info['file']]['file'],columns=['source_id'])['source_id'].to_numpy()
            pos=np.searchsorted(old,ids);found=pos<len(old);found[found]&=old[pos[found]]==ids[found];selected&=~found
        if not selected.any():return None
        t=pf.read(columns=FIELDS,use_threads=False).filter(pa.array(selected));ids=t['source_id'].to_numpy()
        # This establishes that adding these fields cannot alter the Cloud fits.
        for cloud in [h for h in all_hosts if h['kind']=='cloud']:
            _,_,r=coordinates(t['ra'].to_numpy(),t['dec'].to_numpy(),cloud['ra'],cloud['dec'])
            assert np.all(r>cloud['control_radius_deg'])
        recovery.recover((info,t.select(['source_id']+recovery.CHECK)))
        cov=pq.read_table(SUP/'covariances'/info['file']);pos=np.searchsorted(cov['source_id'].to_numpy(),ids)
        np.testing.assert_array_equal(cov['source_id'].to_numpy()[pos],ids)
        for field in cov.column_names:
            if field!='source_id':t=t.append_column(field,cov[field].take(pa.array(pos)))
        group=np.zeros(len(ids),dtype=np.int32);method=np.zeros(len(ids),dtype=np.uint8);applied=np.zeros(len(ids),dtype=bool)
        if info['file'] in patches:
            p=pq.read_table(PUB/patches[info['file']]['file'],columns=['source_id','group_id','method','applied']);pi=p['source_id'].to_numpy()
            pos=np.searchsorted(pi,ids);found=pos<len(pi);found[found]&=pi[pos[found]]==ids[found]
            for dest,name in [(group,'group_id'),(method,'method'),(applied,'applied')]:dest[found]=p[name].to_numpy()[pos[found]]
        for field,value in [('published_lmc_score',np.full(len(ids),np.nan,dtype=np.float32)),('published_smc_score',np.full(len(ids),np.nan,dtype=np.float32)),
                            ('published_group_id',group),('published_method',method),('published_applied',applied)]:t=t.append_column(field,pa.array(value))
        target=SUP/'enriched'/info['file'];guard(SUP);pq.write_table(t,target,compression='zstd')
        return {'file':str(target.relative_to(OUT)),'native_file':info['file'],'rows':len(t),'sha256':digest(target),'native_sha256':info['sha256']}
    files=[]
    with ThreadPoolExecutor(max_workers=6) as pool:
        for start in range(0,len(source),12):
            files.extend(x for x in pool.map(one,source[start:start+12]) if x)
            if start%120==0 or start+12>=len(source):print('Physical foreground controls',min(start+12,len(source)),'/',len(source),'; extra rows',sum(x['rows'] for x in files),flush=True)
    records=json.loads((OUT/'enriched-manifest.json').read_text())['files']+files
    indexed=[]
    for r in records:
        pf=pq.ParquetFile(OUT/r['file']);bounds=[]
        for field in ['ra','dec']:
            i=pf.schema_arrow.get_field_index(field);s=[pf.metadata.row_group(k).column(i).statistics for k in range(pf.metadata.num_row_groups)]
            bounds.append([min(x.min for x in s),max(x.max for x in s)])
        indexed.append({**r,'bounds_ra_dec':bounds})
    save(OUT/'training-spatial-index.json',{'files':indexed,'supplement_rows':sum(x['rows'] for x in files),
         'all_supplemental_ids_outside_both_Cloud_control_regions':True,'completed_utc':now(),
         'enriched_manifest_sha256':digest(OUT/'enriched-manifest.json')})
    save(SUP/'manifest.json',{'files':files,'hosts':hosts,'source_rows_examined':2000033276,'completed_utc':now()})


if __name__=='__main__':main()
