#!/usr/bin/env python3
"""Score every spatial candidate; preserve published/foreground/ambiguous rows."""
import json
import time
from collections import Counter
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from scipy.special import ndtri

from build_kinematic_memberships import OUT,ROOT,score,array_dict,write_json
from gaia_diagnostic_io import digest,save,now,guard
from starmaps.kinematic_membership import coordinates,measurements
from starmaps.cloud_beams import cone_box
from starmaps.galaxy_distance import source_quantiles
from starmaps.membership_distance import cluster_distances
PREDICTIONS=ROOT/'datasets/gaia-light-diagnostics/kinematic-prediction-work'


def main():
    while not (OUT/'training-manifest.json').exists():
        print('Waiting for complete held-out model validation',flush=True);time.sleep(20)
    training=json.loads((OUT/'training-manifest.json').read_text());models=[]
    for r in training['results']:
        if r['status']=='accepted':models.append(json.loads((OUT/'models'/f"host-{r['group_id']:05d}.json").read_text()))
    assert len(models)>0,'No model passed validation'
    lookup={m['host']['group_id']:m for m in models}
    boxes={}
    for m in models:
        h=m['host'];boxes[h['group_id']]=cone_box(h['ra'],h['dec'],h['radius_deg']+1e-8)
    manifest=json.loads((OUT/'enriched-manifest.json').read_text())
    changes=[];files=[];totals=Counter();groups=Counter();PREDICTIONS.mkdir(exist_ok=True)
    for index,item in enumerate(manifest['files']):
        guard(OUT);assert digest(OUT/item['file'])==item['sha256']
        t=pq.read_table(OUT/item['file']);a=array_dict(t);n=len(t)
        ra,dec=a['ra'],a['dec'];al,ah=np.min(ra),np.max(ra);dl,dh=np.min(dec),np.max(dec)
        inside=np.zeros(n,dtype=bool);odds_sum=np.zeros(n);best_odds=np.zeros(n);best_raw=np.zeros(n)
        best_bf=np.full(n,-1e6);best_group=np.zeros(n,dtype=np.int32);best_threshold=np.ones(n)
        for model in models:
            h=model['host'];intervals,(low,high)=boxes[h['group_id']]
            if dh<low or dl>high or not any(ah>=l and al<=r for l,r in intervals):continue
            _,_,radius=coordinates(ra,dec,h['ra'],h['dec']);take=radius<=h['radius_deg']
            if not take.any():continue
            inside|=take;positions=np.flatnonzero(take);local={k:v[take] for k,v in a.items()}
            p,bf,allowed,selected,_=score(local,model)
            active=allowed&(p>.01);positions=positions[active];p=p[active];bf=bf[active]
            odds=p/np.maximum(1-p,1e-12);odds_sum[positions]+=odds
            better=odds>best_odds[positions];where=positions[better]
            best_odds[where]=odds[better];best_raw[where]=p[better];best_bf[where]=bf[better]
            best_group[where]=h['group_id'];best_threshold[where]=model['threshold']
        if not inside.any():continue
        normalized=best_odds/(1+odds_sum)
        selected=inside&(normalized>=best_threshold)&(best_bf>=np.log(3))&(best_group>0)
        # Hard invariant: existing accepted and vetoed published associations
        # are not reinterpreted by the diagnostic extension.
        assert not np.any(selected&(a['published_group_id']!=0))
        distance=np.full(n,np.nan);method=np.zeros(n,dtype=np.uint8)
        for gid in np.unique(best_group[selected]):
            model=lookup[int(gid)];h=model['host'];s=selected&(best_group==gid)
            if h['kind']=='cloud':
                sigma=2. if gid==1 else 6.
                distance[s]=h['distance_kpc']+sigma*ndtri(source_quantiles(a['source_id'][s],seed=20261230))
                method[s]=10  # Inferred host membership, assumed physical Cloud depth.
            else:
                size=int(s.sum());distance[s],depthmethod=cluster_distances(a['source_id'][s],ra[s],dec[s],
                    np.full(size,h['ra']),np.full(size,h['dec']),np.full(size,h['distance_kpc']),
                    np.full(size,h['half_light_pc']),np.full(size,h['tidal_radius_pc']))
                method[s]=np.where(depthmethod==3,11,12)
            groups[int(gid)]+=int(s.sum())
        assert np.all(np.isfinite(distance[selected])&(distance[selected]>0))
        _,_,valid=measurements(a)
        decision=np.full(n,3,dtype=np.uint8) # foreground or no usable host evidence
        decision[~valid]=4
        decision[inside&(best_raw>=.5)]=2 # unresolved host support
        decision[a['published_group_id']!=0]=0
        decision[selected]=1
        saved=pa.table({'source_id':a['source_id'][inside],'best_host_group_id':best_group[inside],
             'conditional_host_score':best_raw[inside],'competing_host_score':normalized[inside],
             'foreground_score_within_tested_models':(1/(1+odds_sum))[inside],
             'kinematic_log_bayes_factor':best_bf[inside],'required_score':best_threshold[inside],
             'decision':decision[inside],'assigned_distance_kpc':distance[inside],'distance_method':method[inside]})
        target=PREDICTIONS/item['native_file'];pq.write_table(saved,target,compression='zstd')
        files.append({'file':str(target.resolve()),'native_file':item['native_file'],'rows':len(saved),'sha256':digest(target),'enriched_sha256':item['sha256']})
        if selected.any():
            changes.append(pa.table({'source_id':a['source_id'][selected],'distance_kpc':distance[selected],
                 'group_id':best_group[selected],'method':method[selected],
                 'model_score':normalized[selected],'conditional_host_score':best_raw[selected],
                 'kinematic_log_bayes_factor':best_bf[selected]}))
        totals.update(spatial_candidates=int(inside.sum()),new_members=int(selected.sum()),
            published_protected=int((inside&(a['published_group_id']!=0)).sum()),
            unresolved_host_support=int((inside&(decision==2)).sum()),
            foreground_or_no_host_evidence=int((inside&(decision==3)).sum()),
            unusable_astrometry=int((inside&(decision==4)).sum()),
            new_members_fainter_than_g20_5=int((selected&(a['phot_g_mean_mag']>20.5)).sum()),
            new_members_missing_bp_or_rp=int((selected&(~np.isfinite(a['phot_bp_mean_mag'])|~np.isfinite(a['phot_rp_mean_mag']))).sum()))
        if index%15==0 or index==len(manifest['files'])-1:
            print('Scored',index+1,'/',len(manifest['files']),'native regions;',dict(totals),flush=True)
    result=pa.concat_tables(changes).sort_by('source_id')
    ids=result['source_id'].to_numpy();assert ids.dtype==np.int64 and np.all(ids[1:]>ids[:-1])
    target=OUT/'new-member-overrides.parquet';pq.write_table(result,target,compression='zstd')
    save(OUT/'inference-manifest.json',{'status':'complete','completed_utc':now(),'counts':dict(totals),
        'groups':[{'host':lookup[g]['host'],'new_members':int(n),'validation':lookup[g]['validation']} for g,n in sorted(groups.items())],
        'prediction_files':files,'override_file':target.name,'override_sha256':digest(target),
        'training_manifest_sha256':digest(OUT/'training-manifest.json'),
        'inference_generator_sha256':digest(__file__),
        'decision_codes':{'0':'published association protected','1':'new high-confidence model member',
                          '2':'ambiguous host support; current distance retained','3':'foreground or insufficient host evidence; current distance retained',
                          '4':'unusable covariance/astrometry; current distance retained'},
        'probability_note':'Conditional mixture responsibilities and conservative competing-host scores, dependent on the stated models; faint memberships are inferred, not published Gaia classifications.'})


if __name__=='__main__':main()
