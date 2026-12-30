#!/usr/bin/env python3
"""Prepare complete spatial supports and foreground controls for membership fits."""
import json
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from gaia_diagnostic_io import digest,save,now,guard
from audit_residual_cloud_beams import FIELDS
from starmaps.membership_distance import unit_vectors
from starmaps.cloud_beams import cone_box

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'datasets/gaia-light-diagnostics/kinematic-membership'
INPUT=ROOT/'datasets/gaia-light-diagnostics/membership-inputs'
BASE=ROOT/'datasets/gaia-light-diagnostics/full-galaxy-prior-render'
PUB=ROOT/'datasets/gaia-light-diagnostics/full-membership-comparison'


def hosts():
    groups=json.loads((INPUT/'override-groups.json').read_text())['groups']
    seeds=pq.read_table(INPUT/'accepted-cluster-associations.parquet').to_pandas()
    result=[];excluded=[]
    for g in groups:
        if g['kind']=='cloud':
            i=g['group_id']-1;a,d,r=[(81.28,-69.78,15.),(12.75,-73.12,10.)][i]
            result.append({**g,'ra':a,'dec':d,'radius_deg':r,'control_radius_deg':r*1.5,
                           'minimum_known_members':500,'training_seed_support_count':None})
            continue
        radius=min(2.,np.rad2deg(np.arctan(min(g['tidal_radius_pc'],5*g['half_light_pc'])/1000/g['distance_kpc'])))
        s=seeds[seeds.group_id==g['group_id']-10]
        if len(s)<200:
            excluded.append({'group_id':g['group_id'],'reason':'fewer_than_200_unambiguous_published_members'});continue
        v=unit_vectors(s.ra.to_numpy(),s.dec.to_numpy());c=unit_vectors(np.array([g['ra']]),np.array([g['dec']]))[:,0]
        n=int((v.T@c>=np.cos(np.deg2rad(radius))).sum())
        if n<200:
            excluded.append({'group_id':g['group_id'],'reason':'fewer_than_200_members_inside_conservative_spatial_support'});continue
        result.append({**g,'radius_deg':radius,'control_radius_deg':radius*2,
                       'minimum_known_members':150,'training_seed_support_count':n})
    save(OUT/'host-definitions.json',{'hosts':result,'excluded_hosts':excluded,
        'policy':'Published members preserved everywhere. New cluster inference within min(tidal radius,5 half-light radii,2 degrees), with >=200 known members in support for training and held-out validation. Cloud supports 15/10 degrees; adjacent annuli are foreground controls.'})
    print('Spatial models:',len(result),'hosts;',len(excluded),'hosts retain published members only',flush=True)
    return result


def main():
    (OUT/'candidates').mkdir(exist_ok=True)
    model_hosts=hosts();centres=unit_vectors(np.array([h['ra'] for h in model_hosts]),np.array([h['dec'] for h in model_hosts])).T
    cosines=np.cos(np.deg2rad([h['control_radius_deg'] for h in model_hosts]))
    boxes=[]
    for h in model_hosts:
        intervals,limits=cone_box(h['ra'],h['dec'],h['control_radius_deg']+1e-8)
        boxes.append((intervals,limits))
    inputs=json.loads((BASE/'inputs.json').read_text())
    patches={x['source_file']:x for x in json.loads((PUB/'manifest.json').read_text())['change_files']}
    raw=pq.read_table(INPUT/'cloud-data.parquet',columns=['source_id','probability_lmc','probability_smc'])
    extra=pq.read_table(ROOT/'datasets/gaia-light-diagnostics/residual-cloud-beams/archive-checks/cloud-finite-low-scores.parquet',columns=raw.column_names)
    # Keep one exact native score row for each ID; supplemental IDs overlap by 155.
    ids=raw['source_id'].to_numpy();x=extra['source_id'].to_numpy();keep=~np.isin(x,ids)
    raw=pa.concat_tables([raw,extra.filter(pa.array(keep))]);order=np.argsort(raw['source_id'].to_numpy())
    score_ids=raw['source_id'].to_numpy()[order];scores=[raw[n].to_numpy()[order] for n in ['probability_lmc','probability_smc']]
    assert len(score_ids)==24019393 and np.all(score_ids[1:]>score_ids[:-1]);del raw,extra,ids,x,order
    fingerprint={'hosts_sha256':digest(OUT/'host-definitions.json'),'native_inputs_sha256':digest(BASE/'inputs.json'),
                 'published_manifest_sha256':digest(PUB/'manifest.json'),'script_sha256':digest(Path(__file__))}
    def one(info):
        path=Path(info['path']);stat=path.stat();assert stat.st_size==info['verified_stat']['bytes']
        if stat.st_mtime_ns!=info['verified_stat']['modified_ns']:assert digest(path)==info['sha256']
        native=pq.ParquetFile(path)
        extrema=[]
        for field in ['ra','dec']:
            index=native.schema_arrow.get_field_index(field)
            stats=[native.metadata.row_group(r).column(index).statistics for r in range(native.metadata.num_row_groups)]
            assert all(s and s.has_min_max for s in stats)
            extrema.append([min(s.min for s in stats),max(s.max for s in stats)])
        (al,ah),(dl,dh)=extrema
        possible=[i for i,(intervals,(low,high)) in enumerate(boxes) if dh>=low and dl<=high and any(ah>=l and al<=r for l,r in intervals)]
        if not possible:return {'native_file':info['file'],'rows':0}
        sky=native.read(columns=['source_id','ra','dec'],use_threads=False)
        vectors=unit_vectors(sky['ra'].to_numpy(),sky['dec'].to_numpy());selected=np.zeros(len(sky),dtype=bool)
        for i in possible:selected|=vectors.T@centres[i]>=cosines[i]
        if not selected.any():return {'native_file':info['file'],'rows':0}
        full=native.read(columns=FIELDS,use_threads=False);t=full.filter(pa.array(selected));del full,sky,vectors
        ids=t['source_id'].to_numpy();assert ids.dtype==np.int64 and np.all(ids[1:]>ids[:-1])
        group=np.zeros(len(ids),dtype=np.int32);method=np.zeros(len(ids),dtype=np.uint8);applied=np.zeros(len(ids),dtype=bool)
        patch=patches.get(info['file'])
        if patch:
            assert digest(PUB/patch['file'])==patch['sha256']
            p=pq.read_table(PUB/patch['file'],columns=['source_id','group_id','method','applied'])
            pi=p['source_id'].to_numpy();pos=np.searchsorted(pi,ids);found=pos<len(pi);found[found]&=pi[pos[found]]==ids[found]
            for dest,name in [(group,'group_id'),(method,'method'),(applied,'applied')]:dest[found]=p[name].to_numpy()[pos[found]]
        pos=np.searchsorted(score_ids,ids);found=pos<len(score_ids);found[found]&=score_ids[pos[found]]==ids[found]
        for i,n in enumerate(['published_lmc_score','published_smc_score']):
            value=np.full(len(ids),np.nan,dtype=np.float32);value[found]=scores[i][pos[found]]
            t=t.append_column(n,pa.array(value))
        for name,value in [('published_group_id',group),('published_method',method),('published_applied',applied)]:t=t.append_column(name,pa.array(value))
        guard(OUT);target=OUT/'candidates'/info['file'];pending=target.with_suffix('.part');pq.write_table(t,pending,compression='zstd');pending.replace(target)
        return {'native_file':info['file'],'file':str(target.relative_to(OUT)),'rows':len(t),'sha256':digest(target),'native_sha256':info['sha256']}
    complete=[]
    # Submit in bounded batches to keep decoded native data memory bounded.
    with ThreadPoolExecutor(max_workers=4) as pool:
        for start in range(0,len(inputs['files']),8):
            complete.extend(pool.map(one,inputs['files'][start:start+8]))
            if start%80==0 or start+8>=len(inputs['files']):
                print('Checked native files',min(start+8,len(inputs['files'])),'/',len(inputs['files']),'; candidate sources',sum(x['rows'] for x in complete),flush=True)
    save(OUT/'candidate-manifest.json',{'status':'complete','completed_utc':now(),'fingerprint':fingerprint,
        'full_native_source_rows':sum(f['rows'] for f in inputs['files']),'native_files_examined':len(complete),
        'selected_rows':sum(f['rows'] for f in complete),'files':[f for f in complete if f['rows']]})


if __name__=='__main__':main()
